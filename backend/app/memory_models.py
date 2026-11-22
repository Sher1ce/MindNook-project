"""知域：四层分层会话记忆库中心 + 初学宽容基线与趋势巩固 + 自我评述诊断（防蒙对伪掌握）模型与请求契约。"""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from . import wisdom_models  # noqa: F401 — ensure wisdom_nodes/wisdom_subskills registered in metadata
from .models import Base, Created, Identity, Owned, now
from .schemas.common import Output, Timestamp

__all__ = [
    "MEMORY_TIERS",
    "MEMORY_EVENT_KINDS",
    "CONFIDENCE_LEVELS",
    "MEMORY_KINDS",
    "MEMORY_URGENCIES",
    "LearnerMemory",
    "MemoryCreateIn",
    "MemoryUpdateIn",
    "MemoryOut",
    "MemoryListOut",
    "PracticeBatchIn",
    "ConsolidateIn",
    "ConsolidateOut",
    "ArchiveSessionIn",
    "SelfEvalVariant",
    "SelfEvalDiagnoseIn",
    "SelfEvalDiagnoseOut",
]

MEMORY_TIERS = ("core", "subject", "chapter", "event")
MEMORY_EVENT_KINDS = ("questioning", "training", "practice", "self_eval")
CONFIDENCE_LEVELS = ("solid", "eliminated", "guessed")
MEMORY_KINDS = ("legacy", "wisdom_chapter", "failure_mode")
MEMORY_URGENCIES = ("normal", "urgent")

class LearnerMemory(Identity, Owned, Created, Base):
    """分层会话记忆条目：
    - core：中枢核心记忆库（长期目标、通用习惯、跨学科稳定弱项/偏好）
    - subject：学科记忆库（单科掌握趋势、重复错因沉淀）
    - chapter：章节/知识点记忆（包含初学宽容探索期基线 is_baseline 与最新水位）
    - event：平行事件流（questioning 提问 / training 定时训练 / practice 边学边练 / self_eval 自我评述）
    """

    __tablename__ = "learner_memories"
    __table_args__ = (
        CheckConstraint("tier IN ('core', 'subject', 'chapter', 'event')"),
        CheckConstraint("event_kind IS NULL OR event_kind IN ('questioning', 'training', 'practice', 'self_eval')"),
        CheckConstraint("status IN ('active', 'resolved', 'superseded')"),
        CheckConstraint("confidence_level IS NULL OR confidence_level IN ('solid', 'eliminated', 'guessed')"),
        CheckConstraint("memory_kind IN ('legacy', 'wisdom_chapter', 'failure_mode')"),
        CheckConstraint("urgency IN ('normal', 'urgent')"),
        Index("ix_learner_memories_user_tier_status", "user_id", "tier", "status"),
        Index("ix_learner_memories_user_subject_chapter", "user_id", "subject_id", "chapter_id"),
        Index("ix_learner_memories_user_error_tag", "user_id", "error_tag", "status"),
        Index("ix_learner_memories_user_kind_status", "user_id", "memory_kind", "status"),
        Index(
            "ux_learner_memories_wisdom_scope",
            "user_id",
            "wisdom_node_id",
            "sub_skill_id",
            unique=True,
            sqlite_where=text(
                "wisdom_node_id IS NOT NULL AND sub_skill_id IS NOT NULL "
                "AND memory_kind IN ('wisdom_chapter','failure_mode')"
            ),
            postgresql_where=text(
                "wisdom_node_id IS NOT NULL AND sub_skill_id IS NOT NULL "
                "AND memory_kind IN ('wisdom_chapter','failure_mode')"
            ),
        ),
    )

    tier: Mapped[str] = mapped_column(String(20), index=True)
    event_kind: Mapped[str | None] = mapped_column(String(20), index=True)
    subject_id: Mapped[str | None] = mapped_column(ForeignKey("subjects.id", ondelete="SET NULL"), index=True)
    chapter_id: Mapped[str | None] = mapped_column(ForeignKey("chapters.id", ondelete="SET NULL"), index=True)
    knowledge_point_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL"), index=True
    )
    question_id: Mapped[str | None] = mapped_column(ForeignKey("questions.id", ondelete="SET NULL"), index=True)
    session_id: Mapped[str | None] = mapped_column(ForeignKey("chat_sessions.id", ondelete="SET NULL"), index=True)
    wisdom_node_id: Mapped[str | None] = mapped_column(
        ForeignKey("wisdom_nodes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    sub_skill_id: Mapped[str | None] = mapped_column(
        ForeignKey("wisdom_subskills.id", ondelete="SET NULL"), nullable=True, index=True
    )
    memory_kind: Mapped[str] = mapped_column(
        String(30), default="legacy", server_default="legacy", nullable=False, index=True
    )
    urgency: Mapped[str] = mapped_column(
        String(20), default="normal", server_default="normal", nullable=False
    )
    urgent_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    summary: Mapped[str] = mapped_column(Text)
    error_tag: Mapped[str | None] = mapped_column(String(40), index=True)
    confidence_level: Mapped[str | None] = mapped_column(String(20))
    self_note: Mapped[str | None] = mapped_column(Text)
    is_baseline: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    accuracy: Mapped[float | None] = mapped_column(Float)
    attempt_count: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    occurrence_count: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    source_ref: Mapped[str | None] = mapped_column(String(120))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

class MemoryCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    tier: Literal["core", "subject", "chapter", "event"] = "event"
    event_kind: Literal["questioning", "training", "practice", "self_eval"] | None = None
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    chapter_id: str | None = Field(default=None, min_length=1, max_length=64)
    knowledge_point_id: str | None = Field(default=None, min_length=1, max_length=64)
    question_id: str | None = Field(default=None, min_length=1, max_length=64)
    session_id: str | None = Field(default=None, min_length=1, max_length=64)
    title: str = Field(default="", max_length=200)
    summary: str = Field(min_length=1, max_length=2000)
    error_tag: str | None = Field(default=None, max_length=40)
    confidence_level: Literal["solid", "eliminated", "guessed"] | None = None
    self_note: str | None = Field(default=None, max_length=2000)
    is_baseline: bool = False
    status: Literal["active", "resolved", "superseded"] = "active"
    accuracy: float | None = Field(default=None, ge=0.0, le=1.0)
    attempt_count: int = Field(default=1, ge=1, le=10000)
    occurrence_count: int = Field(default=1, ge=1, le=10000)
    source_ref: str | None = Field(default=None, max_length=120)
    detail: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_tier_event(self):
        if self.tier == "event" and self.event_kind is None:
            self.event_kind = "practice"
        if self.tier != "event" and self.event_kind is not None:
            raise ValueError("仅 event 层级记忆允许设置 event_kind")
        return self

class MemoryUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str | None = Field(default=None, max_length=200)
    summary: str | None = Field(default=None, min_length=1, max_length=2000)
    error_tag: str | None = Field(default=None, max_length=40)
    confidence_level: Literal["solid", "eliminated", "guessed"] | None = None
    self_note: str | None = Field(default=None, max_length=2000)
    is_baseline: bool | None = None
    status: Literal["active", "resolved", "superseded"] | None = None
    accuracy: float | None = Field(default=None, ge=0.0, le=1.0)
    occurrence_count: int | None = Field(default=None, ge=1, le=10000)
    detail: dict[str, Any] | None = None

class MemoryOut(Output):
    id: str
    tier: str
    event_kind: str | None = None
    subject_id: str | None = None
    chapter_id: str | None = None
    knowledge_point_id: str | None = None
    question_id: str | None = None
    session_id: str | None = None
    title: str
    summary: str
    error_tag: str | None = None
    confidence_level: str | None = None
    self_note: str | None = None
    is_baseline: bool
    status: str
    accuracy: float | None = None
    attempt_count: int
    occurrence_count: int
    source_ref: str | None = None
    detail: dict[str, Any] = Field(default_factory=dict)
    created_at: Timestamp
    updated_at: Timestamp

class MemoryListOut(Output):
    items: list[MemoryOut]
    total: int
    by_tier: dict[str, int] = Field(default_factory=dict)

class PracticeBatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    chapter_id: str | None = Field(default=None, min_length=1, max_length=64)
    knowledge_point_id: str | None = Field(default=None, min_length=1, max_length=64)
    event_kind: Literal["practice", "training"] = "practice"
    total_questions: int = Field(ge=1, le=200)
    correct_count: int = Field(ge=0, le=200)
    error_tags: list[str] = Field(default_factory=list, max_length=20)
    summary: str | None = Field(default=None, max_length=1000)
    source_ref: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def _check_counts(self):
        if self.correct_count > self.total_questions:
            raise ValueError("correct_count 不能大于 total_questions")
        return self

class ConsolidateIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    practice_batch: PracticeBatchIn | None = None

class ConsolidateOut(Output):
    promoted_subject: list[MemoryOut] = Field(default_factory=list)
    promoted_core: list[MemoryOut] = Field(default_factory=list)
    resolved_count: int = 0
    chapter_snapshot: MemoryOut | None = None

class ArchiveSessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    session_id: str | None = Field(default=None, min_length=1, max_length=64)
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    chapter_id: str | None = Field(default=None, min_length=1, max_length=64)
    knowledge_point_id: str | None = Field(default=None, min_length=1, max_length=64)
    questions: list[str] = Field(default_factory=list, max_length=50)
    error_tag: str | None = Field(default=None, max_length=40)

class SelfEvalVariant(Output):
    type: Literal["single_choice", "short_answer", "true_false"] = "short_answer"
    stem: str
    options: list[dict[str, str]] = Field(default_factory=list)
    answer: str = ""
    explanation: str = ""
    answer_revealed: bool = True

    def safe_projection(self, *, allow_answer: bool = False) -> "SelfEvalVariant":
        """受保护变式题目揭示投影：默认剥离 answer 与 explanation。"""
        if allow_answer:
            return self.model_copy(update={"answer_revealed": True})
        return self.model_copy(update={"answer": "", "explanation": "", "answer_revealed": False})

class SelfEvalDiagnoseIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question_id: str | None = Field(default=None, min_length=1, max_length=64)
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    chapter_id: str | None = Field(default=None, min_length=1, max_length=64)
    knowledge_point_id: str | None = Field(default=None, min_length=1, max_length=64)
    stem: str | None = Field(default=None, min_length=1, max_length=2000)
    student_answer: str = Field(default="", max_length=2000)
    correct: bool = True
    confidence_level: Literal["solid", "eliminated", "guessed"] = "guessed"
    self_note: str = Field(default="", max_length=2000)
    error_tag: str | None = Field(default=None, max_length=40)
    reveal_answers: bool = True

class SelfEvalDiagnoseOut(Output):
    memory: MemoryOut | None = None
    pseudo_mastery: bool
    srs_cap_interval_days: int | None = None
    diagnosis: str
    probing_question: str
    variants: list[SelfEvalVariant] = Field(default_factory=list)
    degraded: bool = False

    def safe_projection(self, *, allow_answer: bool = False) -> "SelfEvalDiagnoseOut":
        return self.model_copy(
            update={"variants": [v.safe_projection(allow_answer=allow_answer) for v in self.variants]}
        )
