"""Authenticated study check-in and poster endpoints."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...db import get_db
from ...services.review.study_checkin import get_checkin_poster, get_checkin_summary

router = APIRouter(prefix="/api/checkin", tags=["checkin"])


class CheckinDay(BaseModel):
    date: date
    checked_in: bool
    activity_count: int


class CheckinSubject(BaseModel):
    subject_id: str
    name: str
    activity_count: int
    active_days: int


class CheckinSummary(BaseModel):
    since: date
    until: date
    today_checked_in: bool
    current_streak: int = Field(description="全历史连续打卡天数，今天结束前可延续昨天的连续记录。")
    longest_streak: int = Field(description="全历史最长连续打卡天数。")
    total_active_days: int = Field(description="本次日期范围内打卡的天数。")
    calendar: list[CheckinDay]
    subject_breakdown: list[CheckinSubject]


class CheckinPoster(CheckinSummary):
    question_count: int
    graded_count: int
    correct_count: int
    accuracy_rate: float | None = Field(description="已判分作答的正确率，范围 0–100。无已判分作答时为 null。")
    new_independent_points: int
    new_proficient_points: int
    highlight_quote: str


@router.get("/summary", response_model=CheckinSummary)
def summary(db: Annotated[Session, Depends(get_db)], days: Annotated[int, Query(ge=1, le=365)] = 30):
    return get_checkin_summary(db, days=days)


@router.get("/poster", response_model=CheckinPoster)
def poster(db: Annotated[Session, Depends(get_db)], days: Annotated[int, Query(ge=1, le=90)] = 7):
    return get_checkin_poster(db, days=days)
