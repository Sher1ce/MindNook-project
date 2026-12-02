"""理解检查排期与延迟复测接口。"""
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, Field, StrictInt, StringConstraints
from sqlalchemy.orm import Session

from ...config import get_settings
from ...db import get_db
from ...services.review import retention
from ...services.platform import idempotency
from ...services.platform import entry_compat
from ...services.platform.auth_context import current_user_id
from ...services.teaching.plan_execution import validate_plan_context
from ...schemas.review import AttemptRef, PlanContext

router = APIRouter(prefix="/retention", tags=["理解检查与延迟复测"])


class CheckIn(BaseModel):
    block_id: str = Field(min_length=1)
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
    due_in_days: StrictInt = Field(default=3, ge=0, le=36500)


class AnswerIn(BaseModel):
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16000)]
    plan_context: PlanContext | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)


class AnswerOut(BaseModel):
    correct: bool
    feedback: str
    attempt_ref: AttemptRef | None = None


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


@router.get("/due", deprecated=True, description=entry_compat.DESCRIPTION,
            dependencies=[Depends(entry_compat.compatibility_headers)])
def due(subject_id: str | None = Query(default=None, min_length=1), db: Session = Depends(get_db)):
    if get_settings().r7_compat_projection:
        return entry_compat.retention_due(db, subject_id)
    return retention.due_retention(db, subject_id)


@router.get("/summary", response_model=SummaryOut)
def summary(subject_id: str | None = Query(default=None, min_length=1), db: Session = Depends(get_db)):
    return retention.summary(db, subject_id)


@router.post("/from-wrong", response_model=WrongOut)
def from_wrong(body: WrongIn, db: Session = Depends(get_db)):
    """供提交/判分侧的事件订阅调用：答错时排一条 3 天后的复测，幂等。"""
    return retention.schedule_for_wrong_answer(
        db, user_id=current_user_id(), subject_id=body.subject_id,
        question_id=body.question_id, block_id=body.block_id,
        knowledge_point_id=body.knowledge_point_id, question_text=body.question,
    )


@router.post("/{event_id}/answer", response_model=AnswerOut, response_model_exclude_none=True)
def answer(event_id: str, body: AnswerIn, db: Session = Depends(get_db),
           idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    key = idempotency.request_key(idempotency_key, body.idempotency_key)
    if key is None and body.plan_context is not None:
        key = "plan:" + body.plan_context.task_id

    def guard(lock):
        return validate_plan_context(db, user_id=current_user_id(),
                                     plan_context=body.plan_context, action_kind="retention_check",
                                     ref_id=event_id, lock=lock)

    def action():
        if body.plan_context is None and key is None:
            return retention.submit_retention(db, event_id, body.answer)
        guard(False)
        return retention.submit_retention(db, event_id, body.answer, commit=False,
                                           before_save=lambda: guard(True))

    result = idempotency.execute(db, "retention_answer:" + event_id, key, body.model_dump(), action)
    if body.plan_context is None and not get_settings().r7_plan_enabled:
        result = {name: value for name, value in result.items() if name != "attempt_ref"}
    return result
