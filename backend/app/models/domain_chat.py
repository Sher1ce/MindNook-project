"""chat: SQLAlchemy models; declarations preserved from models.py."""

from datetime import datetime
from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, Created, Identity, Owned, now

__all__ = ['Artifact', 'ArtifactRevision', 'ChatSession', 'ChatMessage', 'ChatDrill', 'ChatCardDraft', 'WebUsage']


class ChatSession(Identity, Owned, Created, Base):
    __tablename__ = "chat_sessions"
    title: Mapped[str] = mapped_column(Text, default="新对话")
    document_ids: Mapped[list] = mapped_column(JSON, default=list)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)
    scope_mode: Mapped[str] = mapped_column(String(16), default="auto", server_default="auto")
    excluded_ids: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    subject_id: Mapped[str | None] = mapped_column(String(64))
    wisdom_llm_calls: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now(), onupdate=lambda: now())


class ChatMessage(Identity, Owned, Created, Base):
    __tablename__ = "chat_messages"
    __table_args__ = (Index("uq_chat_turn_role", "session_id", "client_turn_id", "role", unique=True),)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True
    )
    client_turn_id: Mapped[str | None] = mapped_column(String(64))
    turn_digest: Mapped[str | None] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    images_json: Mapped[list | None] = mapped_column(JSON)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    web_citations: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    web_search_used: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    web_search_local_coverage: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    web_search_query: Mapped[str | None] = mapped_column(Text)
    web_search_skipped_reason: Mapped[str | None] = mapped_column(String(30).evaluates_none(), default="off", server_default="off")
    agent_actions_json: Mapped[dict | None] = mapped_column(JSON)
    agent_drills_json: Mapped[list | None] = mapped_column(JSON)
    tool_trace: Mapped[list] = mapped_column(JSON, default=list, server_default="[]", nullable=False)
    page_context_json: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class ChatDrill(Identity, Owned, Created, Base):
    __tablename__ = "chat_drills"
    message_id: Mapped[str | None] = mapped_column(ForeignKey("chat_messages.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    question_fingerprint: Mapped[str] = mapped_column(String(64))
    submission_fingerprint: Mapped[str | None] = mapped_column(String(64))
    result_json: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class ChatCardDraft(Identity, Owned, Created, Base):
    __tablename__ = "chat_card_drafts"
    message_id: Mapped[str | None] = mapped_column(ForeignKey("chat_messages.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    front: Mapped[str] = mapped_column(Text)
    back: Mapped[str] = mapped_column(Text)


class WebUsage(Identity, Owned, Base):
    """每日联网额度；同一天同一用户只有一行。"""

    __tablename__ = "web_usage"
    __table_args__ = (UniqueConstraint("user_id", "date"),)
    date: Mapped[str] = mapped_column(String(10))
    count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")



class Artifact(Identity, Owned, Created, Base):
    __tablename__ = "artifacts"
    title: Mapped[str]
    kind: Mapped[str]
    current_revision_id: Mapped[str]


class ArtifactRevision(Identity, Owned, Created, Base):
    __tablename__ = "artifact_revisions"
    artifact_id: Mapped[str] = mapped_column(ForeignKey("artifacts.id", ondelete="CASCADE"), index=True)
    base_revision_id: Mapped[str | None]
    content: Mapped[str | dict] = mapped_column(JSON)
