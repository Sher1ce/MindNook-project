"""Validated model output for the shared course outline stage."""

from pydantic import BaseModel, Field

from .common import Nonempty


class CourseOutlineLesson(BaseModel):
    title: Nonempty = Field(max_length=200)
    objectives: list[Nonempty] = Field(min_length=1, max_length=4)
    assessment_focus: Nonempty = Field(max_length=40)
    topic_id: int | None = Field(default=None, ge=1)
    evidence: list[dict] = Field(default_factory=list, max_length=3)


class CourseOutline(BaseModel):
    title: Nonempty
    description: str = ""
    lessons: list[CourseOutlineLesson] = Field(min_length=1, max_length=8)
    coverage_gaps: list[Nonempty] = Field(default_factory=list, max_length=8)
