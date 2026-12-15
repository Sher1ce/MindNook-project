"""Persistent user-scoped agent action ledger."""
from datetime import datetime
from sqlalchemy import JSON, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, Created, Identity, Owned, now


class State(Created):
    status: Mapped[str]
    updated_at: Mapped[datetime] = mapped_column(default=lambda: now(), onupdate=lambda: now())


class AgentRun(Identity, Owned, State, Base):
    __tablename__ = "agent_runs"
    session_id: Mapped[str] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"))
    message_id: Mapped[str | None] = mapped_column(unique=True)
    goal: Mapped[str]
    budget_json: Mapped[dict] = mapped_column(JSON, default=dict)
    summary: Mapped[str] = mapped_column(default="")


class AgentStep(Identity, State, Base):
    __tablename__ = "agent_steps"
    __table_args__ = (UniqueConstraint("run_id", "seq"),)
    run_id: Mapped[str] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"))
    seq: Mapped[int]
    tool_name: Mapped[str]
    args_hash: Mapped[str]
    idempotency_key: Mapped[str] = mapped_column(unique=True)
    entity_ref: Mapped[str]
    snapshot: Mapped[str | None]
    result_hash: Mapped[str]


class AgentConfirmation(Identity, Owned, Base):
    __tablename__ = "agent_confirmations"
    run_id: Mapped[str] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True)
    step_id: Mapped[str] = mapped_column(ForeignKey("agent_steps.id", ondelete="CASCADE"), unique=True)
    session_id: Mapped[str]
    action_id: Mapped[str]
    tool_name: Mapped[str]
    args_json: Mapped[dict] = mapped_column(JSON)
    args_hash: Mapped[str]
    expected_version: Mapped[str]
    preview_json: Mapped[dict] = mapped_column(JSON)
    expires_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None]
    status: Mapped[str]


class AgentEvent(Identity, Created, Base):
    __tablename__ = "agent_events"
    __table_args__ = (UniqueConstraint("run_id", "seq"),)
    run_id: Mapped[str] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"))
    seq: Mapped[int]
    step_id: Mapped[str]
    event_type: Mapped[str]
    payload_json: Mapped[dict] = mapped_column(JSON)
