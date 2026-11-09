"""理解检查排期与延迟复测接口。"""
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, StrictInt, StringConstraints
from sqlalchemy.orm import Session

from .db import get_db
from .services import retention

router = APIRouter(prefix="/retention", tags=["理解检查与延迟复测"])


class CheckIn(BaseModel):
    block_id: str = Field(min_length=1)
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
    due_in_days: StrictInt = Field(default=3, ge=0, le=36500)


class AnswerIn(BaseModel):
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16000)]


class AnswerOut(BaseModel):
    correct: bool
    feedback: str


@router.post("/check")
def schedule(body: CheckIn, db: Session = Depends(get_db)):
    return retention.schedule_check(db, body.block_id, body.question, body.due_in_days)


@router.get("/due")
def due(subject_id: str | None = Query(default=None, min_length=1), db: Session = Depends(get_db)):
    return retention.due_retention(db, subject_id)


@router.post("/{event_id}/answer", response_model=AnswerOut)
def answer(event_id: str, body: AnswerIn, db: Session = Depends(get_db)):
    return retention.submit_retention(db, event_id, body.answer)
