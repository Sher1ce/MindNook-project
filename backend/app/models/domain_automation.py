from datetime import datetime
from sqlalchemy import Index, JSON, text, inspect, UniqueConstraint
from sqlalchemy.orm import mapped_column, Mapped
from .base import Base, Owned, Identity, Created


class LearningSignal(Identity, Owned, Created, Base):
    __tablename__ = "learning_signals"
    session_id: Mapped[str]
    point_id: Mapped[str]
    message_id: Mapped[str] = mapped_column(unique=True)
    kind: Mapped[str]


class TeachingSuggestion(Identity, Owned, Created, Base):
    __tablename__ = "teaching_suggestions"
    __table_args__ = (
        Index(
            "uq_micro_session",
            "user_id",
            "session_id",
            unique=True,
            sqlite_where=text("kind='micro_course'"),
            postgresql_where=text("kind='micro_course'"),
        ),
        UniqueConstraint("user_id", "document_id"),
    )
    kind: Mapped[str]
    session_id: Mapped[str | None]
    point_id: Mapped[str | None]
    document_id: Mapped[str | None]
    subject_id: Mapped[str | None]
    title: Mapped[str]
    status: Mapped[str] = mapped_column(default="pending")
    assistant_id: Mapped[str | None]
    dismissed_at: Mapped[datetime | None]
    draft_id: Mapped[str | None]


class AutomationJob(Identity, Owned, Created, Base):
    __tablename__ = "automation_jobs"
    kind: Mapped[str]
    status: Mapped[str]
    result: Mapped[dict] = mapped_column(JSON, default=dict)


class ExamPolicyOverride(Identity, Owned, Base):
    __tablename__ = "exam_policy_overrides"
    __table_args__ = (UniqueConstraint("user_id", "subject_id"),)
    subject_id: Mapped[str]
    mode: Mapped[str]
    version: Mapped[int] = mapped_column(default=1)


class RetestTask(Identity, Owned, Created, Base):
    __tablename__ = "retest_tasks"
    __table_args__ = (UniqueConstraint("user_id", "point_id", "question_id"),)
    question_id: Mapped[str]
    point_id: Mapped[str]
    status: Mapped[str] = mapped_column(default="waiting_correction")
    due_at: Mapped[datetime | None]
    variant_id: Mapped[str | None]


class AutomationEvent(Owned, Created, Base):
    __tablename__ = "automation_events"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    kind: Mapped[str]
    payload: Mapped[dict] = mapped_column(JSON)


def migrate(engine):
    with engine.begin() as conn:
        for table in ("courses", "course_spec_drafts"):
            if "duration_minutes" not in {
                c["name"] for c in inspect(conn).get_columns(table)
            }:
                conn.execute(
                    text(f"ALTER TABLE {table} ADD COLUMN duration_minutes INTEGER")
                )
