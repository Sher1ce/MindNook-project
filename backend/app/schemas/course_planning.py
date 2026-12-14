"""Validated model output for the shared course outline stage."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from .common import Nonempty
from .course_spec import MAX_COURSE_LESSONS

ChapterTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160,
                                                pattern=r"^[^\x00-\x1f\x7f\u2028\u2029]+$")]
Objective = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Focus = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)]
KnowledgePoint = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
CoverageGap = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
PlanId = Annotated[int, Field(strict=True, ge=1, le=MAX_COURSE_LESSONS)]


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


class CourseV4OutlineLesson(CourseOutlineLesson):
    objectives: list[Objective] = Field(min_length=1, max_length=4)
    topic_id: int | None = Field(default=None, ge=1, strict=True)
    chapter: ChapterTitle | None = None
    knowledge_points: list[KnowledgePoint] = Field(default_factory=list, max_length=8)
    source_ids: list[int] = Field(default_factory=list, max_length=3)

    @field_validator("chapter", mode="before")
    @classmethod
    def empty_chapter_is_absent(cls, value):
        return None if isinstance(value, str) and not value.strip() else value


class CourseV4Outline(CourseOutline):
    title: Nonempty = Field(max_length=200)
    description: str = Field(default="", max_length=1000)
    lessons: list[CourseV4OutlineLesson] = Field(min_length=1, max_length=MAX_COURSE_LESSONS)
    coverage_gaps: list[CoverageGap] = Field(default_factory=list, max_length=8)


class CourseUnitLesson(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: PlanId
    title: ChapterTitle
    objective: Objective
    focus: Focus
    topic_id: Annotated[int, Field(strict=True, ge=1)] | None = None
    after: list[PlanId] = Field(default_factory=list, max_length=MAX_COURSE_LESSONS - 1)


class CourseUnit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: PlanId
    title: ChapterTitle
    after: list[PlanId] = Field(default_factory=list, max_length=MAX_COURSE_LESSONS - 1)
    lessons: list[CourseUnitLesson] = Field(min_length=1, max_length=8)


class CourseUnitOutline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Nonempty = Field(max_length=200)
    description: str = Field(default="", max_length=300)
    units: list[CourseUnit] = Field(min_length=1, max_length=8)
    coverage_gaps: list[CoverageGap] = Field(default_factory=list, max_length=8)
