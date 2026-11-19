"""review: SQLAlchemy models; declarations preserved from models.py."""

from datetime import date, datetime
from sqlalchemy import JSON, Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, Created, Identity, Owned, now

__all__ = ['ReviewItem', 'ReviewHistory', 'Card', 'UserWord', 'WordExampleCache', 'WordReview', 'MistakeState']


class ReviewItem(Identity, Owned, Created, Base):
    __tablename__ = "review_items"
    # Q11：只由已定稿笔记的显式关联操作写入，不改变 SRS/掌握度。
    note_id: Mapped[str | None] = mapped_column(ForeignKey("ai_notes.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    __mapper_args__ = {"version_id_col": version}
    question_id: Mapped[str] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), unique=True
    )
    document_id: Mapped[str | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    wrong_count: Mapped[int] = mapped_column(Integer, default=1)
    consecutive_correct: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_review_date: Mapped[date | None] = mapped_column(Date)
    reviews_today: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    interval_days: Mapped[float] = mapped_column(Float, default=1)
    ease: Mapped[float] = mapped_column(Float, default=2.5)
    due_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="learning")


class ReviewHistory(Identity, Owned, Created, Base):
    __tablename__ = "review_history"
    review_item_id: Mapped[str] = mapped_column(
        ForeignKey("review_items.id", ondelete="CASCADE"), index=True)
    answer: Mapped[str] = mapped_column(Text)
    correct: Mapped[bool] = mapped_column(Boolean)
    quality: Mapped[int | None] = mapped_column(Integer)
    interval_days: Mapped[float] = mapped_column(Float)
    due_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20))


class Card(Identity, Owned, Created, Base):
    __tablename__ = "cards"
    front: Mapped[str] = mapped_column(Text)
    back: Mapped[str] = mapped_column(Text)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    source_document_id: Mapped[str | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    source_quote: Mapped[str | None] = mapped_column(Text)


class UserWord(Identity, Owned, Created, Base):
    __tablename__ = "user_words"
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    __mapper_args__ = {"version_id_col": version}
    __table_args__ = (UniqueConstraint("user_id", "word"),)
    word: Mapped[str] = mapped_column(String(100), index=True)
    status: Mapped[str] = mapped_column(String(20), default="new")
    interval_days: Mapped[float] = mapped_column(Float, default=0)
    ease: Mapped[float] = mapped_column(Float, default=2.5)
    due_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now(), index=True)
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, default=0)
    wrong_count: Mapped[int] = mapped_column(Integer, default=0)
    mastery: Mapped[float] = mapped_column(Float, default=50.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now(), onupdate=lambda: now())
    phonetic_uk: Mapped[str] = mapped_column(String(200), default="")
    phonetic_us: Mapped[str] = mapped_column(String(200), default="")
    examples: Mapped[list] = mapped_column(JSON, default=list)


class WordExampleCache(Base):
    """按用户、单词缓存的 LLM 例句；不因生成自动加入生词本。"""

    __tablename__ = "word_example_cache"
    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    word: Mapped[str] = mapped_column(String(100), primary_key=True)
    examples: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now(), onupdate=lambda: now())


class WordReview(Identity, Owned, Created, Base):
    __tablename__ = "word_reviews"
    word: Mapped[str] = mapped_column(String(100), index=True)
    result: Mapped[str] = mapped_column(String(20))
    interval_days: Mapped[float] = mapped_column(Float, default=0)


class MistakeState(Identity, Owned, Created, Base):
    """错题三态：待验证 / 已订正 / 已复做对。

    独立于 review_items.status（复习调度状态）与 questions，避免把调度状态
    误当作答证据；原始作答快照与转态审计分开保存，历史不被覆盖。
    """

    __tablename__ = "mistake_states"
    __table_args__ = (
        UniqueConstraint("user_id", "item_key", name="uq_mistake_states_user_item"),
        CheckConstraint("status IN ('pending', 'corrected', 'redo_passed')"),
        CheckConstraint("cycle >= 1"),
        Index("ix_mistake_states_user_status_redo", "user_id", "status", "redo_at"),
        Index("ix_mistake_states_user_question", "user_id", "question_id"),
    )
    # `question:{question_id}` 或 `block:{block_id}:{question_key}`；不按题干模糊合并。
    item_key: Mapped[str] = mapped_column(String(200))
    question_id: Mapped[str | None] = mapped_column(
        ForeignKey("questions.id", ondelete="SET NULL"))
    block_id: Mapped[str | None] = mapped_column(
        ForeignKey("lecture_blocks.id", ondelete="SET NULL"))
    question_key: Mapped[str | None] = mapped_column(String(200))
    subject_id: Mapped[str | None] = mapped_column(
        ForeignKey("subjects.id", ondelete="SET NULL"), index=True)
    point_ids: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    cause: Mapped[str | None] = mapped_column(Text)
    error_tag: Mapped[str | None] = mapped_column(String(20))
    fix: Mapped[str | None] = mapped_column(Text)
    cycle: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # 手写乐观锁：冲突时由服务端回 409，不依赖 SQLAlchemy 的隐式版本异常。
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    origin_ref: Mapped[dict | None] = mapped_column(JSON)
    last_wrong_ref: Mapped[dict | None] = mapped_column(JSON)
    corrected_at: Mapped[datetime | None] = mapped_column(DateTime)
    redo_at: Mapped[datetime | None] = mapped_column(DateTime)
    redone_at: Mapped[datetime | None] = mapped_column(DateTime)
    redo_evidence_id: Mapped[str | None] = mapped_column(
        ForeignKey("knowledge_evidence.id", ondelete="SET NULL"))
    calibration_reason: Mapped[str | None] = mapped_column(Text)
    origin_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now(), onupdate=lambda: now())

