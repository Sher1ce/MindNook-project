from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, field_validator, model_validator

Timestamp = Annotated[
    datetime,
    PlainSerializer(
        lambda value: value.replace(tzinfo=timezone.utc).isoformat()
        if value.tzinfo is None else value.isoformat(),
        return_type=str,
    ),
]
QuestionType = Literal["single_choice", "true_false", "short_answer", "calculation"]
Nonempty = Annotated[str, Field(min_length=1)]


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class OK(Output):
    ok: bool = True


class DocumentOut(Output):
    chapter_id: str | None = None
    chapter_name: str | None = None
    classification: dict | None = None
    stale: bool = False
    warnings: list[str] = Field(default_factory=list)
    id: str
    subject_id: str | None
    subject_name: str | None
    title: str
    filename: str | None
    source_type: Literal["pdf", "docx", "md", "txt", "html", "url", "text", "arxiv", "image", "archive", "pack"]
    raw_available: bool = False
    source_url: str | None
    tags: list[str]
    status: Literal["processing", "ready", "failed"]
    summary_status: Literal["none", "ready", "failed"] = "none"
    chunk_count: int
    char_count: int
    error: str | None
    created_at: Timestamp


class DocumentDetail(DocumentOut):
    preview: str


class ArchiveIn(BaseModel):
    max_batches: int = Field(default=40, ge=1, le=120)
    incremental: bool = Field(default=True, strict=True)


class ArchiveJobOut(Output):
    id: str
    subject_id: str
    subject_name: str
    status: Literal["queued", "running", "ready", "failed"]
    progress: int
    stage: str
    doc_count: int
    chunk_count: int
    error: str | None
    document_id: str | None
    elapsed_ms: int
    created_at: Timestamp
    updated_at: Timestamp
    incremental: bool = True
    mode: Literal["incremental", "full", "noop"] | None = None
    base_job_id: str | None = None
    archive_version_id: str | None = None
    changed: int | None = None
    unchanged: int | None = None
    removed: int | None = None
    fallback_reason: str | None = None
    stale: bool = False
    warnings: list[str] = Field(default_factory=list)


class ArchiveJobPage(Output):
    items: list[ArchiveJobOut]
    total: int


class TextIn(BaseModel):
    chapter_id: str | None = None
    auto_classify: bool = False
    subject_id: str | None = None
    title: Nonempty
    text: Nonempty
    tags: list[str] = Field(default_factory=list)
    source_url: str | None = None


class URLIn(BaseModel):
    chapter_id: str | None = None
    auto_classify: bool = False
    subject_id: str | None = None
    url: Nonempty
    tags: list[str] = Field(default_factory=list)


class ArxivIn(BaseModel):
    chapter_id: str | None = None
    auto_classify: bool = False
    subject_id: str | None = None
    pdf_url: Nonempty
    title: Nonempty | None = None


class DocumentPatch(BaseModel):
    chapter_id: str | None = None
    subject_id: str | None = None
    title: Nonempty | None = None
    tags: list[str] | None = None


class SessionIn(BaseModel):
    title: Nonempty | None = None
    document_ids: list[str] = Field(default_factory=list)


class TitleIn(BaseModel):
    title: Nonempty


class SessionOut(Output):
    id: str
    title: str
    document_ids: list[str]
    created_at: Timestamp
    updated_at: Timestamp
    message_count: int


class Citation(Output):
    index: int
    document_id: str
    document_title: str
    locator: str | None
    quote: str = Field(max_length=200)


ContextString = Annotated[str, Field(strict=True, max_length=64)]


class ChatContext(BaseModel):
    """客户端只提供页面与记录引用，不接受上下文正文。"""

    model_config = ConfigDict(extra="forbid")

    page: Literal[
        "library", "subjects", "knowledge", "courses", "lesson", "english", "cram",
        "chat", "quiz", "ocr", "review", "cards", "today", "papers",
    ] | None = None
    subject_id: ContextString | None = None
    knowledge_point_id: ContextString | None = None
    question_id: ContextString | None = None
    course_id: ContextString | None = None
    lesson_id: ContextString | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_null_fields(cls, value):
        if isinstance(value, dict) and any(item is None for item in value.values()):
            raise ValueError("上下文字段必须为字符串")
        return value


class MessageIn(BaseModel):
    content: Nonempty
    document_ids: list[str] = Field(default_factory=list)
    web_search: Literal["off", "fallback"] = "off"
    mode: Literal["auto", "material", "tutor"] = "auto"
    context: ChatContext | None = None


class StreamMessageIn(BaseModel):
    """研究助理流式请求；默认 auto，显式 off 时绝不联网。"""

    content: Nonempty
    document_ids: list[str] = Field(default_factory=list)
    web_search: Literal["auto", "off", "fallback"] = "auto"
    mode: Literal["auto", "material", "tutor"] = "auto"
    context: ChatContext | None = None


class ResearchIngestIn(BaseModel):
    url: Nonempty
    subject_id: str | None = None
    tags: list[str] = Field(default_factory=list)


class ResearchIngestOut(DocumentOut):
    already_exists: bool = False
    needs_confirmation: bool = False
    candidates: dict | None = None


class WebCitation(Output):
    index: int = Field(ge=1)
    title: str = Field(max_length=200)
    url: str
    domain: str
    fetched_at: Timestamp


class WebSearchStatus(Output):
    web_search_used: bool = False
    web_search_local_coverage: float = Field(default=0.0, ge=0, le=1)
    web_search_query: str | None = None
    web_search_skipped_reason: Literal["off", "no_config", "hit_local", "timeout", "error", "no_results", "fetch_failed", "budget_exceeded"] | None = "off"


class MessageOut(WebSearchStatus):
    saved_targets: list[Literal["note", "knowledge_point"]] = Field(default_factory=list)
    id: str
    session_id: str
    role: Literal["user", "assistant", "system"]
    content: str
    citations: list[Citation]
    web_citations: list[WebCitation] = Field(default_factory=list)
    created_at: Timestamp


class ChatOut(WebSearchStatus):
    user_message: MessageOut
    assistant_message: MessageOut
    mode_used: Literal["material", "tutor"]


class Option(BaseModel):
    key: Nonempty
    text: Nonempty


class KnowledgePointRef(Output):
    id: str
    name: str


class QuestionOut(Output):
    difficulty: Literal["easy", "medium", "hard"] | None = None
    chapter_id: str | None = None
    chapter_name: str | None = None
    id: str
    ordinal: int
    type: QuestionType
    stem: str
    options: list[Option]
    source_document_id: str | None
    source_quote: str | None
    kp_analysis: str = ""
    knowledge_points: list[KnowledgePointRef] = Field(default_factory=list)


class GeneratedQuestion(BaseModel):
    type: QuestionType
    stem: Nonempty
    options: list[Option] = Field(default_factory=list)
    answer: Nonempty
    explanation: str
    source_document_id: Nonempty
    source_quote: Nonempty

    @model_validator(mode="after")
    def valid_choice(self):
        if self.type == "single_choice":
            keys = [option.key.strip().casefold() for option in self.options]
            if len(keys) < 2 or len(keys) != len(set(keys)):
                raise ValueError("选择题必须包含至少两个不同选项")
            if self.answer.strip().casefold() not in keys:
                raise ValueError("选择题答案必须对应选项")
        return self


class QuizIn(BaseModel):
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)
    document_ids: list[str] = Field(default_factory=list)
    count: int = Field(default=10, ge=1, le=50)
    types: list[QuestionType] = Field(
        default_factory=lambda: ["single_choice", "short_answer"], min_length=1
    )
    difficulty: Literal["easy", "medium", "hard"] = "medium"


class QuizOut(Output):
    id: str
    title: str
    created_at: Timestamp
    questions: list[QuestionOut]
    last_attempt: "QuizAttemptOut | None" = None


class QuizSummary(Output):
    id: str
    title: str
    created_at: Timestamp
    question_count: int
    last_score: float | None


class EvidenceContext(BaseModel):
    used_hint: bool = False
    used_answer: bool = False
    duration_ms: int | None = Field(default=None, ge=0)
    difficulty: Literal["easy", "medium", "hard"] | None = None


class AnswerIn(EvidenceContext):
    question_id: str
    answer: str


class SubmitIn(BaseModel):
    answers: list[AnswerIn]
    allow_ai: bool = True
    source: Literal["quiz", "variant"] = "quiz"


class AnswerCorrectionIn(BaseModel):
    answer: Nonempty = Field(max_length=20000)
    reason: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def nonblank_answer(self):
        self.answer = self.answer.strip()
        if not self.answer:
            raise ValueError("纠正答案不能为空")
        return self


class AnswerReference(Output):
    reference_answer: str = ""
    answer_source: Literal["official", "ai", "none", "user", "builtin"] = "none"
    reference_citations: list[dict] = Field(default_factory=list)
    reference_steps: list[str] = Field(default_factory=list)
    reference_confidence: Literal["high", "medium", "low"] = "low"
    reference_warnings: list[str] = Field(default_factory=list)


class GradeResult(AnswerReference):
    question_id: str
    correct: bool
    your_answer: str
    my_answer: str
    score: float | None
    grading_status: Literal["graded", "pending"] = "graded"
    correct_answer: str
    explanation: str
    source_quote: str | None

    @model_validator(mode="before")
    @classmethod
    def legacy_reference(cls, value):
        if isinstance(value, dict) and "answer_source" not in value:
            return {**value, "reference_answer": value.get("correct_answer", ""),
                    "reference_warnings": ["历史记录未保存判分依据，需人工核对"]}
        return value


class SubmitOut(Output):
    quiz_id: str
    score: float
    correct_count: int
    total: int
    results: list[GradeResult]
    attempt_id: str | None = None
    graded_count: int = 0
    pending_count: int = 0


class QuizAttemptOut(Output):
    id: str
    submitted_at: Timestamp
    quiz_id: str
    score: float
    correct_count: int | None
    total: int
    answers: dict[str, str]
    results: list[GradeResult]
    snapshot_available: bool


class VariantOut(Output):
    id: str
    quiz_id: str
    original_question_id: str
    question: QuestionOut
    last_attempt: QuizAttemptOut | None = None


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


class CourseOutline(BaseModel):
    title: Nonempty
    description: str = ""
    lessons: list[CourseOutlineLesson] = Field(min_length=4, max_length=8)


class GeneratedCourseLesson(BaseModel):
    order_index: int = Field(ge=1)
    title: Nonempty
    objectives: list[Nonempty] = Field(default_factory=list, min_length=1)
    content_md: Nonempty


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


class ReviewOut(Output):
    difficulty: Literal["easy", "medium", "hard"] | None = None
    subject_id: str | None = None
    subject_name: str | None = None
    consecutive_correct: int = 0
    reviews_today: int = 0
    chapter_id: str | None = None
    chapter_name: str | None = None
    id: str
    question_id: str
    document_id: str | None
    stem: str
    type: QuestionType
    options: list[Option]
    correct_answer: str
    explanation: str
    kp_analysis: str = ""
    knowledge_points: list[KnowledgePointRef] = Field(default_factory=list)
    wrong_count: int
    interval_days: float
    ease: float
    due_at: Timestamp
    status: Literal["learning", "mastered"]


class AttemptIn(EvidenceContext):
    answer: str
    quality: Literal[0, 1, 3, 5] | None = None


class AttemptOut(Output):
    correct: bool
    consecutive_correct: int = 0
    next_due_at: Timestamp
    interval_days: float
    ease: float
    status: Literal["learning", "mastered"]


class ReviewStats(Output):
    due_today: int
    total: int
    mastered: int
    by_subject: list["ReviewSubject"] = Field(default_factory=list)
    reviewed_today: int = 0
    quota: int = 10


class ReviewSubject(Output):
    id: str | None
    name: str
    due_today: int


class ReviewSettingsIn(BaseModel):
    review_daily_quota: Literal[5, 10, 20]


class ReviewDeferIn(BaseModel):
    subject_id: str | None = None


class ReviewHistoryOut(Output):
    id: str
    answer: str
    correct: bool
    quality: int | None
    interval_days: float
    due_at: Timestamp
    status: Literal["learning", "mastered"]
    created_at: Timestamp


class CardsIn(BaseModel):
    document_ids: list[str] = Field(default_factory=list)
    count: int = Field(default=5, ge=1, le=50)


class GeneratedCard(BaseModel):
    front: Nonempty
    back: Nonempty
    tags: list[str] = Field(default_factory=list)
    source_document_id: Nonempty
    source_quote: Nonempty


class CardOut(Output):
    id: str
    front: str
    back: str
    tags: list[str]
    source_document_id: str | None
    source_quote: str | None
    created_at: Timestamp


class SearchIn(BaseModel):
    query: Nonempty
    max_results: int = Field(default=5, ge=1, le=20)


class WebResult(Output):
    title: str
    url: str
    snippet: str
    score: float


class WebOut(Output):
    results: list[WebResult]


class ArxivResult(Output):
    title: str
    authors: list[str]
    summary: str
    pdf_url: str
    abs_url: str
    published: str


class ArxivOut(Output):
    results: list[ArxivResult]


class LLMHealth(Output):
    configured: bool
    model: str


class SearchHealth(Output):
    tavily_configured: bool


class EmbeddingHealth(Output):
    mode: Literal["hybrid", "fts5"]
    model: str


class HealthOut(Output):
    status: Literal["ok"] = "ok"
    version: str = "Beta 1.20.1"
    llm: LLMHealth
    search: SearchHealth
    embeddings: EmbeddingHealth


class StatsOut(Output):
    subjects: int
    documents: int
    chunks: int
    quizzes: int
    review_due: int
    cards: int


class SubjectIn(BaseModel):
    name: str = Field(max_length=100)
    description: str | None = None
    color: str = Field(default="#6366f1", pattern=r"^#[0-9a-fA-F]{6}$")
    icon: str = Field(default="📘", min_length=1, max_length=8)


class SubjectPatch(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    description: str | None = None
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    icon: str | None = Field(default=None, min_length=1, max_length=8)


class SubjectOut(Output):
    id: str
    name: str
    description: str | None
    color: str
    icon: str
    document_count: int
    archive_count: int = 0
    chunk_count: int
    created_at: Timestamp


class KnowledgePointIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    summary: str = ""
    detail: str = ""
    importance: int = Field(default=3, ge=1, le=5)
    subject_id: str | None = None


UnderstandingStatus = Literal["没接触过", "见过", "能跟做", "能独立做", "熟练稳定", "能讲明白"]


class KnowledgePointPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    summary: str | None = None
    detail: str | None = None
    importance: int | None = Field(default=None, ge=1, le=5)
    subject_id: str | None = None
    understanding_status: UnderstandingStatus | None = None


class KnowledgeExplainIn(BaseModel):
    method: str = Field(min_length=8, max_length=2000)
    reason: str = Field(min_length=8, max_length=2000)
    boundary: str = Field(min_length=8, max_length=2000)
    example: str = Field(min_length=8, max_length=2000)

    @field_validator("method", "reason", "boundary", "example", mode="before")
    @classmethod
    def trim_fields(cls, value):
        return value.strip() if isinstance(value, str) else value


class KnowledgeRecomputeIn(BaseModel):
    requested_status: UnderstandingStatus | None = None


class KnowledgeEvidenceOut(Output):
    id: str
    user_id: str
    knowledge_point_id: str
    question_id: str | None
    correct: bool | None
    independent: bool | None = None
    used_hint: bool
    used_answer: bool
    duration_ms: int | None
    difficulty: str | None
    source: Literal["quiz", "photo", "lesson", "self", "review", "variant", "explain", "correction"]
    dedupe_key: str | None = None
    detail: dict = Field(default_factory=dict)
    question_summary: str | None = None
    created_at: Timestamp


class KnowledgePointOut(Output):
    id: str
    name: str
    summary: str
    detail: str
    importance: int
    mastery: float
    understanding_status: UnderstandingStatus = "没接触过"
    evidence_count: int = 0
    calibrated: bool = True
    explained_at: Timestamp | None = None
    legacy_understanding_status: str | None = None
    status_reason: str | None = None
    subject_id: str | None
    subject_name: str | None
    wrong_count: int
    review_count: int
    review_correct: int
    document_ids: list[str]
    chapter_ids: list[str] = Field(default_factory=list)
    last_activity_at: Timestamp
    created_at: Timestamp


class KnowledgeDocument(Output):
    id: str
    title: str


class KnowledgeQuestion(Output):
    id: str
    stem: str
    type: QuestionType
    wrong_count: int


class KnowledgePointDetail(KnowledgePointOut):
    documents: list[KnowledgeDocument]
    questions: list[KnowledgeQuestion]


class DocumentSummaryOut(Output):
    summary: str | None
    status: Literal["none", "ready", "failed"]
    knowledge_points: list[KnowledgePointOut]
    stale: bool = False
    warnings: list[str] = Field(default_factory=list)


class SummarizeOut(Output):
    document_id: str
    summary: str
    knowledge_points: list[KnowledgePointOut]
    elapsed_ms: int


class MistakeIn(BaseModel):
    chapter_id: str | None = None
    question_text: str = Field(min_length=1)
    my_answer: str = ""
    correct_answer: str = ""
    subject_id: str | None = None
    document_id: str | None = None
    image_document_id: str | None = None


class MistakeQuestion(Output):
    chapter_id: str | None = None
    chapter_name: str | None = None
    id: str
    stem: str
    type: QuestionType
    answer: str
    explanation: str
    kp_analysis: str


class MistakeReview(Output):
    id: str
    due_at: Timestamp
    interval_days: float


class MistakeOut(Output):
    good_question_scan: dict | None = None
    classification: dict | None = None
    needs_confirmation: bool = False
    candidates: dict | None = None
    question: MistakeQuestion
    knowledge_points: list[KnowledgePointOut]
    review_item: MistakeReview
    # T41：手录错题同样进入三态 pending，返回体追加错题状态。
    mistake: "MistakeStateOut | None" = None


class Example(Output):
    en: str = Field(min_length=1, max_length=300)
    zh: str = Field(min_length=1, max_length=300)


class WordDetailOut(Output):
    word: str
    phonetic: str = ""
    phonetic_uk: str = ""
    phonetic_us: str = ""
    pos: str = ""
    translation: list[str] = Field(default_factory=list)
    definition: list[str] = Field(default_factory=list)
    levels: list[str] = Field(default_factory=list)
    in_wordbook: bool = False
    examples: list[Example] = Field(default_factory=list)


class UserWordOut(Output):
    word: str
    phonetic: str
    phonetic_uk: str = ""
    phonetic_us: str = ""
    examples: list[Example] = Field(default_factory=list)
    translation: list[str]
    status: Literal["new", "learning", "mastered"]
    interval_days: float
    ease: float
    due_at: Timestamp
    review_count: int
    correct_count: int
    wrong_count: int
    mastery: float
    added_at: Timestamp


class WordReviewOut(Output):
    next_due_at: Timestamp
    interval_days: float
    ease: float
    status: str
    mastery: float


class CramItem(Output):
    type: Literal["knowledge_point"] = "knowledge_point"
    knowledge_point: KnowledgePointOut
    priority: float
    mastery: float
    wrong_count: int
    importance: int
    reason: str


class CramWordItem(Output):
    type: Literal["word"] = "word"
    word: UserWordOut
    priority: float
    mastery: float
    reason: str


class CramSummary(Output):
    total: int
    weak: int
    critical: int


class CramOut(Output):
    generated_at: Timestamp
    items: list[CramItem | CramWordItem]
    summary: CramSummary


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
        from .services.teaching import is_teaching_question, question_out

        return [question_out(item) if isinstance(item, dict) and (
            "_teaching" in item or is_teaching_question(item)
        ) else item for item in questions]


class BlockSubmitIn(BaseModel):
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


class BlockTeachOut(Output):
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
    kind: Literal["note", "summary"]
    subject_id: str
    knowledge_point_id: str | None = None
    block_id: str | None = None
    detail: dict = Field(default_factory=dict)


class LearningEventOut(Output):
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


# ---------------------------------------------------------------------------
# T41 / B2：错题三态与每日任务理由链
# ---------------------------------------------------------------------------

MistakeStatus = Literal["pending", "corrected", "redo_passed"]
PlanTaskKind = Literal["watch", "practice", "review", "redo"]
PlanLevel = Literal["basic", "guided", "variant", "mixed"]


class AttemptRef(Output):
    """题源引用；kind=manual/quiz_attempt/review_history/learning_event/block_attempt。"""

    kind: str
    id: str | None = None
    question_key: str | None = None


class SourceRef(Output):
    """资料定位：doc + chunk 或物理页（1 起）；三项至少一项可定位。"""

    doc_id: str | None = None
    chunk_id: str | None = None
    page_no: int | None = None
    doc_title: str | None = None
    label: str | None = None
    url: str | None = None


class MistakeTransition(Output):
    id: str
    from_status: str | None = Field(default=None, alias="from")
    to: str | None = None
    at: Timestamp | None = None
    cause: str | None = None
    fix: str | None = None
    rejection_reason: str | None = None
    version: int | None = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class MistakeStateOut(Output):
    id: str
    item_key: str
    status: MistakeStatus
    question_id: str | None = None
    block_id: str | None = None
    question_key: str | None = None
    subject_id: str | None = None
    subject_name: str | None = None
    point_ids: list[str] = Field(default_factory=list)
    point_names: list[str] = Field(default_factory=list)
    stem: str | None = None
    cause: str | None = None
    fix: str | None = None
    cycle: int = 1
    version: int = 1
    origin_ref: AttemptRef | None = None
    last_wrong_ref: AttemptRef | None = None
    last_attempt_ref: AttemptRef | None = None
    last_wrong_at: Timestamp | None = None
    source: SourceRef | None = None
    origin_snapshot: dict | None = None
    corrected_at: Timestamp | None = None
    redo_at: Timestamp | None = None
    redone_at: Timestamp | None = None
    redo_evidence_id: str | None = None
    calibration_reason: str | None = None
    transitions: list[MistakeTransition] = Field(default_factory=list)
    created_at: Timestamp
    updated_at: Timestamp | None = None


class MistakeListOut(Output):
    items: list[MistakeStateOut]
    total: int


class MistakeCorrectionIn(BaseModel):
    """订正：cause/fix 长度与空值由服务端统一校验，保证错误码可读。"""

    cause: str = ""
    fix: str = ""
    version: int = Field(default=0, ge=0)
    idempotency_key: str = ""


class MistakeCorrectionResult(Output):
    mistake: MistakeStateOut
    transition_id: str


class MistakeRedoVerificationIn(BaseModel):
    attempt_ref: AttemptRef
    version: int = Field(default=0, ge=0)
    idempotency_key: str = ""


class MistakeRedoVerificationResult(Output):
    mistake: MistakeStateOut
    verified: bool
    rejection_reason: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)


class DailyPlanTask(Output):
    id: str
    kind: PlanTaskKind
    pair_id: str | None = None
    reason: str
    source: SourceRef | None = None
    target_point: str
    target_point_name: str | None = None
    minutes: int = Field(ge=1)
    course_id: str | None = None
    lesson_id: str | None = None
    block_id: str | None = None
    subject_id: str | None = None
    question_refs: list[AttemptRef] = Field(default_factory=list)
    level: PlanLevel = "basic"
    due_at: Timestamp | None = None
    prerequisite_point_ids: list[str] = Field(default_factory=list)
    task_token: str | None = None
    status: Literal["pending", "completed"] = "pending"
    stage: str | None = None
    target_stage: str | None = None
    stage_warning: str | None = None
    completed_minutes: int | None = None


class DailyPlanDeferred(Output):
    candidate_id: str
    reason_code: Literal["budget", "source_missing", "point_unmapped", "prerequisite", "stage", "quota"]
    required_minutes: int | None = None
    reason: str | None = None


class DailyPlanOut(Output):
    day: str
    timezone: str = "Asia/Shanghai"
    minutes_budget: int
    total_minutes: int
    completed_minutes: int
    remaining_minutes: int
    tasks: list[DailyPlanTask] = Field(default_factory=list)
    deferred: list[DailyPlanDeferred] = Field(default_factory=list)


class PlanTaskCompleteIn(BaseModel):
    task_token: str = ""
    idempotency_key: str = ""


class PlanTaskCompleteOut(Output):
    task_id: str
    completed_minutes: int
    remaining_minutes: int


# MistakeOut 在文件前部，三态模型定义在后；导入期统一重建一次前向引用。
MistakeOut.model_rebuild()
