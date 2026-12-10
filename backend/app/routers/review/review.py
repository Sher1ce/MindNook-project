from collections import defaultdict
from datetime import timedelta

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
from ...services.review.srs import review_date
from ...services.review import review_attempt
from ...services.review.review_queue import due_queue, is_due, quota_for, review_rows, reviewed_today
from ...services.platform.concurrency import atomic_update
from ...services.platform import idempotency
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


@router.post("/items/{item_id}/attempt", response_model=AttemptOut)
def attempt_review(item_id: str, body: AttemptIn, db: Session = Depends(get_db),
                   idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    key = idempotency.request_key(idempotency_key, body.idempotency_key)
    try:
        return review_attempt.submit(db, item_id, body, key)
    except HTTPException as exc:
        if exc.status_code == 409 and isinstance(exc.detail, str) and "不同的请求内容" in exc.detail:
            raise HTTPException(409, detail={"code": "IDEMPOTENCY_CONFLICT", "message": exc.detail}) from exc
        raise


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
