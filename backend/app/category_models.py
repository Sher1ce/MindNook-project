"""资域：分类树与可逆迁移快照；旧学科/章节身份保持不变。"""
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Created, Identity, Owned, now


class Category(Identity, Owned, Created, Base):
    __tablename__ = "categories"
    __table_args__ = (
        Index("ix_categories_user_parent_sort", "user_id", "parent_id", "sort"),
        Index("uq_categories_sibling", "user_id", "parent_id", "name", unique=True),
        Index("uq_categories_root", "user_id", "name", unique=True,
              sqlite_where=text("parent_id IS NULL")),
    )
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(200))
    sort: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class CategoryMigration(Identity, Owned, Created, Base):
    __tablename__ = "category_migrations"
    __table_args__ = (UniqueConstraint("user_id", "proposal_hash"),)
    proposal_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="applied")
    snapshot: Mapped[dict] = mapped_column(JSON)
