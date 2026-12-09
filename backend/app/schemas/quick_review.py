"""首页复习白名单契约。"""
from pydantic import BaseModel, Field

from .quiz import Option


class QuickReviewItem(BaseModel):
    id: str
    title: str
    reason: str
    available: bool


class QuickReviewStart(BaseModel):
    target_id: str = Field(min_length=1, max_length=100)


class QuickReviewQuestion(BaseModel):
    review_id: str
    stem: str
    options: list[Option]
