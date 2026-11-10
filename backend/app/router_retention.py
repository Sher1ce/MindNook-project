"""理解检查排期与延迟复测接口。"""
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, StrictInt, StringConstraints
from sqlalchemy.orm import Session

from .config import get_settings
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


class WrongIn(BaseModel):
    """错题自动排复测的入参；question 缺省时按块内题目自动取题干。"""

    block_id: str | None = Field(default=None, min_length=1, max_length=36)
    question_id: str | None = Field(default=None, min_length=1, max_length=36)
    knowledge_point_id: str | None = Field(default=None, min_length=1, max_length=36)
    subject_id: str | None = Field(default=None, min_length=1, max_length=36)
    question: Annotated[str, StringConstraints(strip_whitespace=True, max_length=8000)] | None = None


class WrongOut(BaseModel):
    scheduled: bool
    reason: str | None = None
    event_id: str | None = None
    due_at: str | None = None


class FailedRecentOut(BaseModel):
    event_id: str
    question: str
    due_at: str | None = None


class SummaryOut(BaseModel):
    due_today: int
    scheduled_total: int
    passed_rate_7d: float | None
    failed_recent: list[FailedRecentOut]


@router.post("/check")
def schedule(body: CheckIn, db: Session = Depends(get_db)):
    return retention.schedule_check(db, body.block_id, body.question, body.due_in_days)


@router.get("/due")
def due(subject_id: str | None = Query(default=None, min_length=1), db: Session = Depends(get_db)):
    return retention.due_retention(db, subject_id)


@router.get("/summary", response_model=SummaryOut)
def summary(subject_id: str | None = Query(default=None, min_length=1), db: Session = Depends(get_db)):
    return retention.summary(db, subject_id)


@router.post("/from-wrong", response_model=WrongOut)
def from_wrong(body: WrongIn, db: Session = Depends(get_db)):
    """供提交/判分侧的事件订阅调用：答错时排一条 3 天后的复测，幂等。"""
    return retention.schedule_for_wrong_answer(
        db, user_id=get_settings().default_user_id, subject_id=body.subject_id,
        question_id=body.question_id, block_id=body.block_id,
        knowledge_point_id=body.knowledge_point_id, question_text=body.question,
    )


@router.post("/{event_id}/answer", response_model=AnswerOut)
def answer(event_id: str, body: AnswerIn, db: Session = Depends(get_db)):
    return retention.submit_retention(db, event_id, body.answer)
