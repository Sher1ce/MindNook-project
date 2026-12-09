"""Request and response contracts for in-app feedback."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .common import Timestamp

FeedbackStatus = Literal["open", "resolved"]
MAX_FEEDBACK_IMAGE_BYTES = 8 * 1024 * 1024
_ImageInput = Annotated[str, Field(max_length=4 * ((MAX_FEEDBACK_IMAGE_BYTES + 2) // 3) + 64)]


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)]
    page_path: Annotated[str, Field(max_length=2048)] = ""
    images: list[_ImageInput] = Field(default_factory=list, max_length=5)


class FeedbackPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: FeedbackStatus


class FeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    user_id: str
    username: str
    category: str
    content: str
    page_path: str
    images: list[str] = Field(validation_alias="images_json")
    status: FeedbackStatus
    created_at: Timestamp
