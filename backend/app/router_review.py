from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import Question, ReviewItem, now
from .schemas import AttemptIn, AttemptOut, OK, ReviewOut, ReviewStats
from .services.documents import owned
from .services.quiz import grade_question
from .services.srs import schedule
from .services.chapters import chapter_name
from .services.knowledge import points_for_question, question_refs, touch

router = APIRouter(prefix="/review", tags=["复习"])


@router.get("/items", response_model=list[ReviewOut])
def list_review(due: bool = False, limit: int = Query(50, ge=1, le=500), item_id: str | None = None,
                db: Session = Depends(get_db)):
    query = select(ReviewItem, Question).join(Question).where(
        ReviewItem.user_id == get_settings().default_user_id,
        Question.user_id == get_settings().default_user_id,
    )
    if item_id is not None:
        query = query.where(ReviewItem.id == item_id)
    if due:
        query = query.where(ReviewItem.due_at <= now())
    rows = db.execute(query.order_by(ReviewItem.due_at).limit(limit))
    return [ReviewOut(
        id=item.id, question_id=item.question_id, document_id=item.document_id,
        stem=question.stem, type=question.type, options=question.options,
        chapter_id=question.chapter_id, chapter_name=chapter_name(db, question),
        correct_answer=question.answer, explanation=question.explanation,
        kp_analysis=question.kp_analysis, knowledge_points=question_refs(db, question),
        wrong_count=item.wrong_count, interval_days=item.interval_days, ease=item.ease,
        due_at=item.due_at, status=item.status,
    ) for item, question in rows]


@router.post("/items/{item_id}/attempt", response_model=AttemptOut)
def attempt_review(item_id: str, body: AttemptIn, db: Session = Depends(get_db)):
    item = owned(db, ReviewItem, item_id)
    question = owned(db, Question, item.question_id)
    db.commit()
    grade = grade_question(question, body.answer)
    schedule(item, grade.correct, body.quality)
    for kp in points_for_question(db, question):
        touch(kp, correct=grade.correct if body.quality is None else body.quality >= 3)
    db.commit()
    return AttemptOut(correct=grade.correct, next_due_at=item.due_at,
                      interval_days=item.interval_days, ease=item.ease, status=item.status)


@router.get("/stats", response_model=ReviewStats)
def review_stats(db: Session = Depends(get_db)):
    query = select(func.count()).select_from(ReviewItem).where(
        ReviewItem.user_id == get_settings().default_user_id
    )
    return ReviewStats(
        due_today=db.scalar(query.where(ReviewItem.due_at <= now())), total=db.scalar(query),
        mastered=db.scalar(query.where(ReviewItem.status == "mastered")),
    )


@router.delete("/items/{item_id}", response_model=OK)
def delete_review(item_id: str, db: Session = Depends(get_db)):
    db.delete(owned(db, ReviewItem, item_id))
    db.commit()
    return OK()
