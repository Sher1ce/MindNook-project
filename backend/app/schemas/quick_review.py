"""首页复习白名单契约。"""
from pydantic import BaseModel, Field

from .quiz import Option


class QuickReviewMetadata(BaseModel):
    knowledge_point_id: str | None = None
    knowledge_point_name: str | None = None
    source_document_id: str | None = None
    source_locator: str | None = None
    independent_count: int = Field(default=0, description="本题已记录的独立正确复习次数")


class QuickReviewItem(QuickReviewMetadata):
    id: str
    title: str
    reason: str
    available: bool


class QuickReviewStart(BaseModel):
    target_id: str = Field(min_length=1, max_length=100)


class QuickReviewQuestion(QuickReviewMetadata):
    review_id: str
    stem: str
    options: list[Option]
    review_token: str
