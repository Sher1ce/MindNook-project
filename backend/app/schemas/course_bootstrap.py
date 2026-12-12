"""Request and response contracts for course bootstrap and material attachment."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .common import Output
from .teaching import CourseDetail, CourseLessonOut
from .teaching import CourseProgress  # noqa: F401 — CourseDetail forward reference


class CourseBootstrapIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: str | None = Field(default=None, min_length=1, max_length=200)
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    mode: Literal["outline_only", "exam_reverse", "hybrid"] = "outline_only"
    title: str | None = Field(default=None, max_length=200)
    textbook_title: str | None = Field(default=None, max_length=200)
    isbn: str | None = Field(default=None, max_length=40)
    toc_text: str | None = Field(default=None, max_length=12000)
    exam_text: str | None = Field(default=None, max_length=20000)
    document_ids: list[str] = Field(default_factory=list, max_length=20)
    goal: str | None = Field(default=None, max_length=500)
    learner_level: str | None = Field(default=None, max_length=300)
    duration_hours: int = Field(default=8, ge=1, le=40)


class AttachMaterialIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    document_id: str | None = Field(default=None, min_length=1, max_length=64)
    document_ids: list[str] = Field(default_factory=list, max_length=10)
    append_content: bool = True


class BootstrapPointOut(Output):
    id: str
    name: str
    lesson_id: str
    importance: int


class CourseBootstrapOut(CourseDetail):
    mode: str
    scope_boundary: str = ""
    coverage_gaps: list[str] = Field(default_factory=list)
    created_knowledge_points: list[BootstrapPointOut] = Field(default_factory=list)


class AttachMaterialOut(Output):
    course_id: str
    lesson: CourseLessonOut
    course_grounding_mode: str
    attached_document_ids: list[str] = Field(default_factory=list)
    upgraded_blocks: int = 0


CourseBootstrapOut.model_rebuild()
AttachMaterialOut.model_rebuild()
