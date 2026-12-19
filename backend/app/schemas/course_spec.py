"""Canonical, persisted preferences for the v4 course engine."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_serializer, model_validator

Preference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Pace = Literal["quick", "standard", "deep", "custom", "adaptive"]
PACE_LESSONS: dict[str, int] = {"quick": 4, "standard": 6, "deep": 8}
MIN_COURSE_LESSONS = 3
MAX_COURSE_LESSONS = 24


class CourseFocus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tags: list[Preference] = Field(default_factory=list, max_length=12)
    notes: str = Field(default="", max_length=500)
    chapter_ids: list[Identifier] = Field(default_factory=list, max_length=24)

    @model_validator(mode="after")
    def normalize(self):
        self.tags = list(dict.fromkeys(self.tags))
        self.notes = self.notes.strip()
        self.chapter_ids = list(dict.fromkeys(self.chapter_ids))
        return self


class CourseSpecInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    learner_level: Preference | None = None
    goal_type: Preference | None = None
    teaching_style: Preference | None = None
    pace: Pace | None = None
    target_lessons: int | None = Field(default=None, ge=1, le=MAX_COURSE_LESSONS, strict=True)
    duration_minutes: Literal[15] | None = None
    duration_hours: int | None = Field(default=None, ge=1, le=40, strict=True)
    focus_constraints: CourseFocus = Field(default_factory=CourseFocus)

    @model_validator(mode="after")
    def validate_pace(self):
        if self.target_lessons == 2 or (self.target_lessons == 1) != (self.duration_minutes == 15) or (self.duration_minutes and self.pace == "adaptive"):
            raise ValueError("单课仅限15分钟微课")
        if self.pace in PACE_LESSONS and self.target_lessons not in (None, PACE_LESSONS[self.pace]):
            raise ValueError("target_lessons 与所选进度预设不一致")
        if self.pace == "custom" and self.target_lessons is None:
            raise ValueError("自定义进度需要 target_lessons")
        return self


class CourseSpec(BaseModel):
    learner_level: Preference
    goal_type: Preference
    teaching_style: Preference
    pace: Pace
    target_lessons: int = Field(ge=1, le=MAX_COURSE_LESSONS)
    duration_minutes: Literal[15] | None = None
    duration_hours: int = Field(ge=1, le=40)
    focus_constraints: CourseFocus

    @model_serializer(mode="wrap")
    def legacy_shape(self, handler):
        result = handler(self)
        if self.duration_minutes is None:
            result.pop("duration_minutes", None)
        return result


class CourseSpecDraftOut(BaseModel):
    id: str
    version: int
    status: Literal["pending", "creating", "created", "expired"]
    title: str
    goal: str
    subject_id: str | None
    document_ids: list[str]
    course_spec: CourseSpec
    course_id: str | None


class CourseSpecConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1, strict=True)
    mode: Literal["custom", "defaults"]
    course_spec: CourseSpecInput | None = None


def normalize_spec(value: CourseSpecInput | None, *, learner_level: str | None, duration_hours: int) -> CourseSpec:
    value = value or CourseSpecInput()
    # Adaptive drafts show the no-material default until creation knows the authorized scope.
    target = PACE_LESSONS["standard"] if value.pace == "adaptive" else (
        value.target_lessons or PACE_LESSONS.get(value.pace or "standard", PACE_LESSONS["standard"])
    )
    pace = value.pace or next((name for name, count in PACE_LESSONS.items() if count == target), "custom")
    return CourseSpec(
        learner_level=value.learner_level or (learner_level or "").strip() or "零基础",
        goal_type=value.goal_type or "快速上手实操",
        teaching_style=value.teaching_style or "实战带练",
        pace=pace, duration_minutes=value.duration_minutes, target_lessons=target, duration_hours=value.duration_hours or duration_hours,
        focus_constraints=value.focus_constraints,
    )
