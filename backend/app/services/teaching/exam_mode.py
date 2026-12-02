"""教域：短写事务内的开考、草稿 CAS、不可变封卷和惰性超时收口。"""
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import null, select, update

from ...config import get_settings
from ..platform.auth_context import current_user_id
from ...models import CourseLesson, KnowledgePoint, KnowledgePointQuestion, LearningEvent, Question, QuestionVariant, Quiz, QuizAttempt, now
from . import exam_projection
from ..platform import idempotency
from ..materials.documents import owned
from .answer_key import answer_document_scope, reference_fields, resolve_answer


def require_enabled():
    if not get_settings().exam_mode_enabled:
        raise HTTPException(404, "考试模式未启用")


def lock(db):
    """SQLite no-op 写锁与所有考试写操作串行；获得锁后才读取服务端时钟。"""
    db.execute(update(Quiz).where(Quiz.user_id == current_user_id()).values(id=Quiz.id))
    db.expire_all()
    return now()


def get_attempt(db, quiz_id, attempt_id):
    owned(db, Quiz, quiz_id)
    attempt = owned(db, QuizAttempt, attempt_id)
    if attempt.quiz_id != quiz_id or attempt.contract_version != 1:
        raise HTTPException(404, "未找到考试记录")
    return attempt


def active_for(db, quiz_id=None):
    query = select(QuizAttempt).where(QuizAttempt.user_id == current_user_id(),
                                    QuizAttempt.status == "in_progress", QuizAttempt.contract_version == 1)
    if quiz_id is not None:
        query = query.where(QuizAttempt.quiz_id == quiz_id)
    return db.scalar(query)


def seal(attempt, stamp, reason):
    answers = attempt.draft_json.get("answers", {})
    attempt.answers = {q["id"]: answers.get(q["id"], {}).get("answer", "") for q in attempt.question_snapshot}
    attempt.results = [{"question_id": q["id"], "your_answer": attempt.answers[q["id"]],
                        "correct": None, "score": None,
                        "grading_status": "pending" if attempt.answers[q["id"]].strip() else "unanswered"}
                       for q in attempt.question_snapshot]
    attempt.status = "submitted"
    attempt.submitted_mode = reason
    attempt.submitted_at = attempt.deadline_at if reason == "timeout" else stamp
    attempt.finalized_at = stamp
    attempt.timeout_unanswered = sum(r["grading_status"] == "unanswered" for r in attempt.results) if reason == "timeout" else 0
    attempt.grading_state = "pending" if any(r["grading_status"] == "pending" for r in attempt.results) else "complete"
    attempt.version += 1


def expire(attempt, stamp):
    if attempt.status == "in_progress" and attempt.mode == "strict" and stamp >= attempt.deadline_at:
        seal(attempt, stamp, "timeout")
        return True
    return False


def reconcile_expired(db):
    """可在 GET 调用；仅冻结已保存答案，不调用 LLM 或制造证据。"""
    candidate = active_for(db)
    if not candidate or candidate.mode != "strict" or now() < candidate.deadline_at:
        return candidate
    stamp = lock(db)
    candidate = active_for(db)
    if candidate:
        expire(candidate, stamp)
    db.commit()
    return active_for(db)


def snapshot(db, quiz):
    questions = list(db.scalars(select(Question).where(
        Question.quiz_id == quiz.id, Question.user_id == quiz.user_id).order_by(Question.ordinal)))
    if not questions:
        raise HTTPException(422, "测验没有题目")
    history = list(db.scalars(select(QuizAttempt).where(
        QuizAttempt.quiz_id == quiz.id, QuizAttempt.user_id == quiz.user_id, QuizAttempt.status == "submitted")))
    exposed = {r.get("question_id") for a in history if a.contract_version == 0 or a.revealed_at
               for r in a.results or []}
    for event in db.scalars(select(LearningEvent).where(LearningEvent.user_id == quiz.user_id, LearningEvent.kind == "note")):
        if (event.detail or {}).get("event_type") == "answer_revealed":
            exposed.add(event.question_id or event.detail.get("question_id"))
    result = []
    document_ids = answer_document_scope(db, quiz.document_ids)
    for q in questions:
        data = {key: getattr(q, key) for key in ("id", "ordinal", "type", "stem", "options", "answer",
                "explanation", "difficulty", "source_document_id", "source_quote", "kp_analysis")}
        data["point_ids"] = list(db.scalars(select(KnowledgePoint.id).join(KnowledgePointQuestion).where(
            KnowledgePointQuestion.question_id == q.id, KnowledgePoint.user_id == quiz.user_id)))
        data["prior_exposure"] = q.id in exposed
        if q.type in {"short_answer", "calculation"}:
            # Resolve only existing user/official references. No model call under
            # the start transaction, and no new reference after the timer starts.
            reference = reference_fields(resolve_answer(db, q, document_ids, allow_ai=False))
            data["answer"] = reference["reference_answer"]
            data["prior_exposure"] |= reference["answer_source"] == "user"
        else:
            reference = {"reference_answer": q.answer, "answer_source": "builtin", "reference_confidence": "high"}
        data["reference"] = reference
        result.append(data)
    return result


def start(db, quiz_id, body, key=None):
    require_enabled()
    # Validate ownership before claiming an idempotency key.
    owned(db, Quiz, quiz_id)

    def action():
        stamp = lock(db)
        quiz = owned(db, Quiz, quiz_id)
        if quiz.activity_kind in {"formative", "practice"} or db.scalar(select(CourseLesson.id).where(
            CourseLesson.quiz_id == quiz_id)) or db.scalar(select(QuestionVariant.id).where(QuestionVariant.quiz_id == quiz_id)):
            raise HTTPException(422, "随堂测和变式练习不进入考试模式")
        if key:
            prior = db.scalar(select(QuizAttempt).where(QuizAttempt.user_id == quiz.user_id, QuizAttempt.start_key == key))
            if prior:
                if prior.quiz_id != quiz_id:
                    raise HTTPException(409, "开考键已用于其他测验")
                expire(prior, stamp)
                return {"attempt_id": prior.id}
        active = active_for(db)
        if active:
            expire(active, stamp)
            db.flush()
            if active.status == "in_progress":
                if active.quiz_id == quiz_id:
                    return {"attempt_id": active.id}
                raise HTTPException(409, {"code": "EXAM_ALREADY_ACTIVE", "attempt_id": active.id, "quiz_id": active.quiz_id})
        frozen = snapshot(db, quiz)
        seconds = body.time_limit_seconds or exam_projection.estimate(frozen)["suggested_seconds"]
        attempt = QuizAttempt(quiz_id=quiz_id, user_id=quiz.user_id, score=None, submitted_at=null(),
            mode=body.mode, timing_choice=body.timing_choice or ("strict" if body.mode == "strict" else
                "custom" if body.time_limit_seconds else "suggested"), time_limit_seconds=seconds,
            started_at=stamp, deadline_at=stamp + timedelta(seconds=seconds) if body.mode == "strict" else None,
            status="in_progress", activity_kind="summative", contract_version=1, question_snapshot=frozen,
            draft_json={"answers": {}, "assistance": {}}, answers={}, results=[], grading_state="pending", start_key=key)
        # Starting a legacy, standalone quiz explicitly opts this quiz into v1 authority.
        quiz.activity_kind = "summative"
        db.add(attempt)
        db.flush()
        return {"attempt_id": attempt.id}

    identity = idempotency.execute(db, "exam.start", key, {"quiz_id": quiz_id, **body.model_dump()}, action)
    return read(db, quiz_id, identity["attempt_id"])


def read(db, quiz_id, attempt_id):
    attempt = get_attempt(db, quiz_id, attempt_id)
    if attempt.status == "in_progress" and attempt.mode == "strict" and now() >= attempt.deadline_at:
        stamp = lock(db)
        attempt = get_attempt(db, quiz_id, attempt_id)
        expire(attempt, stamp)
        db.commit()
    return exam_projection.progress(attempt, now())


def current(db, quiz_id):
    owned(db, Quiz, quiz_id)
    # Return latest v1 even after a lazy timeout, so reload can display its result.
    attempt = db.scalar(select(QuizAttempt).where(QuizAttempt.quiz_id == quiz_id,
        QuizAttempt.user_id == current_user_id(), QuizAttempt.contract_version == 1)
        .order_by(QuizAttempt.started_at.desc(), QuizAttempt.id.desc()).limit(1))
    return read(db, quiz_id, attempt.id) if attempt else None


def apply_answers(attempt, answers, revision):
    if revision != attempt.version:
        raise HTTPException(409, {"code": "DRAFT_CONFLICT", "draft_revision": attempt.version})
    identifiers = {q["id"] for q in attempt.question_snapshot}
    if len({a.question_id for a in answers}) != len(answers) or any(a.question_id not in identifiers for a in answers):
        raise HTTPException(422, "答案重复或不属于本场题集")
    flags = {k: dict(v) for k, v in attempt.draft_json.get("assistance", {}).items()}
    for a in answers:
        prior = flags.get(a.question_id, {})
        flags[a.question_id] = {"used_hint": prior.get("used_hint", False) or a.used_hint,
                                "used_answer": prior.get("used_answer", False) or a.used_answer}
    attempt.draft_json = {"answers": {a.question_id: a.model_dump(exclude={"question_id"}) for a in answers},
                          "assistance": flags}


def save(db, quiz_id, attempt_id, body, key=None):
    get_attempt(db, quiz_id, attempt_id)
    reconcile_expired(db)  # Commit expiration even when a subsequent write returns 409.

    def action():
        stamp = lock(db)
        attempt = get_attempt(db, quiz_id, attempt_id)
        if expire(attempt, stamp):
            db.commit()
        if attempt.status != "in_progress":
            raise HTTPException(409, {"code": "EXAM_EXPIRED" if attempt.submitted_mode == "timeout" else "EXAM_CLOSED"})
        apply_answers(attempt, body.answers, body.draft_revision)
        attempt.version += 1
        attempt.draft_saved_at = stamp
        db.flush()
        return {"attempt_id": attempt.id, "draft_revision": attempt.version}

    idempotency.execute(db, "exam.draft:" + attempt_id, key, body.model_dump(), action)
    return read(db, quiz_id, attempt_id)


def submit(db, quiz_id, attempt_id, body, key=None, *, reconcile=False):
    get_attempt(db, quiz_id, attempt_id)
    reconcile_expired(db)

    def action():
        stamp = lock(db)
        attempt = get_attempt(db, quiz_id, attempt_id)
        expired = expire(attempt, stamp)
        if attempt.status == "in_progress" and not reconcile:
            if body.answers is not None:
                apply_answers(attempt, body.answers, body.draft_revision)
            elif body.draft_revision is not None and body.draft_revision != attempt.version:
                raise HTTPException(409, {"code": "DRAFT_CONFLICT", "draft_revision": attempt.version})
            seal(attempt, stamp, "manual")
        db.flush()
        return {"attempt_id": attempt.id, "late_payload_ignored": expired and body.answers is not None}

    receipt = idempotency.execute(db, ("exam.reconcile:" if reconcile else "exam.submit:") + attempt_id,
                                  key, body.model_dump(), action)
    attempt = get_attempt(db, quiz_id, attempt_id)
    if attempt.status == "submitted" and attempt.grading_state != "complete":
        from .exam_grading import grade_attempt
        attempt = grade_attempt(db, attempt)
    result = exam_projection.progress(attempt, now())
    result["late_payload_ignored"] = receipt["late_payload_ignored"] or (
        attempt.submitted_mode == "timeout" and body.answers is not None)
    return result


def close_expired(db, *, apply=False):
    """离线批量封卷，不判分；默认 dry-run。没有内容转换，答案按原字串保存。"""
    stamp = now()
    query = select(QuizAttempt).where(QuizAttempt.contract_version == 1, QuizAttempt.status == "in_progress",
                                    QuizAttempt.mode == "strict", QuizAttempt.deadline_at <= stamp)
    if apply:
        db.execute(update(QuizAttempt).where(QuizAttempt.status == "in_progress").values(id=QuizAttempt.id))
        db.expire_all()
        stamp = now()
    attempts = list(db.scalars(query))
    report = {"dry_run": not apply, "count": len(attempts), "character_changes": 0,
              "samples": [{"attempt_id": a.id, "before": a.status, "after": "submitted",
                           "answers_before": a.draft_json.get("answers", {}),
                           "answers_after": {q["id"]: a.draft_json.get("answers", {}).get(q["id"], {}).get("answer", "")
                                             for q in a.question_snapshot}} for a in attempts[:3]]}
    if apply:
        for attempt in attempts:
            expire(attempt, stamp)
        db.commit()
    return report
