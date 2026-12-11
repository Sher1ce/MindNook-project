"""知识域 schema：知识点、六档状态、证据与知识点详情。"""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from .common import Output, QuestionType, Timestamp

__all__ = [
    "KnowledgePointIn",
    "UnderstandingStatus",
    "KnowledgePointPatch",
    "KnowledgePointDeleteIn",
    "KnowledgePrerequisiteIn",
    "KnowledgePrerequisiteOut",
    "KnowledgePathPoint",
    "KnowledgeLearningPathOut",
    "KnowledgePathRecommendation",
    "KnowledgeExplainIn",
    "KnowledgeRecomputeIn",
    "KnowledgeEvidenceOut",
    "KnowledgePointOut",
    "ManagedKnowledgePoint",
    "KnowledgeDocument",
    "KnowledgeQuestion",
    "KnowledgePointDetail",
]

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


class KnowledgePointDeleteIn(BaseModel):
    ids: list[Annotated[str, Field(min_length=1, max_length=36)]] = Field(min_length=1, max_length=500)


class KnowledgePrerequisiteIn(BaseModel):
    prerequisite_id: str = Field(min_length=1, max_length=36)


class KnowledgePrerequisiteOut(Output):
    id: str
    point_id: str
    prerequisite_id: str
    created_at: Timestamp


class KnowledgePathPoint(Output):
    id: str
    name: str
    subject_id: str | None
    importance: int
    wrong_count: int
    understanding_status: UnderstandingStatus
    is_weak: bool
    progress_percent: float


class KnowledgeLearningPathOut(Output):
    target: KnowledgePathPoint
    steps: list[KnowledgePathPoint]
    truncated: bool


class KnowledgePathRecommendation(KnowledgePathPoint):
    blocked_weak_count: int
    blocked_targets: list[KnowledgePathPoint]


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


class KnowledgePointMember(Output):
    id: str
    name: str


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


class ManagedKnowledgePoint(KnowledgePointOut):
    grouped_records: list[KnowledgePointMember] = Field(default_factory=list)


class KnowledgeDocument(Output):
    id: str
    title: str


class KnowledgeQuestion(Output):
    id: str
    stem: str
    type: QuestionType
    wrong_count: int


class KnowledgePointDetail(ManagedKnowledgePoint):
    documents: list[KnowledgeDocument]
    questions: list[KnowledgeQuestion]
