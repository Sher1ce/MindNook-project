"""资域：资料治理审计、不可变版本与保留的历史片段。"""
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Chunk, Created, Identity, Owned, now


class CurationJob(Identity, Owned, Created, Base):
    __tablename__ = "curation_jobs"
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    input_hash: Mapped[str] = mapped_column(String(64))
    auto_key: Mapped[str | None] = mapped_column(String(64))
    input_snapshot: Mapped[dict] = mapped_column(JSON)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    lease_token: Mapped[str | None] = mapped_column(String(36))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime)
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)
    __table_args__ = (
        UniqueConstraint("user_id", "document_id", "auto_key"),
        Index("uq_curation_active_document", "user_id", "document_id", unique=True,
              sqlite_where=status.in_(("queued", "running")),
              postgresql_where=status.in_(("queued", "running"))),
    )


class CurationItem(Identity, Owned, Created, Base):
    __tablename__ = "curation_items"
    job_id: Mapped[str] = mapped_column(ForeignKey("curation_jobs.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    risk: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    before: Mapped[dict] = mapped_column(JSON, default=dict)
    after: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    reason: Mapped[str] = mapped_column(Text, default="")
    rolled_back_at: Mapped[datetime | None] = mapped_column(DateTime)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)


class DocumentVersion(Identity, Owned, Created, Base):
    __tablename__ = "document_versions"
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("curation_jobs.id", ondelete="SET NULL"))
    reason: Mapped[str] = mapped_column(String(40))
    content_hash: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)


class CurationRetiredChunk(Base):
    __tablename__ = "curation_retired_chunks"
    chunk_id: Mapped[str] = mapped_column(ForeignKey("chunks.id", ondelete="CASCADE"), primary_key=True)


def active_chunk():
    """Collection reads use current chunks; direct ID citations retain old entities."""
    return ~Chunk.id.in_(select(CurationRetiredChunk.chunk_id))
