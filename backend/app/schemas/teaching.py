"""教学域 schema：课程、写作、讲解块、学习事件与学情报告。"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .common import Nonempty, Output, Timestamp
from .content import Citation, SubjectOut, WebCitation
from .quiz import QuizOut
from .visualization import VizTeachExtensionV1

__all__ = [
    "CourseStatus",
    "LessonStatus",
    "CourseGenerateIn",
    "CoursePatch",
    "CourseLessonPatch",
    "CourseStateIn",
    "CourseCompleteIn",
    "CourseExerciseIn",
    "CourseTutorIn",
    "CourseOutlineLesson",
    "CourseOutline",
    "GeneratedCourseLesson",
    "GeneratedCourseLessons",
    "CourseLessonOut",
    "CourseOut",
    "CourseDetail",
    "NextLesson",
    "CourseProgress",
    "CourseExerciseOut",
    "CourseLessonState",
    "CourseTutorOut",
    "WritingType",
    "WritingLevel",
    "WritingDirection",
    "WritingGenerateIn",
    "WritingTaskIn",
    "WritingTaskOut",
    "WritingSubmissionIn",
    "WritingDimension",
    "WritingSentenceFix",
    "WritingUpgrade",
    "WritingSubmissionSummary",
    "WritingSubmissionOut",
    "WritingTrend",
    "WritingStats",
    "AssistantIn",
    "AssistantOut",
    "LectureBlockOut",
    "BlockSubmitIn",
    "RemedyOut",
    "BlockSubmitOut",
    "TeachingQuestionOut",
    "TeachingDepth",
    "TeachingStyle",
    "BlockTeachIn",
    "CheckpointOut",
    "CheckpointAnswerIn",
    "CheckpointAnswerOut",
    "UsedAnalogyOut",
    "BlockTeachOut",
    "LearningBlockSummary",
    "LearningProgress",
    "LearningStartOut",
    "LearningEventIn",
    "LearningEventOut",
    "LearningEventsOut",
    "LearningSummarizeIn",
    "LearningDraftOut",
    "LearningDraftDetail",
    "LearningSummarizeOut",
    "LearningDraftDecisionOut",
    "LearningWeakPointOut",
    "DailyInsightOut",
    "WeeklyInsightOut",
]

CourseStatus = Literal["draft", "active", "completed"]


LessonStatus = Literal["not_started", "in_progress", "completed", "needs_review"]


class CourseGenerateIn(BaseModel):
    request_id: Nonempty | None = Field(default=None, max_length=200)
    document_ids: list[str] = Field(default_factory=list)
    subject_id: str | None = None
    goal: str | None = Field(default=None, max_length=500)
    duration_hours: int = Field(default=8, ge=1, le=40)


class CoursePatch(BaseModel):
    title: Nonempty | None = None
    description: str | None = None
    goal: str | None = None


class CourseLessonPatch(BaseModel):
    title: Nonempty | None = None
    objectives: list[Nonempty] | None = None
    content_md: str | None = None


class CourseStateIn(BaseModel):
    expected_version: int | None = Field(default=None, ge=1)


class CourseCompleteIn(CourseStateIn):
    score: float | None = Field(default=None, ge=0, le=100)
    self_completed: bool = False


class CourseExerciseIn(BaseModel):
    regenerate: bool = False
    expected_quiz_id: Nonempty | None = None

    @model_validator(mode="after")
    def require_original_quiz(self):
        if self.regenerate and self.expected_quiz_id is None:
            raise ValueError("重新生成练习需要 expected_quiz_id")
        return self


class CourseTutorIn(BaseModel):
    lesson_id: str
    question: Nonempty
    # 兼容不支持 ReadableStream 的客户端：显式 stream=false 时一次性返回完整回答。
    stream: bool = True


class CourseOutlineLesson(BaseModel):
    title: Nonempty
    evidence: list[dict] = Field(min_length=1, max_length=3)


class CourseOutline(BaseModel):
    title: Nonempty
    description: str = ""
    lessons: list[CourseOutlineLesson] = Field(min_length=4, max_length=8)


class GeneratedCourseLesson(BaseModel):
    order_index: int = Field(ge=1)
    title: Nonempty
    objectives: list[Nonempty] = Field(default_factory=list, min_length=1)
    content_md: Nonempty
    evidence: list[dict] = Field(min_length=1, max_length=3)


class GeneratedCourseLessons(BaseModel):
    lessons: list[GeneratedCourseLesson] = Field(min_length=1)


class CourseLessonOut(Output):
    stable_version: int = 1
    progress: "CourseProgress | None" = None
    id: str
    course_id: str
    order_index: int
    title: str
    objectives: list[str]
    content_md: str
    status: LessonStatus
    quiz_id: str | None
    estimated_minutes: int
    grounding_mode: str = "grounded"
    exam_weight: str | None = None
    question_types: list[str] = Field(default_factory=list)
    attached_document_ids: list[str] = Field(default_factory=list)
    grounding_notice: str | None = None
    created_at: Timestamp


class CourseOut(Output):
    stable_version: int
    progress: "CourseProgress"
    id: str
    title: str
    description: str
    subject_id: str | None
    subject_name: str | None = None
    source_document_ids: list[str]
    goal: str | None
    total_lessons: int
    completed_lessons: int = 0
    percent: float = 0.0
    status: CourseStatus
    grounding_mode: str = "grounded"
    grounding_notice: str | None = None
    bootstrap_meta: dict = Field(default_factory=dict)
    created_at: Timestamp
    updated_at: Timestamp


class CourseDetail(CourseOut):
    lessons: list[CourseLessonOut]


class NextLesson(Output):
    id: str
    order_index: int
    title: str
    status: LessonStatus


class CourseProgress(Output):
    stable_version: int
    course_id: str
    total: int
    completed: int
    in_progress: int
    not_started: int
    needs_review: int
    percent: float
    next_lesson: NextLesson | None
    status: CourseStatus


class CourseExerciseOut(Output):
    stable_version: int
    progress: CourseProgress
    lesson_id: str
    quiz_id: str
    quiz: QuizOut


class CourseLessonState(Output):
    stable_version: int
    lesson: CourseLessonOut
    progress: CourseProgress


class CourseTutorOut(Output):
    stable_version: int
    progress: CourseProgress
    lesson_id: str
    answer: str
    citations: list[Citation]
    web_citations: list[WebCitation] = Field(default_factory=list)
    mode_used: Literal["tutor"] = "tutor"


WritingType = Literal["essay", "translation", "sentence"]


WritingLevel = Literal["cet4", "cet6"]


WritingDirection = Literal["zh2en", "en2zh"]


class WritingGenerateIn(BaseModel):
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)
    type: WritingType
    level: WritingLevel
    topic: str | None = None


class WritingTaskIn(BaseModel):
    type: WritingType
    level: WritingLevel
    prompt: Nonempty
    direction: WritingDirection = "zh2en"


class WritingTaskOut(Output):
    id: str
    type: WritingType
    level: WritingLevel
    prompt: str
    direction: WritingDirection
    tips: str
    reference: str | None
    source: Literal["ai", "user"]
    created_at: Timestamp


class WritingSubmissionIn(BaseModel):
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)
    task_id: str | None = None
    type: WritingType | None = None
    level: WritingLevel | None = None
    prompt: str | None = None
    direction: WritingDirection = "zh2en"
    content: str = ""
    image_document_id: str | None = None

    @model_validator(mode="after")
    def inline_task(self):
        if not self.task_id and (
            self.type is None or self.level is None or not (self.prompt or "").strip()
        ):
            raise ValueError("未指定 task_id 时必须提供 type、level 和 prompt")
        return self


class WritingDimension(Output):
    name: str
    score: float = Field(ge=0, le=15)
    max: float = Field(gt=0, le=15)
    comment: str


class WritingSentenceFix(Output):
    original: str
    issue: str
    suggestion: str


class WritingUpgrade(Output):
    original: str
    better: str
    note: str


class WritingSubmissionSummary(Output):
    id: str
    task_id: str | None = None
    task_prompt: str | None = None
    task_type: WritingType
    level: WritingLevel
    score: float = Field(ge=0, le=15)
    band: str
    word_count: int
    created_at: Timestamp


class WritingSubmissionOut(WritingSubmissionSummary):
    task: WritingTaskOut | None
    content: str
    max_score: int = 15
    band_desc: str
    dimensions: list[WritingDimension]
    overall: str
    sentence_fixes: list[WritingSentenceFix] = Field(max_length=8)
    upgrades: list[WritingUpgrade]
    reference: str


class WritingTrend(Output):
    date: str
    score: float


class WritingStats(Output):
    total: int
    avg_score: float
    by_type: dict[WritingType, int]
    trend: list[WritingTrend]


class AssistantIn(BaseModel):
    """PUT 采用部分更新：只更新显式传入的字段，未传字段保留原值。"""

    persona: str | None = None
    style: dict | None = None
    contract: str | None = None


class AssistantOut(Output):
    subject_id: str
    persona: str
    style: dict
    contract: str
    version: int
    updated_at: Timestamp | None = None


class LectureBlockOut(Output):
    id: str
    course_id: str
    lesson_id: str
    order_index: int
    title: str
    content_md: str
    questions: list
    source_doc_ids: list
    version: int
    status: str
    created_at: Timestamp

    @field_validator("questions")
    @classmethod
    def hide_teaching_answers(cls, questions):
        from ..services.teaching.teaching import is_teaching_question, question_out

        return [question_out(item) if isinstance(item, dict) and (
            "_teaching" in item or is_teaching_question(item)
        ) else item for item in questions]


class BlockSubmitIn(BaseModel):
    plan_context: dict | None = None
    answer: str
    question_id: str | None = Field(default=None, max_length=36)
    used_hint: bool = False
    # T41：独立性必须显式记录；缺省 False 与旧客户端行为一致，不影响既有判分。
    used_answer: bool = False
    duration_ms: int = Field(default=0, ge=0)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)


class RemedyOut(Output):
    type: Literal["concept", "step", "condition", "method", "calculation", "unknown"] = "unknown"
    advice: str = "请检查题干与作答中的关键判断。"
    next_action: str = "回看对应讲义后再试一次。"


class BlockSubmitOut(Output):
    attempt_ref: dict | None = None
    correct: bool | None
    feedback: str
    attempt_id: str | None = None
    event_id: str | None = None
    question_id: str | None = None
    # 讲解题目命中后补充的判分信息；旧版无题提交这些字段保持空值。
    explanation: str = ""
    reason: str | None = None
    pitfall: str | None = None
    next_block_id: str | None = None
    remedy: RemedyOut = Field(default_factory=RemedyOut)


class TeachingQuestionOut(Output):
    """teach 接口对外只暴露题面与难度，答案与判分依据在提交后才返回。"""

    id: str
    stem: str
    type: str
    options: list = Field(default_factory=list)
    difficulty: Literal["easy", "medium", "hard"] = "medium"


TeachingDepth = Literal["concise", "standard", "deep", "auto"]


TeachingStyle = Literal["default", "analogy_first", "example_first", "formal_first"]


class BlockTeachIn(BaseModel):
    depth: TeachingDepth = "auto"
    style: TeachingStyle = "default"


class CheckpointOut(Output):
    id: str
    # 按空行分段，包含标题段，从 1 开始编号。
    after_paragraph: int = Field(ge=1)
    prompt: str
    hint: str


class CheckpointAnswerIn(BaseModel):
    checkpoint_id: str = Field(min_length=1, max_length=36)
    answer: str = Field(max_length=10000)


class CheckpointAnswerOut(Output):
    correct: bool
    feedback: str
    hint: str
    next_checkpoint: CheckpointOut | None = None


class UsedAnalogyOut(Output):
    id: str
    concept: str


class BlockTeachOut(Output, VizTeachExtensionV1):
    block_id: str
    lecture_md: str
    questions: list[TeachingQuestionOut]
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    cached: bool
    depth: Literal["concise", "standard", "deep"] = "standard"
    style: TeachingStyle = "default"
    checkpoints: list[CheckpointOut] = Field(default_factory=list)
    used_analogies: list[UsedAnalogyOut] = Field(default_factory=list)
    # 模型生成失败时用原文摘录兜底；前端可提示“讲解暂时不可用，可重新生成”。
    degraded: bool = False
    grounding_mode: str = "grounded"
    grounding_notice: str | None = None


class LearningBlockSummary(Output):
    id: str
    title: str
    order_index: int
    has_teaching: bool
    difficulty: Literal["easy", "medium", "hard"] = "medium"


class LearningProgress(Output):
    done: int
    total: int


class LearningStartOut(Output):
    subject: SubjectOut
    course: CourseOut
    lesson: CourseLessonOut
    assistant: AssistantOut
    blocks: list[LearningBlockSummary]
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    progress: LearningProgress


class LearningEventIn(BaseModel):
    idempotency_key: str | None = None
    plan_context: dict | None = None
    kind: Literal["note", "summary"]
    subject_id: str
    knowledge_point_id: str | None = None
    block_id: str | None = None
    detail: dict = Field(default_factory=dict)


class LearningEventOut(Output):
    attempt_ref: dict | None = None
    id: str
    subject_id: str | None
    kind: str
    knowledge_point_id: str | None
    block_id: str | None
    question_id: str | None
    correct: bool | None
    score: float | None
    duration_ms: int | None
    detail: dict
    idempotency_key: str | None
    created_at: Timestamp


class LearningEventsOut(BaseModel):
    items: list[LearningEventOut]
    total: int


class LearningSummarizeIn(BaseModel):
    """since 为空时归纳“今天”（北京时间当天）；显式传入时按数据库 UTC 时间理解。"""

    subject_id: str = Field(min_length=1)
    since: datetime | None = None


class LearningDraftOut(Output):
    id: str
    name: str
    essence: str
    pitfall: str
    source_block_id: str | None = None


class LearningDraftDetail(LearningDraftOut):
    status: str
    created_at: Timestamp


class LearningSummarizeOut(Output):
    drafts: list[LearningDraftOut]
    note_md: str
    cached: bool


class LearningDraftDecisionOut(Output):
    draft_id: str
    status: str
    knowledge_point_id: str | None = None
    created: bool = False


class LearningWeakPointOut(Output):
    knowledge_point_id: str
    name: str
    understanding_status: str
    wrong: int
    mastery: float


class DailyInsightOut(Output):
    date: str
    learned_blocks: int
    answered: int
    correct: int
    duration_minutes: float
    summary: str
    suggestion: str
    weak_points: list[LearningWeakPointOut]


class WeeklyInsightOut(Output):
    days_active: int
    events: int
    accuracy: float
    weak_points: list[LearningWeakPointOut]
    summary: str
    suggestion: str
