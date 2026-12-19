"""Persist an SRS answer and its cross-entry receipt in one transaction."""
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select

from ...models import LearningEvent, Question, ReviewHistory, ReviewItem
from ...schemas.review import AttemptOut
from ..knowledge.knowledge import points_for_question, touch
from ..knowledge.knowledge_evidence import is_reported_guess, record_question_evidence
from ..materials.documents import owned
from ..platform import idempotency
from ..teaching import exam_guard
from ..teaching.daily_plan import error
from ..teaching.plan_execution import begin_write, validate_plan_context
from ..teaching.quiz import SUBJECTIVE_TYPES, grade_question
from . import review_obligation, srs
from .review_metadata import previous_error_cause, review_metadata

RECEIPT_SCOPE = "srs_review_receipt"


def _revealed_today(db, user_id, question_id, stamp):
    day = srs.review_date(stamp)
    start = datetime.combine(day, datetime.min.time()) - timedelta(hours=8)
    return db.scalar(select(LearningEvent.id).where(
        LearningEvent.user_id == user_id, LearningEvent.kind == "note",
        LearningEvent.created_at >= start,
        LearningEvent.detail["event_type"].as_string() == "answer_revealed",
        LearningEvent.detail["question_id"].as_string() == question_id,
    ).limit(1)) is not None


def submit(db, item_id, body, key):
    # Existing request keys preserve their original payload hashes.
    excluded = {"review_token"} if body.review_token is None else set()
    if body.self_reported_guess is None:
        excluded.add("self_reported_guess")
    if key is None and body.plan_context is not None and body.review_token is None:
        key = "plan:" + body.plan_context.task_id
    return idempotency.execute(db, "review_attempt:" + item_id, key, body.model_dump(exclude=excluded),
                               lambda: _attempt(db, item_id, body))


def _admit(db, item, body, payload_hash):
    day, slot, due = review_obligation.slot_for_request(item, body, srs.now())
    key = review_obligation.receipt_key(item, day, slot) if slot is not None else None
    if key is None and item.last_review_date == day:
        # An old client has no slot token. An identical retry during cooldown can
        # reuse the prior due receipt; explicit early manual practice still works.
        prior_key = review_obligation.receipt_key(item, day, item.reviews_today)
        prior = idempotency.completed(db, RECEIPT_SCOPE, prior_key)
        if prior is not None:
            receipt = prior.response["receipt"]
            if prior.payload_hash == payload_hash:
                return None, None, receipt
            if prior.response["bound"] or receipt["interval_days"] < 1:
                raise error(409, "REVIEW_ALREADY_ANSWERED", "本轮复习已经提交，请按排期复测")
    if key is not None:
        prior = idempotency.completed(db, RECEIPT_SCOPE, key)
        if prior is not None:
            if prior.payload_hash != payload_hash:
                raise error(409, "REVIEW_ALREADY_ANSWERED", "本轮复习已经提交")
            return key, None, prior.response["receipt"]
        if body.review_token is not None or body.plan_context is not None:
            review_obligation.require_due(db, item, day, slot, due, srs.now())
    if item.last_review_date == day and item.reviews_today >= 2:
        raise HTTPException(409, "这道题今天已复习两次，请明天继续")
    snapshot = validate_plan_context(db, user_id=item.user_id, plan_context=body.plan_context,
                                     action_kind="review_item", ref_id=item.id, lock=False)
    return key, snapshot, None


def _answer_binding(question):
    return (question.id, question.type, question.stem, question.answer, question.options,
            question.source_quote)


def _read_for_write(db, item_id):
    begin_write(db)
    db.expire_all()
    exam_guard.guard_active(db)
    item = owned(db, ReviewItem, item_id)
    return item, owned(db, Question, item.question_id)


def _attempt(db, item_id, body):
    grading_fields = {"answer", "quality", "used_hint", "used_answer", "confidence_level",
                      "self_reported_guess", "self_note"}
    payload = body.model_dump(include=grading_fields)
    payload["self_reported_guess"] = is_reported_guess(body.self_reported_guess)
    payload_hash = idempotency.fingerprint(payload)
    item, question = _read_for_write(db, item_id)
    key, plan_snapshot, replay = _admit(db, item, body, payload_hash)
    if replay is not None:
        return replay
    # Model-based grading runs outside SQLite's write lock. Recheck the bound
    # question, slot and reveal state before saving anything.
    if question.type in SUBJECTIVE_TYPES:
        version, binding = item.version, _answer_binding(question)
        db.commit()
        grade = grade_question(question, body.answer)
        item, question = _read_for_write(db, item_id)
        current_key, plan_snapshot, replay = _admit(db, item, body, payload_hash)
        if replay is not None:
            return replay
        if current_key != key or item.version != version or _answer_binding(question) != binding:
            raise error(409, "SOURCE_CHANGED", "复习题目或排期已改变，请刷新后重试")
    else:
        grade = grade_question(question, body.answer)
    revealed = _revealed_today(db, item.user_id, question.id, srs.now())
    result = _record(db, item, question, body, grade, revealed, plan_snapshot)
    if key is not None:
        idempotency.save_completed(db, RECEIPT_SCOPE, key, payload_hash, {
            "receipt": result, "bound": body.review_token is not None or body.plan_context is not None,
        })
    return result


def _record(db, item, question, body, grade, revealed, plan_snapshot):
    guessed = is_reported_guess(body.self_reported_guess)
    confidence = "guessed" if guessed else body.confidence_level
    used_answer = body.used_answer or revealed
    srs.schedule(item, grade.correct, body.quality, confidence, used_hint=body.used_hint or used_answer)
    points = points_for_question(db, question)
    before = {kp.id: kp.understanding_status for kp in points}
    for kp in points:
        touch(kp, correct=grade.correct if body.quality is None else body.quality >= 3)
    history = ReviewHistory(
        user_id=item.user_id, review_item_id=item.id, answer=body.answer, correct=grade.correct,
        quality=body.quality, interval_days=item.interval_days, due_at=item.due_at, status=item.status,
        created_at=item.last_reviewed_at,
    )
    db.add(history)
    db.flush()
    admitted = [obligation for obligation in (plan_snapshot or {}).get("obligations", [])
                if obligation.get("kind") == "srs"]
    if body.review_token is not None and not admitted:
        # The signed quick-review path already checked the due slot and quota.
        admitted = [{"kind": "srs", "ref_id": item.id, "slot": item.reviews_today}]
    evidence_recorded = record_question_evidence(
        db, question, source="review", correct=grade.correct,
        dedupe_key="review:" + history.id, created_at=history.created_at,
        detail={"origin_table": "review_history", "origin_id": history.id,
                "answer": body.answer, "question_summary": question.stem,
                "plan_srs_admitted": admitted},
        **body.model_copy(update={"used_answer": used_answer, "confidence_level": confidence}).model_dump(
            exclude={"answer", "quality", "plan_context", "idempotency_key", "review_token"}),
    )
    if (grade.correct and confidence in {"guessed", "eliminated"}) or (body.self_note and body.self_note.strip()):
        from ...services.knowledge.memory_bank import record_self_eval_memory
        record_self_eval_memory(
            db, user_id=item.user_id, question=question, correct=grade.correct,
            confidence_level=confidence, self_note=body.self_note,
            source_ref=f"review_history:{history.id}",
        )
    error_cause = previous_error_cause(db, question) if not grade.correct else None
    if not grade.correct:
        # T41：复习答错同样进入错题三态；独立性沿用本次作答的服务端记录。
        from ...services.review.mistake_states import record_wrong_answer, subject_id_for_question
        record_wrong_answer(
            db, user_id=item.user_id, kind="review_history", ref_id=history.id,
            question=question, answer=body.answer, graded=True, correct=False,
            independent=not (body.used_hint or used_answer or guessed),
            subject_id=subject_id_for_question(db, question),
            occurred_at=history.created_at, source="review",
            reference_answer=question.answer, explanation=question.explanation,
        )
    from ...services.wisdom.wisdom_observations import emit_domain_signal
    emit_domain_signal(
        db,
        item.user_id,
        origin_kind="review",
        origin_key=f"review:{history.id}",
        focus_key=f"q:{question.id}",
        correct=grade.correct,
        urgent_title=f"复习答错：{question.stem[:40]}",
        urgent_summary=f"review_item:{item.id}",
    )
    metadata = review_metadata(db, question, points=points, document_id=item.document_id)
    from ..knowledge.knowledge_evidence import STATUSES

    changes = [{"knowledge_point_id": kp.id, "before": before[kp.id],
                "after": kp.understanding_status, "calibrated": kp.calibrated} for kp in points]
    if not grade.correct or (body.quality is not None and body.quality < 3):
        action = "relearn"
    elif body.used_hint or used_answer or confidence in {"guessed", "eliminated"}:
        action = "independent_retest"
    elif any(not kp.calibrated or kp.understanding_status not in STATUSES[4:] for kp in points):
        action = "independent_retest"
    elif any(kp.understanding_status == STATUSES[4] for kp in points):
        action = "explain"
    else:
        action = "spaced_review"
    return AttemptOut(mastery_transition=getattr(question, "mastery_transition", None), mastery_changes=changes, next_action=action, correct=grade.correct, next_due_at=item.due_at,
                      consecutive_correct=item.consecutive_correct,
                      interval_days=item.interval_days, ease=item.ease, status=item.status,
                      error_cause=error_cause, evidence_recorded=evidence_recorded, independent_count=metadata["independent_count"],
                      source_document_id=metadata["source_document_id"], source_locator=metadata["source_locator"],
                      attempt_ref={"kind": "review_history", "id": history.id,
                                   "question_key": question.id})

