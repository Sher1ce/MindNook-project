"""ingest: SQLAlchemy models; declarations preserved from models.py."""

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base, Created, Identity, Owned

__all__ = ['Chapter']


class Chapter(Identity, Owned, Created, Base):
    __tablename__ = "chapters"
    subject_id: Mapped[str] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    order_index: Mapped[int] = mapped_column(Integer, default=0)

