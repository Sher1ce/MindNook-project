from collections import defaultdict
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from ...config import get_settings
from ...db import get_db
from ...models import LearningEvent, Question, ReviewHistory, ReviewItem, UserSettings, now
from ...schemas import (AttemptIn, AttemptOut, OK, ReviewDeferIn, ReviewHistoryOut, ReviewOut,
                      ReviewSettingsIn, ReviewStats, ReviewSubject)
from ...services.platform.auth_context import current_user_id
from ...services.materials.documents import owned
from ...services.teaching.quiz import grade_question
from ...services.review.srs import review_date, schedule
from ...services.review.review_metadata import review_metadata
from ...services.review.review_queue import due_queue, is_due, quota_for, review_rows, reviewed_today
from ...services.knowledge.knowledge import points_for_question, touch
from ...services.platform.concurrency import atomic_update
from ...services.knowledge.knowledge_evidence import is_reported_guess, record_question_evidence
from ...services.platform import idempotency
from ...services.teaching.plan_execution import validate_plan_context
from ...services.platform import entry_compat

router = APIRouter(prefix="/review", tags=["复习"])


@router.get("/items", response_model=list[ReviewOut], deprecated=True,
            description=entry_compat.DESCRIPTION + " due=false 全量目录暂保留；item_id/limit/quota/ignore_quota 保持兼容。",
            dependencies=[Depends(entry_compat.compatibility_headers)])
def list_review(due: bool = True, limit: int = Query(50, ge=1, le=500), item_id: str | None = None,
                subject_id: str | None = None, quota: int | None = Query(None, ge=1, le=500),
                ignore_quota: bool = False, db: Session = Depends(get_db)):
    timestamp = now()
    queue = entry_compat.review_due_rows if get_settings().r7_compat_projection else due_queue
    rows = queue(db, subject_id, quota, ignore_quota, timestamp) if due else review_rows(db, subject_id)
    if not due and not ignore_quota:
        rows = rows[:quota if quota is not None else quota_for(db)]
    if item_id is not None:
        rows = [row for row in rows if row[0].id == item_id]
    return entry_compat.serialize_reviews(db, rows[:limit], timestamp)


@router.post("/items/{item_id}/check")
def check_review(item_id: str, body: AttemptIn, db: Session = Depends(get_db)):
    item = owned(db, ReviewItem, item_id)
    question = owned(db, Question, item.question_id)
    grade = grade_question(question, body.answer)
    # T41：/check 会展示参考答案，必须留下服务端标记，防止随后声称 used_answer=false。
    db.add(LearningEvent(
        user_id=item.user_id, subject_id=None, kind="note",
        detail={"event_type": "answer_revealed", "review_item_id": item.id,
                "question_id": question.id},
    ))
    db.commit()
    # Answer reveal keeps its original semantics (answer + explanation), but the
    # internal kp_analysis notes stay server-side.
    return {"correct": grade.correct, "correct_answer": question.answer,
            "explanation": question.explanation}


def answer_revealed_today(db: Session, user_id: str, item_id: str) -> bool:
    """今天是否在复习预览里看过这道题的答案（北京时间学习日）。"""
    day = review_date(now())
    start = datetime.combine(day, datetime.min.time()) - timedelta(hours=8)
    rows = db.scalars(select(LearningEvent).where(
        LearningEvent.user_id == user_id, LearningEvent.kind == "note",
        LearningEvent.created_at >= start,
    ))
    for row in rows:
        detail = row.detail or {}
        if detail.get("event_type") == "answer_revealed" and detail.get("review_item_id") == item_id:
            return True
    return False


@router.post("/items/{item_id}/attempt", response_model=AttemptOut)
def attempt_review(item_id: str, body: AttemptIn, db: Session = Depends(get_db),
                   idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    key = idempotency.request_key(idempotency_key, body.idempotency_key)
    if key is None and body.plan_context is not None:
        key = "plan:" + body.plan_context.task_id
    # Existing clients can replay keys written before the optional guess field existed.
    excluded = {"self_reported_guess"} if body.self_reported_guess is None else set()
    try:
        return idempotency.execute(db, "review_attempt:" + item_id, key, body.model_dump(exclude=excluded),
                                   lambda: _attempt_review(db, item_id, body))
    except HTTPException as exc:
        if exc.status_code == 409 and isinstance(exc.detail, str) and "不同的请求内容" in exc.detail:
            raise HTTPException(409, detail={"code": "IDEMPOTENCY_CONFLICT", "message": exc.detail}) from exc
        raise


def _attempt_review(db, item_id, body):
    plan_snapshot = validate_plan_context(db, user_id=current_user_id(),
                                         plan_context=body.plan_context,
                                         action_kind="review_item", ref_id=item_id)
    item = owned(db, ReviewItem, item_id)
    question = owned(db, Question, item.question_id)
    if item.last_review_date == review_date(now()) and item.reviews_today >= 2:
        raise HTTPException(409, "这道题今天已复习两次，请明天继续")
    revealed = answer_revealed_today(db, item.user_id, item.id)
    # Release the read transaction while grading. The version check protects the subsequent write.
    if body.plan_context is None:
        db.commit()
    grade = grade_question(question, body.answer)
    guessed = is_reported_guess(body.self_reported_guess)
    confidence = "guessed" if guessed else body.confidence_level
    schedule(item, grade.correct, body.quality, confidence, used_hint=body.used_hint)
    points = points_for_question(db, question)
    for kp in points:
        touch(kp, correct=grade.correct if body.quality is None else body.quality >= 3)
    history = ReviewHistory(
        user_id=item.user_id, review_item_id=item.id, answer=body.answer, correct=grade.correct,
        quality=body.quality, interval_days=item.interval_days, due_at=item.due_at, status=item.status,
        created_at=item.last_reviewed_at,
    )
    db.add(history)
    db.flush()
    used_answer = body.used_answer or revealed
    evidence_recorded = record_question_evidence(
        db, question, source="review", correct=grade.correct,
        dedupe_key="review:" + history.id, created_at=history.created_at,
        detail={"origin_table": "review_history", "origin_id": history.id,
                "answer": body.answer, "question_summary": question.stem,
                "plan_srs_admitted": [obligation for obligation in (plan_snapshot or {}).get("obligations", [])
                                      if obligation.get("kind") == "srs"]},
        **body.model_copy(update={"used_answer": used_answer, "confidence_level": confidence}).model_dump(
            exclude={"answer", "quality", "plan_context", "idempotency_key"}),
    )
    if (grade.correct and confidence in {"guessed", "eliminated"}) or (body.self_note and body.self_note.strip()):
        from ...services.knowledge.memory_bank import record_self_eval_memory
        record_self_eval_memory(
            db, user_id=item.user_id, question=question, correct=grade.correct,
            confidence_level=confidence, self_note=body.self_note,
            source_ref=f"review_history:{history.id}",
        )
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
    return AttemptOut(correct=grade.correct, next_due_at=item.due_at,
                      consecutive_correct=item.consecutive_correct,
                      interval_days=item.interval_days, ease=item.ease, status=item.status,
                      evidence_recorded=evidence_recorded, independent_count=metadata["independent_count"],
                      source_document_id=metadata["source_document_id"], source_locator=metadata["source_locator"],
                      attempt_ref={"kind": "review_history", "id": history.id,
                                   "question_key": question.id})


@router.get("/items/{item_id}/history", response_model=list[ReviewHistoryOut])
def review_history(item_id: str, limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_db)):
    item = owned(db, ReviewItem, item_id)
    return db.scalars(select(ReviewHistory).where(
        ReviewHistory.review_item_id == item.id, ReviewHistory.user_id == item.user_id,
    ).order_by(ReviewHistory.created_at.desc(), ReviewHistory.id).limit(limit)).all()


def subjects_out(db, timestamp):
    subjects = {}
    counts = defaultdict(int)
    for item, question, subject, name in review_rows(db):
        subjects[subject] = name or "未分类"
        counts[subject] += int(is_due(item, timestamp))
    return [ReviewSubject(id=key, name=name, due_today=counts[key]) for key, name in subjects.items()]


@router.get("/subjects", response_model=list[ReviewSubject])
def review_subjects(db: Session = Depends(get_db)):
    return subjects_out(db, now())


@router.get("/stats", response_model=ReviewStats)
def review_stats(db: Session = Depends(get_db)):
    timestamp = now()
    rows = review_rows(db)
    return ReviewStats(
        due_today=len(due_queue(db, timestamp=timestamp)), total=len(rows),
        mastered=sum(item.status == "mastered" for item, *_ in rows),
        by_subject=subjects_out(db, timestamp), reviewed_today=reviewed_today(db, timestamp),
        quota=quota_for(db),
    )


@router.get("/settings", response_model=ReviewSettingsIn)
def review_settings(db: Session = Depends(get_db)):
    return ReviewSettingsIn(review_daily_quota=quota_for(db))


@router.put("/settings", response_model=ReviewSettingsIn)
def save_review_settings(body: ReviewSettingsIn, db: Session = Depends(get_db)):
    values = body.model_dump()
    db.execute(insert(UserSettings).values(user_id=current_user_id(), **values)
               .on_conflict_do_update(index_elements=["user_id"], set_=values))
    db.commit()
    return body


@router.post("/defer", response_model=OK)
def defer_reviews(body: ReviewDeferIn, db: Session = Depends(get_db)):
    timestamp = now()
    for item, *_ in review_rows(db, body.subject_id):
        # Include quota overflow and the ten-minute retry when deferring the rest of today.
        if review_date(item.due_at) <= review_date(timestamp):
            atomic_update(db, item, {"due_at": timestamp + timedelta(days=1)})
    db.commit()
    return OK()


@router.delete("/items/{item_id}", response_model=OK)
def delete_review(item_id: str, db: Session = Depends(get_db)):
    db.delete(owned(db, ReviewItem, item_id))
    db.commit()
    return OK()
