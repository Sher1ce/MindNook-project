"""knowledge: SQLAlchemy models; declarations preserved from models.py."""

from datetime import datetime
from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.schema import CreateIndex
from ..services.platform.auth_context import current_user_id
from .base import Base, Created, Identity, Owned, new_id, now

__all__ = [
    "KnowledgePoint", "KnowledgePrerequisite", "Analogy", "KnowledgeEvidence",
    "TodayKnowledgeCompletion", "KnowledgePointDocument", "KnowledgePointQuestion",
    "KnowledgeNote", "KnowledgeDraft", "AiNote",
]


class KnowledgePoint(Identity, Owned, Created, Base):
    __tablename__ = "knowledge_points"
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    __mapper_args__ = {"version_id_col": version}
    subject_id: Mapped[str | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(200), index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    importance: Mapped[int] = mapped_column(Integer, default=3)
    mastery: Mapped[float] = mapped_column(Float, default=50.0)  # Deprecated legacy cache; never a decision input.
    understanding_status: Mapped[str] = mapped_column(
        String(20), default="没接触过", server_default="没接触过")
    legacy_understanding_status: Mapped[str | None] = mapped_column(String(20))
    calibrated: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    explained_at: Mapped[datetime | None] = mapped_column(DateTime)
    status_reason: Mapped[str | None] = mapped_column(Text)
    status_request_key: Mapped[str | None] = mapped_column(String(64))
    wrong_count: Mapped[int] = mapped_column(Integer, default=0)
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    review_correct: Mapped[int] = mapped_column(Integer, default=0)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now(), onupdate=lambda: now())


class KnowledgePrerequisite(Identity, Owned, Created, Base):
    __tablename__ = "knowledge_prerequisites"
    __table_args__ = (
        UniqueConstraint("user_id", "point_id", "prerequisite_id"),
        CheckConstraint("point_id != prerequisite_id"),
    )
    point_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"), index=True,
    )
    prerequisite_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"), index=True,
    )


class Analogy(Identity, Owned, Created, Base):
    __tablename__ = "analogies"
    __table_args__ = (
        CheckConstraint("length(trim(concept)) BETWEEN 1 AND 40"),
        CheckConstraint("length(trim(analogy)) BETWEEN 1 AND 200"),
        CheckConstraint("source IN ('manual', 'extracted', 'golden')"),
        Index("uq_analogies_user_subject_content", "user_id", "subject_id", "concept", "analogy", unique=True),
        Index("ix_analogies_user_subject_created", "user_id", "subject_id", "created_at"),
        Index("ix_analogies_user_point_created", "user_id", "knowledge_point_id", "created_at"),
    )
    subject_id: Mapped[str] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"))
    knowledge_point_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL"))
    concept: Mapped[str] = mapped_column(String(40))
    analogy: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(20), default="manual")


# create_all also repairs missing indexes on an existing table, without touching db.py.
for _analogy_index in Analogy.__table__.indexes:
    event.listen(Base.metadata, "after_create", CreateIndex(_analogy_index, if_not_exists=True))


class KnowledgeEvidence(Identity, Owned, Created, Base):
    __tablename__ = "knowledge_evidence"
    __table_args__ = (
        CheckConstraint("source IN ('quiz', 'photo', 'lesson', 'self', 'review', 'variant', 'explain', 'correction')"),
        Index("ix_knowledge_evidence_point_user_time", "knowledge_point_id", "user_id", "created_at"),
        UniqueConstraint("user_id", "knowledge_point_id", "dedupe_key", name="uq_knowledge_evidence_origin"),
    )
    knowledge_point_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"))
    # Evidence survives deletion of its original quiz/question.
    question_id: Mapped[str | None] = mapped_column(
        ForeignKey("questions.id", ondelete="SET NULL"))
    correct: Mapped[bool | None] = mapped_column(Boolean)
    independent: Mapped[bool | None] = mapped_column(Boolean)
    used_hint: Mapped[bool] = mapped_column(Boolean, default=False)
    used_answer: Mapped[bool] = mapped_column(Boolean, default=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    difficulty: Mapped[str | None] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(20))
    dedupe_key: Mapped[str | None] = mapped_column(String(200))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


class TodayKnowledgeCompletion(Base):
    __tablename__ = "today_knowledge_completions"
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    date: Mapped[str] = mapped_column(String(10), primary_key=True)
    knowledge_point_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"), primary_key=True,
    )


class KnowledgePointDocument(Identity, Base):
    __tablename__ = "kp_documents"
    __table_args__ = (UniqueConstraint("knowledge_point_id", "document_id"),)
    knowledge_point_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )


class KnowledgePointQuestion(Identity, Base):
    __tablename__ = "kp_questions"
    __table_args__ = (UniqueConstraint("knowledge_point_id", "question_id"),)
    knowledge_point_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="CASCADE"), index=True
    )
    question_id: Mapped[str] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), index=True
    )


class KnowledgeNote(Base):
    """归纳师的一次归纳批次；user+subject+batch_key 唯一，重复请求直接复用。"""

    __tablename__ = "knowledge_notes"
    __table_args__ = (
        UniqueConstraint("user_id", "subject_id", "batch_key", name="uq_knowledge_notes_batch"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(100), default=lambda: current_user_id(allow_default=True), index=True
    )
    subject_id: Mapped[str] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"), index=True
    )
    batch_key: Mapped[str] = mapped_column(String(200), index=True)
    note_md: Mapped[str] = mapped_column(Text, default="")
    draft_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())


class KnowledgeDraft(Base):
    """待确认的知识点草稿；确认后记录派生出的知识点，拒绝后不可再确认。"""

    __tablename__ = "knowledge_drafts"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'confirmed', 'rejected')"),
        Index("ix_knowledge_drafts_user_subject_status", "user_id", "subject_id", "status"),
        Index("ix_knowledge_drafts_batch_key", "batch_key"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(100), default=lambda: current_user_id(allow_default=True), index=True
    )
    subject_id: Mapped[str] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    essence: Mapped[str] = mapped_column(Text, default="")
    pitfall: Mapped[str] = mapped_column(Text, default="")
    source_block_id: Mapped[str | None] = mapped_column(
        ForeignKey("lecture_blocks.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")
    batch_key: Mapped[str] = mapped_column(String(200))
    knowledge_point_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())


class AiNote(Identity, Owned, Created, Base):
    """章节学习材料；不与知识归纳批次、掌握证据混用。"""
    __tablename__ = "ai_notes"
    subject_id: Mapped[str] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), index=True)
    course_id: Mapped[str | None] = mapped_column(ForeignKey("courses.id", ondelete="SET NULL"), index=True)
    lesson_id: Mapped[str | None] = mapped_column(ForeignKey("course_lessons.id", ondelete="SET NULL"), index=True)
    chapter_key: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(200))
    content_json: Mapped[dict] = mapped_column(JSON)
    citations_json: Mapped[list] = mapped_column(JSON)
    scope_json: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    degraded: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)
    # 非空骨架先持久化抢占，供应商请求前计数；进程崩溃不重新发起收费请求。
    generation_token: Mapped[str | None] = mapped_column(String(36))
    generation_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    llm_calls: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'confirmed')"),
        CheckConstraint("llm_calls BETWEEN 0 AND 2"),
        CheckConstraint("length(trim(title)) > 0"),
        Index("uq_ai_notes_draft_scope", "user_id", "chapter_key", unique=True,
              sqlite_where=status == "draft", postgresql_where=status == "draft"),
    )

