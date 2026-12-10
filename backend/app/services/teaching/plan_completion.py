"""教域：R7 单完成账、已提交动作验证及 v1/v2 义务兼容。"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError

from ...models import (DailyTaskCompletion, IdempotentRequest, KnowledgeEvidence, LearningEvent, MistakeState,
                      ReviewHistory, ReviewItem, UserSettings, UserWord, WordReview, new_id, now)
from .daily_plan import error, _budget, _completed_minutes
from .plan_execution import (begin_write, owned, token_payload,
                             validate_execution)
from ..review.srs import review_date


def obligations_of(snapshot):
    """v1 SRS maps to slot one; v1 redo maps to its historical first cycle."""
    if isinstance(snapshot.get("obligations"), list) and snapshot["obligations"]:
        return [dict(o) for o in snapshot["obligations"] if isinstance(o, dict)]
    obligations = []
    for ref in snapshot.get("question_refs") or []:
        kind, identifier = ref.get("kind"), ref.get("id")
        if kind == "review_item":
            obligations.append({"kind": "srs", "ref_id": identifier,
                                "question_key": ref.get("question_key"), "slot": 1})
        elif kind == "mistake":
            obligations.append({"kind": "mistake_redo", "ref_id": identifier,
                                "question_key": ref.get("question_key"), "cycle": 1})
        elif snapshot.get("kind") == "practice":
            obligations.append({"kind": "practice", "ref_id": snapshot.get("block_id") or identifier,
                                "question_key": ref.get("question_key") or identifier})
    if not obligations:
        action = snapshot.get("action") or {}
        obligations.append({"kind": snapshot.get("kind"),
                            "ref_id": action.get("ref_id") or snapshot.get("block_id") or snapshot.get("target_point"),
                            "question_key": snapshot.get("block_id") or ""})
    return obligations


def canonical_keys(snapshot):
    keys = set()
    for obligation in obligations_of(snapshot):
        kind, identifier = obligation.get("kind"), obligation.get("ref_id")
        suffix = obligation.get("slot", 1) if kind == "srs" else (
            obligation.get("cycle", 1) if kind == "mistake_redo" else "")
        question_key = obligation.get("question_key") or ""
        if kind == "practice" and not snapshot.get("block_id"):
            # v1 weak-point snapshots use the question id, as does v2.
            identifier = question_key
        keys.add(f"{kind}:{identifier}:{suffix}" if kind in {"srs", "mistake_redo", "word", "retention"}
                 else f"{kind}:{identifier}:{question_key}")
    return keys


def read_completions(db, user_id, day):
    return list(db.scalars(select(DailyTaskCompletion).where(
        DailyTaskCompletion.user_id == user_id, DailyTaskCompletion.day == day,
    ).order_by(DailyTaskCompletion.completed_at, DailyTaskCompletion.task_id)))


def task_content(db, *, user_id, task_id, task_token):
    _, day, snapshot = token_payload(user_id, task_id, task_token)
    action = snapshot.get("action")
    review = snapshot.get("kind") == "review"
    if review:
        from .exam_guard import guard

        guard(db)
    content = validate_execution(db, user_id, snapshot, day)
    if review:
        from ..review.review_obligation import token_for

        item_id = action["ref_id"] if action else snapshot["question_refs"][0]["id"]
        item = owned(db, ReviewItem, item_id, user_id)
        content["review_token"] = token_for(item, now())
    return {"task_id": task_id, "action": action, "source": snapshot.get("source"),
            "block_id": snapshot.get("block_id"), **content}


def _refs(action_refs):
    result = []
    for ref in action_refs or []:
        ref = ref.model_dump() if hasattr(ref, "model_dump") else ref
        if not isinstance(ref, dict) or not ref.get("kind") or not ref.get("id"):
            raise error(422, "ACTION_MISMATCH", "动作回执格式不正确")
        clean = {key: ref.get(key) for key in ("kind", "id", "question_key")}
        if clean not in result:
            result.append(clean)
    return result


def _mismatch(message="动作回执与计划任务不一致"):
    raise error(422, "ACTION_MISMATCH", message)


def _same_day(stamp, day):
    if stamp is None or review_date(stamp) != day:
        _mismatch("动作回执不属于当前学习日")


def _history(db, user_id, ref, obligation, day):
    if ref["kind"] != "review_history":
        return False
    history = owned(db, ReviewHistory, ref["id"], user_id)
    item = owned(db, ReviewItem, history.review_item_id, user_id)
    if history.review_item_id != obligation.get("ref_id"):
        return False
    if (item.question_id != obligation.get("question_key")
            or ref.get("question_key") not in (None, item.question_id)):
        _mismatch()
    _same_day(history.created_at, day)
    # The committed history order remains valid after due_at/status advance.
    histories = list(db.scalars(select(ReviewHistory).where(
        ReviewHistory.user_id == user_id, ReviewHistory.review_item_id == item.id,
    ).order_by(ReviewHistory.created_at, ReviewHistory.id)))
    today = [row.id for row in histories if review_date(row.created_at) == day]
    if today.index(history.id) + 1 != obligation.get("slot", 1):
        _mismatch("复习动作与计划尝试次数不一致")
    if obligation.get("slot", 1) == 1:
        evidence = db.scalar(select(KnowledgeEvidence).where(
            KnowledgeEvidence.user_id == user_id,
            KnowledgeEvidence.dedupe_key == "review:" + history.id))
        admitted = (evidence.detail or {}).get("plan_srs_admitted", []) if evidence is not None else []
        if not any(o.get("ref_id") == item.id and o.get("slot") == 1 for o in admitted if isinstance(o, dict)):
            # Legacy/manual actions remain valid learning facts. They can only be
            # billed when their first attempt fell inside that day's first-item
            # quota; later submissions cannot invalidate an earlier legal action.
            start = datetime.combine(day, datetime.min.time()) - timedelta(hours=8)
            tie = text("review_history.rowid") if db.get_bind().dialect.name == "sqlite" else ReviewHistory.id
            firsts = list(db.execute(select(ReviewHistory.review_item_id, ReviewHistory.id).where(
                ReviewHistory.user_id == user_id, ReviewHistory.created_at >= start,
                ReviewHistory.created_at < start + timedelta(days=1),
            ).order_by(ReviewHistory.created_at, tie)))
            identities = list(dict.fromkeys(row.review_item_id for row in firsts))
            settings = db.get(UserSettings, user_id)
            quota = settings.review_daily_quota if settings else 10
            if identities.index(item.id) >= quota:
                raise error(409, "REVIEW_QUOTA_EXCEEDED", "该手动作答超出今日计划复习首题配额")
    return True


def _redo(db, user_id, refs, obligation, day):
    """A persisted redo-verification is required, including a rejected verification."""
    state = owned(db, MistakeState, obligation.get("ref_id"), user_id)
    cycle = obligation.get("cycle", 1)
    transitions = list(db.scalars(select(LearningEvent).where(
        LearningEvent.user_id == user_id, LearningEvent.kind == "note",
        LearningEvent.detail["event_type"].as_string() == "mistake_transition",
        LearningEvent.detail["mistake_id"].as_string() == state.id,
    ).order_by(LearningEvent.created_at.desc(), LearningEvent.id.desc())))
    for event in transitions:
        detail = event.detail or {}
        if detail.get("cycle") != cycle or detail.get("from") != "corrected":
            continue
        if not (detail.get("to") == "redo_passed" or detail.get("rejection_reason")):
            continue
        verification_refs = [ref for ref in refs if ref["kind"] == "mistake_verification" and ref["id"] == event.id]
        attempt_ref = detail.get("attempt_ref")
        matching = any(ref == attempt_ref for ref in refs)
        if not (verification_refs or matching):
            continue
        expected_key = obligation.get("question_key")
        allowed_keys = {None, expected_key}
        if state.block_id and expected_key == f"block:{state.block_id}:{state.question_key}":
            allowed_keys.add(state.question_key)
        if any(ref.get("question_key") not in allowed_keys for ref in verification_refs):
            _mismatch()
        _same_day(event.created_at, day)
        if not isinstance(attempt_ref, dict):
            _mismatch("复做核验缺少可核实的原始作答")
        from ..review.mistake_states import resolve_attempt
        attempt = resolve_attempt(db, user_id, attempt_ref)
        _same_day(attempt.occurred_at, day)
        question_key = attempt.question_id or attempt.question_key
        expected = obligation.get("question_key")
        if attempt.block_id and expected == f"block:{attempt.block_id}:{question_key}":
            question_key = expected
        if not attempt.graded or (expected and question_key != expected):
            _mismatch()
        if not detail.get("rejection_reason"):
            evidence_ids = detail.get("evidence_ids") or []
            evidence = list(db.scalars(select(KnowledgeEvidence).where(
                KnowledgeEvidence.user_id == user_id, KnowledgeEvidence.id.in_(evidence_ids),
                KnowledgeEvidence.dedupe_key == attempt.evidence_key,
                KnowledgeEvidence.correct.is_(True), KnowledgeEvidence.independent.is_(True))))
            if not attempt.correct or attempt.independent is not True or not evidence:
                _mismatch("复做通过缺少独立正确的原始证据")
            if state.cycle == cycle and (state.status != "redo_passed"
                                         or state.redo_evidence_id not in evidence_ids):
                _mismatch("复做通过状态与核验记录不一致")
        used = [i for i, ref in enumerate(refs) if ref in verification_refs or ref == attempt_ref]
        return ("needs_work" if detail.get("rejection_reason") else "completed"), used
    _mismatch("必须先完成本轮复做核验，再同步计划")


def validate_action_refs(db, user_id, snapshot, refs, day):
    if not refs:
        raise error(422, "ACTION_REQUIRED", "此任务需要已提交的动作回执")
    receipt_models = {"review_history": ReviewHistory, "learning_event": LearningEvent,
                      "mistake_verification": LearningEvent, "word_review": WordReview}
    for ref in refs:
        model = receipt_models.get(ref["kind"])
        if model is not None:
            owned(db, model, ref["id"], user_id)
    outcome = "completed"
    used = set()
    for obligation in obligations_of(snapshot):
        kind, identifier = obligation.get("kind"), obligation.get("ref_id")
        if kind == "srs":
            matches = [i for i, ref in enumerate(refs) if _history(db, user_id, ref, obligation, day)]
        elif kind == "mistake_redo":
            redo_outcome, matches = _redo(db, user_id, refs, obligation, day)
            if redo_outcome == "needs_work":
                outcome = "needs_work"
        else:
            matches = []
            for i, ref in enumerate(refs):
                if kind == "word" and ref["kind"] == "word_review":
                    row = owned(db, WordReview, ref["id"], user_id)
                    if row.word == identifier and ref.get("question_key") in (None, row.word):
                        _same_day(row.created_at, day)
                        matches.append(i)
                elif ref["kind"] == "learning_event":
                    event = owned(db, LearningEvent, ref["id"], user_id)
                    detail = event.detail if isinstance(event.detail, dict) else {}
                    if kind == "retention":
                        valid = event.kind == "retention" and detail.get("check_event_id") == identifier
                    elif snapshot.get("kind") == "watch":
                        valid = event.kind == "lecture" and event.block_id == snapshot.get("block_id")
                    else:
                        valid = (event.kind == "practice" and detail.get("graded") is True
                                 and event.block_id == snapshot.get("block_id")
                                 and str(event.question_id or detail.get("question_id")) == str(obligation.get("question_key")))
                    if valid:
                        _same_day(event.created_at, day)
                        matches.append(i)
                elif kind in {"practice", "question"} and ref["kind"] in {"quiz_attempt", "block_attempt"}:
                    from ..review.mistake_states import resolve_attempt
                    attempt = resolve_attempt(db, user_id, ref)
                    if attempt.graded and (attempt.question_id or attempt.question_key) == obligation.get("question_key"):
                        _same_day(attempt.occurred_at, day)
                        matches.append(i)
            if kind == "word" and not matches:
                # A v2 word obligation may use its UserWord id as ref_id.
                word = db.get(UserWord, identifier)
                if word is not None and word.user_id == user_id:
                    for i, ref in enumerate(refs):
                        if ref["kind"] == "word_review":
                            row = owned(db, WordReview, ref["id"], user_id)
                            if row.word == word.word:
                                _same_day(row.created_at, day)
                                matches.append(i)
        if not matches:
            _mismatch()
        used.update(matches)
    if len(used) != len(refs):
        _mismatch("请求包含不属于此任务的动作回执")
    return outcome


def complete_task(db, *, user_id, task_id, task_token, idempotency_key=None, action_refs=None):
    payload, day, snapshot = token_payload(user_id, task_id, task_token)
    refs = _refs(action_refs)
    key = (idempotency_key or "").strip() or None
    if key is not None and len(key) > 200:
        raise error(422, "INVALID_TOKEN", "幂等键不得超过 200 字符")
    fingerprint = hashlib.sha256(json.dumps(
        {"task_id": task_id, "minutes": payload["m"], "refs": sorted(refs, key=lambda r: (r["kind"], r["id"]))},
        sort_keys=True).encode()).hexdigest()
    try:
        begin_write(db)
        claim = db.scalar(select(IdempotentRequest).where(
            IdempotentRequest.user_id == user_id, IdempotentRequest.scope == "plan_complete_v2",
            IdempotentRequest.key == key)) if key else None
        if claim is not None:
            if claim.payload_hash != fingerprint:
                raise error(409, "IDEMPOTENCY_CONFLICT", "幂等键已用于不同的完成请求")
            if claim.response:
                return claim.response
        rows = read_completions(db, user_id, day)
        existing = next((row for row in rows if row.task_id == task_id), None)
        keys = canonical_keys(snapshot)
        overlaps = [row for row in rows if canonical_keys(row.task_snapshot or {}) & keys]
        covered = set().union(*(canonical_keys(row.task_snapshot or {}) for row in overlaps)) if overlaps else set()
        v2 = snapshot.get("token_version") == 2
        if v2:
            outcome = validate_action_refs(db, user_id, snapshot, refs, day)
        else:
            outcome = "completed"
        minutes = int(payload["m"])
        if existing is not None or keys <= covered:
            result = {"task_id": task_id, "completed_minutes": existing.minutes if existing else 0,
                      "remaining_minutes": max(0, _budget(db) - _completed_minutes(db, user_id, day)),
                      "outcome": outcome, "verification_state": "verified" if v2 else "legacy_unverified",
                      "saved_action_refs": refs}
        elif not v2 and not overlaps:
            from .daily_plan import complete_task as legacy_complete
            result = legacy_complete(db, user_id=user_id, task_id=task_id, task_token=task_token,
                                     idempotency_key=idempotency_key or "")
            return {**result, "outcome": "completed", "verification_state": "legacy_unverified", "saved_action_refs": []}
        else:
            # A merged action costs the maximum obligation duration. Charge only its
            # remaining delta if one obligation was completed under an older task id.
            minutes = max(0, minutes - max((row.minutes for row in overlaps), default=0))
            done, budget = _completed_minutes(db, user_id, day), _budget(db)
            if done + minutes > budget:
                raise error(409, "BUDGET_EXCEEDED", "今日任务分钟预算已用完")
            saved = {**snapshot, "action_refs": refs, "outcome": outcome,
                     "obligations": obligations_of(snapshot)}
            db.add(DailyTaskCompletion(user_id=user_id, day=day, task_id=task_id, minutes=minutes,
                                       task_snapshot=saved, completed_at=now()))
            db.flush()
            result = {"task_id": task_id, "completed_minutes": minutes,
                      "remaining_minutes": max(0, budget - done - minutes), "outcome": outcome,
                      "verification_state": "verified" if v2 else "legacy_unverified", "saved_action_refs": refs}
        if key:
            db.add(IdempotentRequest(user_id=user_id, scope="plan_complete_v2", key=key,
                                    payload_hash=fingerprint, token=new_id(), status="completed",
                                    response=result, lease_expires_at=now() + timedelta(minutes=15)))
        db.commit()
        return result
    except (IntegrityError, OperationalError) as exc:
        db.rollback()
        raise error(409, "BUDGET_EXCEEDED", "计划正在被并发处理，请用原请求重试") from exc
    except Exception:
        db.rollback()
        raise
