from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import GoodQuestion, Question, Quiz
from ...services.platform.auth_context import current_user_id
from ...services.materials.documents import owned
from ...services.teaching.good_questions import question_out, scan_questions

router = APIRouter(prefix="/good-questions", tags=["好题库"])


@router.get("")
def list_good_questions(category: Literal["classic", "comprehensive", "trap"] | None = None,
                        subject_id: str | None = None, db: Session = Depends(get_db)):
    user_id = current_user_id()
    query = select(GoodQuestion).join(Question).join(Quiz).where(
        GoodQuestion.user_id == user_id, Question.user_id == user_id, Quiz.user_id == user_id,
        GoodQuestion.status != "rejected")
    if category:
        query = query.where(GoodQuestion.category == category)
    if subject_id:
        query = query.where(GoodQuestion.subject_id == subject_id)
    return [question_out(db, entry) for entry in db.scalars(query.order_by(
        GoodQuestion.created_at.desc(), GoodQuestion.id.desc()))]


@router.post("/scan")
def scan(db: Session = Depends(get_db)):
    return scan_questions(db)


@router.post("/{identifier}/reject")
def reject(identifier: str, db: Session = Depends(get_db)):
    entry = owned(db, GoodQuestion, identifier)
    db.execute(update(GoodQuestion).where(GoodQuestion.id == entry.id).values(status="rejected"))
    db.commit()
    db.refresh(entry)
    return question_out(db, entry)


@router.post("/{identifier}/accept")
def accept(identifier: str, db: Session = Depends(get_db)):
    entry = owned(db, GoodQuestion, identifier)
    # A concurrent veto always wins. A stale accept cannot revive a rejection.
    db.execute(update(GoodQuestion).where(
        GoodQuestion.id == entry.id, GoodQuestion.status == "suggested").values(status="accepted"))
    db.commit()
    db.refresh(entry)
    return question_out(db, entry)
