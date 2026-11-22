"""ingest: SQLAlchemy models; declarations preserved from models.py."""

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, Created, Identity, Owned
from .domain_assets import Document

__all__ = ['Chapter']

Document.wisdom_source_revision = mapped_column(
    Integer, default=0, server_default="0", nullable=False
)


class Chapter(Identity, Owned, Created, Base):
    __tablename__ = "chapters"
    subject_id: Mapped[str] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    order_index: Mapped[int] = mapped_column(Integer, default=0)

