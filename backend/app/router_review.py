from collections import defaultdict
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import Question, ReviewHistory, ReviewItem, UserSettings, now
from .schemas import (AttemptIn, AttemptOut, OK, ReviewDeferIn, ReviewHistoryOut, ReviewOut,
                      ReviewSettingsIn, ReviewStats, ReviewSubject)
from .services.documents import owned
from .services.quiz import grade_question
from .services.srs import review_date, schedule
from .services.review_queue import due_queue, is_due, quota_for, review_rows, reviewed_today
from .services.chapters import chapter_name
from .services.knowledge import points_for_question, question_refs, touch
from .services.concurrency import atomic_update
from .services.knowledge_evidence import record_question_evidence

router = APIRouter(prefix="/review", tags=["复习"])


@router.get("/items", response_model=list[ReviewOut])
def list_review(due: bool = True, limit: int = Query(50, ge=1, le=500), item_id: str | None = None,
                subject_id: str | None = None, quota: int | None = Query(None, ge=1, le=500),
                ignore_quota: bool = False, db: Session = Depends(get_db)):
    timestamp = now()
    rows = due_queue(db, subject_id, quota, ignore_quota, timestamp) if due else review_rows(db, subject_id)
    if not due and not ignore_quota:
        rows = rows[:quota if quota is not None else quota_for(db)]
    if item_id is not None:
        rows = [row for row in rows if row[0].id == item_id]
    return [ReviewOut(
        id=item.id, question_id=item.question_id, document_id=item.document_id,
        difficulty=question.difficulty,
        stem=question.stem, type=question.type, options=question.options,
        chapter_id=question.chapter_id, chapter_name=chapter_name(db, question),
        subject_id=subject, subject_name=name, consecutive_correct=item.consecutive_correct,
        reviews_today=item.reviews_today if item.last_review_date == review_date(timestamp) else 0,
        correct_answer=question.answer, explanation=question.explanation,
        kp_analysis=question.kp_analysis, knowledge_points=question_refs(db, question),
        wrong_count=item.wrong_count, interval_days=item.interval_days, ease=item.ease,
        due_at=item.due_at, status=item.status,
    ) for item, question, subject, name in rows[:limit]]


@router.post("/items/{item_id}/check")
def check_review(item_id: str, body: AttemptIn, db: Session = Depends(get_db)):
    item = owned(db, ReviewItem, item_id)
    question = owned(db, Question, item.question_id)
    grade = grade_question(question, body.answer)
    return {"correct": grade.correct, "correct_answer": question.answer,
            "explanation": question.explanation, "kp_analysis": question.kp_analysis}


@router.post("/items/{item_id}/attempt", response_model=AttemptOut)
def attempt_review(item_id: str, body: AttemptIn, db: Session = Depends(get_db)):
    item = owned(db, ReviewItem, item_id)
    question = owned(db, Question, item.question_id)
    if item.last_review_date == review_date(now()) and item.reviews_today >= 2:
        raise HTTPException(409, "这道题今天已复习两次，请明天继续")
    # Release the read transaction while grading. The version check protects the subsequent write.
    db.commit()
    grade = grade_question(question, body.answer)
    schedule(item, grade.correct, body.quality)
    for kp in points_for_question(db, question):
        touch(kp, correct=grade.correct if body.quality is None else body.quality >= 3)
    history = ReviewHistory(
        user_id=item.user_id, review_item_id=item.id, answer=body.answer, correct=grade.correct,
        quality=body.quality, interval_days=item.interval_days, due_at=item.due_at, status=item.status,
        created_at=item.last_reviewed_at,
    )
    db.add(history)
    db.flush()
    record_question_evidence(
        db, question, source="review", correct=grade.correct,
        dedupe_key="review:" + history.id, created_at=history.created_at,
        detail={"origin_table": "review_history", "origin_id": history.id,
                "answer": body.answer, "question_summary": question.stem},
        **body.model_dump(exclude={"answer", "quality"}),
    )
    db.commit()
    return AttemptOut(correct=grade.correct, next_due_at=item.due_at,
                      consecutive_correct=item.consecutive_correct,
                      interval_days=item.interval_days, ease=item.ease, status=item.status)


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
    db.execute(insert(UserSettings).values(user_id=get_settings().default_user_id, **values)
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
