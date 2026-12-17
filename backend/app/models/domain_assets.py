"""assets: SQLAlchemy models; declarations preserved from models.py."""

from datetime import datetime
from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, Created, Identity, Owned, now

__all__ = ['Document', 'PaperAnalysis', 'PaperGuide', 'PaperComparison', 'Chunk', 'ArchiveJob', 'GoodQuestion']


class Document(Identity, Owned, Created, Base):
    __tablename__ = "documents"
    __table_args__ = (Index("ix_documents_owner_upload_hash", "user_id", "upload_hash"),)
    chapter_id: Mapped[str | None] = mapped_column(ForeignKey("chapters.id", ondelete="SET NULL"), index=True)
    subject_id: Mapped[str | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(Text)
    filename: Mapped[str | None] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(20))
    doc_role: Mapped[str | None] = mapped_column(String(24))
    superseded_by: Mapped[str | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), index=True
    )
    source_url: Mapped[str | None] = mapped_column(Text)
    file_path: Mapped[str | None] = mapped_column(Text)
    upload_hash: Mapped[str | None] = mapped_column(String(64))
    tags: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="processing")
    summary: Mapped[str] = mapped_column(Text, default="")
    summary_status: Mapped[str] = mapped_column(String(20), default="none")
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    # 清洗层（决策 §19）：原始层仍是原件/归档正文；老数据为空，由离线回填脚本补齐。
    content_clean: Mapped[str | None] = mapped_column(Text)
    clean_stats: Mapped[dict | None] = mapped_column(JSON)
    ingest_ai_enhance: Mapped[bool | None] = mapped_column(Boolean)
    ocr_state: Mapped[dict | None] = mapped_column(JSON)
    ocr_snapshot: Mapped[list | None] = mapped_column(JSON, deferred=True)
    ingest_classification_mode: Mapped[str | None] = mapped_column(String(12))
    ingest_classification: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    error: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now(), onupdate=lambda: now())


class PaperAnalysis(Identity, Owned, Created, Base):
    __tablename__ = "paper_analyses"
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)
    result: Mapped[dict] = mapped_column(JSON)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    questions: Mapped[list] = mapped_column(JSON, default=list)
    quiz_id: Mapped[str | None] = mapped_column(ForeignKey("quizzes.id", ondelete="SET NULL"))


class PaperGuide(Identity, Owned, Created, Base):
    """F1 论文四阶段导读：每份分析最多一份，同用户内幂等复用。

    并发保护（F01/F05/F06/N02）：status 记录生成/判分租约状态（generating/judging/ready），
    lease_expires_at 允许失败占位被接管恢复，lease_token 标识生成持有者（接管更换 token，
    旧持有者迟到提交被拒绝），version 支撑判分提交的条件更新。
    """
    __tablename__ = "paper_guides"
    analysis_id: Mapped[str] = mapped_column(
        ForeignKey("paper_analyses.id", ondelete="CASCADE"), index=True)
    result: Mapped[dict] = mapped_column(JSON)
    degraded: Mapped[bool] = mapped_column(Boolean, default=False)
    llm_calls: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="ready")
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    lease_token: Mapped[str | None] = mapped_column(String(36))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (UniqueConstraint("user_id", "analysis_id"),)


class PaperComparison(Identity, Owned, Created, Base):
    __tablename__ = "paper_comparisons"
    title: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[str | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True)
    source_analysis_ids: Mapped[list] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    note_document_id: Mapped[str | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"))


class Chunk(Identity, Owned, Created, Base):
    __tablename__ = "chunks"
    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    heading: Mapped[str | None] = mapped_column(Text)
    locator: Mapped[str | None] = mapped_column(Text)
    bboxes: Mapped[list | None] = mapped_column(JSON)
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary)
    section_id: Mapped[str | None] = mapped_column(String(40), index=True)
    source: Mapped[str | None] = mapped_column(String(30))


class ArchiveJob(Identity, Owned, Created, Base):
    __tablename__ = "archive_jobs"
    subject_id: Mapped[str] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), index=True)
    lease_token: Mapped[str | None] = mapped_column(String(36))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    stage: Mapped[str] = mapped_column(String(100), default="排队中")
    max_batches: Mapped[int] = mapped_column(Integer, default=40)
    incremental: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    mode: Mapped[str | None] = mapped_column(String(20))
    base_job_id: Mapped[str | None] = mapped_column(String(36))
    archive_version_id: Mapped[str | None] = mapped_column(String(36))
    changed: Mapped[int | None] = mapped_column(Integer)
    unchanged: Mapped[int | None] = mapped_column(Integer)
    removed: Mapped[int | None] = mapped_column(Integer)
    fallback_reason: Mapped[str | None] = mapped_column(String(30))
    input_snapshot: Mapped[dict | None] = mapped_column(JSON)
    doc_count: Mapped[int] = mapped_column(Integer, default=0)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    document_id: Mapped[str | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    result: Mapped[dict | None] = mapped_column(JSON)
    elapsed_ms: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now(), onupdate=lambda: now())

    # 同时到达的请求也只能创建一个活动任务。
    __table_args__ = (Index(
        "uq_archive_jobs_active_subject", "user_id", "subject_id", unique=True,
        sqlite_where=status.in_(("queued", "running")),
        postgresql_where=status.in_(("queued", "running")),
    ),)


class GoodQuestion(Identity, Owned, Created, Base):
    __tablename__ = "good_questions"
    __table_args__ = (
        UniqueConstraint("user_id", "question_id"),
        CheckConstraint("category IN ('classic', 'comprehensive', 'trap')"),
        CheckConstraint("status IN ('suggested', 'accepted', 'rejected')"),
        CheckConstraint("score >= 0 AND score <= 1"),
    )
    question_id: Mapped[str] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    subject_id: Mapped[str | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True)
    knowledge_point_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_points.id", ondelete="SET NULL"), index=True)
    verified_knowledge_point_ids: Mapped[list[str] | None] = mapped_column(JSON)
    category: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text)
    score: Mapped[float] = mapped_column(Float)
    version: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="suggested")

