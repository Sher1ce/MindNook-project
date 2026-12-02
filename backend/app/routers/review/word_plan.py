"""复域 Q1 HTTP 契约；main 注册顺序先于 /words/{word}。"""
from datetime import date as Date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import WordLearningSession, WordStageQuiz
from ...services.review import word_plan as plans, word_sessions as sessions
from ...services.platform.auth_context import current_user_id

router = APIRouter(tags=["单词计划"])


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GoalIn(StrictBody):
    book: Literal["CET4", "CET6"] = "CET4"
    target_per_week: int = Field(100, ge=1, le=5000, strict=True)
    start_date: Date = Field(default_factory=plans.today)
    deadline: Date | None = None

    @field_validator("book", mode="before")
    @classmethod
    def book_alias(cls, value):
        return value.upper().replace("-", "") if isinstance(value, str) else value

    @model_validator(mode="after")
    def dates(self):
        if self.deadline and self.deadline < self.start_date:
            raise ValueError("截止日不能早于起始日")
        return self


class SessionIn(StrictBody):
    goal_id: str = Field(min_length=1, max_length=36)
    group_index: int = Field(ge=0, le=999, strict=True)


class SelfCheckIn(StrictBody):
    ratings: dict[str, Literal["known", "fuzzy", "forgot", "认识", "模糊", "不认识"]] = Field(min_length=1, max_length=10)


class AnswerIn(StrictBody):
    word_id: str = Field(min_length=1, max_length=100)
    option: Literal["A", "B", "C", "D"]


def call(db, action):
    user_id = current_user_id()
    with plans.transaction(db):
        plans.lock_user(db, user_id)
        return action(user_id)


@router.post("/words/goals")
def create_goal(body: GoalIn, db: Session = Depends(get_db)):
    return call(db, lambda uid: plans.create_goal(db, uid, body))


@router.get("/words/plan")
def plan(date: Date | None = Query(None), db: Session = Depends(get_db)):
    return call(db, lambda uid: plans.plan(db, uid, date or plans.today()))


@router.post("/words/sessions")
def start(body: SessionIn, db: Session = Depends(get_db)):
    return call(db, lambda uid: sessions.start(db, uid, body.goal_id, body.group_index))


@router.get("/words/sessions/{identity}")
def get_session(identity: str, db: Session = Depends(get_db)):
    return call(db, lambda uid: sessions.session_out(db, plans.owned(db, WordLearningSession, identity, uid)))


@router.post("/words/sessions/{identity}/self-check")
def self_check(identity: str, body: SelfCheckIn, db: Session = Depends(get_db)):
    aliases = {"认识": "known", "模糊": "fuzzy", "不认识": "forgot"}
    ratings = {w: aliases.get(r, r) for w, r in body.ratings.items()}
    return call(db, lambda uid: sessions.self_check(db, uid, identity, ratings))


@router.post("/words/sessions/{identity}/answer")
def answer(identity: str, body: AnswerIn, db: Session = Depends(get_db)):
    return call(db, lambda uid: sessions.answer(db, uid, identity, body.word_id, body.option))


@router.post("/words/sessions/{identity}/finish")
def finish(identity: str, db: Session = Depends(get_db)):
    return call(db, lambda uid: sessions.finish(db, uid, identity))


@router.post("/words/stages/{identity}/quiz")
def stage_quiz(identity: str, db: Session = Depends(get_db)):
    def action(uid):
        stage = plans.owned(db, WordStageQuiz, identity, uid)
        row = plans.owned(db, WordLearningSession, stage.quiz_id, uid)
        return sessions.session_out(db, row)
    return call(db, action)
