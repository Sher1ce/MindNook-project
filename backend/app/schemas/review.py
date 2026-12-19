"""复习域 schema：复习队列、错题三态、每日计划与生词/冲刺。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .common import Output, QuestionType, Timestamp
from .knowledge import KnowledgePointOut
from .quiz import EvidenceContext, KnowledgePointRef, Option

__all__ = [
    "ReviewOut",
    "AttemptIn",
    "AttemptOut",
    "ReviewStats",
    "ReviewSubject",
    "ReviewSettingsIn",
    "ReviewDeferIn",
    "ReviewHistoryOut",
    "MistakeIn",
    "MistakeQuestion",
    "MistakeReview",
    "MistakeOut",
    "Example",
    "WordDetailOut",
    "UserWordOut",
    "WordReviewOut",
    "CramItem",
    "CramWordItem",
    "CramSummary",
    "CramOut",
    "MistakeStatus",
    "PlanTaskKind",
    "PlanLevel",
    "AttemptRef",
    "SourceRef",
    "MistakeTransition",
    "MistakeStateOut",
    "MistakeListOut",
    "MistakeCorrectionIn",
    "MistakeCorrectionResult",
    "MistakeRedoVerificationIn",
    "MistakeRedoVerificationResult",
    "DailyPlanTask",
    "DailyPlanDeferred",
    "DailyPlanOut",
    "PlanTaskCompleteIn",
    "PlanTaskCompleteOut",
    "PlanContext",
    "LegacyDailyPlanOut",
    "LegacyPlanTaskCompleteOut",
]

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
    # kp_analysis is internal grading context; it stays in the DB column only.
    knowledge_points: list[KnowledgePointRef] = Field(default_factory=list)
    wrong_count: int
    interval_days: float
    ease: float
    due_at: Timestamp
    status: Literal["learning", "mastered"]


class AttemptIn(EvidenceContext):
    answer: str
    quality: Literal[0, 1, 3, 5] | None = None
    self_reported_guess: str | bool | None = None
    plan_context: "PlanContext | None" = None
    review_token: str | None = Field(default=None, min_length=1, max_length=2048)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)


class MasteryChange(Output):
    knowledge_point_id: str
    before: str
    after: str
    calibrated: bool


class AttemptOut(Output):
    mastery_transition: dict | None = None
    mastery_changes: list[MasteryChange] = Field(default_factory=list)
    next_action: Literal["relearn", "independent_retest", "spaced_review", "explain"] | None = None
    correct: bool
    consecutive_correct: int = 0
    next_due_at: Timestamp
    interval_days: float
    ease: float
    status: Literal["learning", "mastered"]
    attempt_ref: "AttemptRef | None" = None
    evidence_recorded: bool | None = None
    independent_count: int | None = Field(default=None, description="本题已记录的独立正确复习次数")
    source_document_id: str | None = None
    source_locator: str | None = None
    error_cause: Literal["concept", "step", "condition", "method", "calculation"] | None = None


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
    attempt_ref: "AttemptRef | None" = None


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


ErrorTag = Literal["concept", "formula", "calculation", "reading", "method", "other"]


class MistakeTransition(Output):
    id: str
    from_status: str | None = Field(default=None, alias="from")
    to: str | None = None
    at: Timestamp | None = None
    cause: str | None = None
    error_tag: ErrorTag | None = None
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
    error_tag: ErrorTag | None = None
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
    error_tag: ErrorTag | None = None
    version: int = Field(default=0, ge=0)
    idempotency_key: str = ""


class MistakeCorrectionResult(Output):
    mistake: MistakeStateOut
    transition_id: str


class MistakeRedoVerificationIn(BaseModel):
    attempt_ref: AttemptRef
    version: int = Field(default=0, ge=0)
    idempotency_key: str = ""
    plan_context: "PlanContext | None" = None


class MistakeRedoVerificationResult(Output):
    mistake: MistakeStateOut
    verified: bool
    rejection_reason: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    attempt_ref: AttemptRef | None = None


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


# Preserve the original response shape when R7 routing is disabled.
LegacyDailyPlanOut = DailyPlanOut
LegacyPlanTaskCompleteOut = PlanTaskCompleteOut


class PlanContext(BaseModel):
    task_id: str = Field(min_length=1)
    task_token: str = Field(min_length=1)


class PlanAction(Output):
    kind: Literal["review_item", "retention_check", "mistake", "word", "lesson"]
    ref_id: str


PlanTaskKind = Literal["watch", "practice", "review", "redo", "retention", "word"]


class DailyPlanTask(DailyPlanTask):
    kind: PlanTaskKind
    target_point: str | None = None
    level: PlanLevel | None = "basic"
    token_version: int | None = None
    due_ids: list[str] = Field(default_factory=list)
    action: PlanAction | None = None
    obligations: list[dict] = Field(default_factory=list)
    action_refs: list[AttemptRef] = Field(default_factory=list)
    slot: int | None = None
    cycle: int | None = None
    point_unmapped: bool = False


class DailyPlanDeferred(DailyPlanDeferred):
    reason_code: str
    subject_id: str | None = None
    course_id: str | None = None
    due_ids: list[str] = Field(default_factory=list)


class DailyPlanOut(DailyPlanOut):
    mode: Literal["normal", "cram"] = "normal"
    generated_at: Timestamp | None = None
    policy_version: str | None = None
    due_counts: dict[str, int] = Field(default_factory=dict)
    review_quota: dict[str, int] = Field(default_factory=dict)
    unallocated_minutes: int = 0
    repair_summary: dict[str, int] = Field(default_factory=dict)
    tasks: list[DailyPlanTask] = Field(default_factory=list)
    deferred: list[DailyPlanDeferred] = Field(default_factory=list)


class PlanTaskCompleteIn(PlanTaskCompleteIn):
    action_refs: list[AttemptRef] = Field(default_factory=list)


class PlanTaskCompleteOut(PlanTaskCompleteOut):
    outcome: Literal["completed", "needs_work"] = "completed"
    verification_state: Literal["verified", "legacy_unverified"] = "legacy_unverified"
    saved_action_refs: list[AttemptRef] = Field(default_factory=list)


# MistakeOut 在文件前部，三态模型定义在后；导入期统一重建一次前向引用。
MistakeOut.model_rebuild()
AttemptIn.model_rebuild()
AttemptOut.model_rebuild()
WordReviewOut.model_rebuild()
MistakeRedoVerificationIn.model_rebuild()
