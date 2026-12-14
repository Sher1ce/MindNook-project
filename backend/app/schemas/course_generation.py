"""HTTP projections for the v4 opt-in and lightweight generation polling."""

from typing import Literal

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from .course_planning import ChapterTitle
from .course_spec import CourseSpec, CourseSpecInput
from .teaching import CourseDetail, CourseGenerateIn, CourseLessonOut, CourseOut

GenerationStatus = Literal["pending", "researching", "generating", "ready", "failed"]
ACTIVE_GENERATION = ("pending", "researching", "generating")
LectureBlockKind = Literal["concept_explain", "worked_example", "pitfall_warning", "micro_check"]
_chapter_title = TypeAdapter(ChapterTitle)


def lesson_plan_chapter(plan: object) -> str | None:
    """Expose the single public chapter field from a persisted v4 plan."""
    value = plan.get("chapter") if isinstance(plan, dict) else None
    if not isinstance(value, str):
        return None
    try:
        return _chapter_title.validate_python(value)
    except ValidationError:
        return None


class CourseGenerateRequest(CourseGenerateIn):
    title: str | None = Field(default=None, max_length=200)
    allow_reading_draft: bool = False
    engine_version: Literal[3, 4] = 3
    course_spec: CourseSpecInput | None = None


class GenerationError(BaseModel):
    code: str
    message: str
    retryable: bool


class LessonGeneration(BaseModel):
    lesson_id: str
    order_index: int
    status: GenerationStatus
    attempt: int
    error: GenerationError | None = None
    notice: str | None = None
    retryable: bool


class GenerationCounts(BaseModel):
    pending: int = 0
    researching: int = 0
    generating: int = 0
    ready: int = 0
    failed: int = 0


class CourseGenerationOut(BaseModel):
    course_id: str
    engine_version: Literal[3, 4]
    generation_version: int
    counts: GenerationCounts
    has_active: bool
    lessons: list[LessonGeneration]


class CourseGenerationRetryIn(BaseModel):
    expected_attempt: int = Field(ge=0, strict=True)


class CourseGenerationRetryOut(BaseModel):
    generation_version: int
    lesson: LessonGeneration


class CourseV4Out(CourseOut):
    engine_version: Literal[4]
    course_spec: CourseSpec
    generation_version: int


class CourseLectureBlockOut(BaseModel):
    id: str
    block_kind: LectureBlockKind
    title: str
    order_index: int
    version: int
    content_md: str


class CourseLessonGenerationOut(CourseLessonOut):
    generation: LessonGeneration
    chapter: ChapterTitle | None = None
    lecture_blocks: list[CourseLectureBlockOut] | None = None


class CourseV4Detail(CourseV4Out, CourseDetail):
    lessons: list[CourseLessonGenerationOut]
