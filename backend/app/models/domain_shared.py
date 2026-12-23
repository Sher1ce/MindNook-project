"""shared: SQLAlchemy models; declarations preserved from models.py."""

from datetime import datetime
from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from ..services.platform.auth_context import current_user_id
from .base import Base, Created, Identity, Owned, new_id, now

__all__ = ['LearnerAdjustment', 'TodayIntent', 'User', 'LearnerProfile', 'Subject', 'UserSettings', 'AiHintLedger', 'IdempotentRequest', 'DailyQuote', 'QuoteFavorite', 'QuotePreference', 'LearningEvent']


class User(Identity, Owned, Created, Base):
    __tablename__ = "users"


class LearnerAdjustment(Identity, Owned, Created, Base):
    __tablename__ = "learner_adjustments"
    action: Mapped[str]
    scope: Mapped[str]
    scope_id: Mapped[str | None]
    field: Mapped[str]
    value: Mapped[object] = mapped_column(JSON)
    reason: Mapped[str | None]
    origin: Mapped[str] = mapped_column(default="user")
    undo_id: Mapped[str | None] = mapped_column(unique=True)


class LearnerProfile(Base):
    revision: Mapped[int] = mapped_column(default=0, server_default="0")
    __tablename__ = "profiles"
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    goal: Mapped[str] = mapped_column(String(20), default="期末")
    level: Mapped[str] = mapped_column(String(100), default="未设置")
    preference: Mapped[str] = mapped_column(String(20), default="先思路")
    daily_minutes: Mapped[int] = mapped_column(Integer, default=30)
    onboarding_status: Mapped[str] = mapped_column(String(12), default="pending", server_default="pending")
    major: Mapped[str | None] = mapped_column(Text)
    grade: Mapped[str | None] = mapped_column(Text)
    learning_needs_json: Mapped[dict | None] = mapped_column(JSON)
    exam_target: Mapped[str | None] = mapped_column(Text)
    exam_date: Mapped[str | None] = mapped_column(Text)
    daily_budget_minutes: Mapped[int | None] = mapped_column(Integer)
    teaching_preference: Mapped[str | None] = mapped_column(Text)
    english_stage: Mapped[str | None] = mapped_column(Text)


class TodayIntent(Base):
    __tablename__ = "today_intents"
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    intent_date: Mapped[str] = mapped_column(String(10), primary_key=True)
    subject_id: Mapped[str | None] = mapped_column(ForeignKey("subjects.id", ondelete="SET NULL"))
    goal_type: Mapped[str] = mapped_column(String(20), default="free")
    budget_minutes: Mapped[int] = mapped_column(Integer, default=30)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now(), onupdate=lambda: now())


class Subject(Identity, Owned, Created, Base):
    stage: Mapped[str | None]
    layout_json: Mapped[list | dict | None] = mapped_column(JSON)
    __tablename__ = "subjects"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    color: Mapped[str] = mapped_column(String(20), default="#6366f1")
    icon: Mapped[str] = mapped_column(String(8), default="📘")
    category_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))


class UserSettings(Base):
    __tablename__ = "user_settings"
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    review_daily_quota: Mapped[int] = mapped_column(Integer, default=10, server_default="10")
    ai_proactive_hints: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")


class AiHintLedger(Base):
    """shared：提示签发记账；复合主键与条件更新防并发超发。"""
    __tablename__ = "ai_hint_ledger"
    __table_args__ = (CheckConstraint("count BETWEEN 0 AND 3"),)
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    date: Mapped[str] = mapped_column(String(10), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_kind: Mapped[str | None] = mapped_column(String(30))


class IdempotentRequest(Identity, Owned, Created, Base):
    __tablename__ = "idempotent_requests"
    __table_args__ = (UniqueConstraint("user_id", "scope", "key"),)
    scope: Mapped[str] = mapped_column(String(60))
    key: Mapped[str] = mapped_column(String(200))
    payload_hash: Mapped[str] = mapped_column(String(64))
    token: Mapped[str] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(20), default="running")
    lease_expires_at: Mapped[datetime] = mapped_column(DateTime)
    response: Mapped[dict | None] = mapped_column(JSON)


class DailyQuote(Identity, Created, Base):
    """今日名言语料；只收录可核实的公有领域来源，按 text 去重。"""

    __tablename__ = "daily_quotes"
    __table_args__ = (UniqueConstraint("text", name="uq_daily_quotes_text"),)
    text: Mapped[str] = mapped_column(Text)
    author: Mapped[str] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(20), index=True)
    tags: Mapped[list | None] = mapped_column(JSON, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")


class QuoteFavorite(Base):
    """用户收藏；user_id + quote_id 复合主键，删除名言时级联清理。"""

    __tablename__ = "quote_favorites"
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    quote_id: Mapped[str] = mapped_column(
        ForeignKey("daily_quotes.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())


class QuotePreference(Base):
    """今日名言偏好；未保存时读取默认值，不产生写入。"""

    __tablename__ = "quote_preferences"
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    quote_categories: Mapped[str] = mapped_column(String(20), default="all", server_default="all")
    quote_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now(), onupdate=lambda: now())


class LearningEvent(Base):
    """记录员写入的学习事实；idempotency_key 唯一（可空）防止重复计分。"""

    __tablename__ = "learning_events"
    __table_args__ = (
        Index("ix_learning_events_user_subject_created", "user_id", "subject_id", "created_at"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(100), default=lambda: current_user_id(allow_default=True), index=True
    )
    subject_id: Mapped[str | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20))
    knowledge_point_id: Mapped[str | None] = mapped_column(String(36))
    block_id: Mapped[str | None] = mapped_column(
        ForeignKey("lecture_blocks.id", ondelete="SET NULL"), index=True
    )
    question_id: Mapped[str | None] = mapped_column(String(36))
    correct: Mapped[bool | None] = mapped_column(Boolean)
    score: Mapped[float | None] = mapped_column(Float)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())

