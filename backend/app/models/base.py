"""shared: SQLAlchemy models; declarations preserved from models.py."""

import threading
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from sqlalchemy import DateTime, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from ..services.platform.auth_context import current_user_id

__all__ = ['now', 'new_id', 'Base', 'Identity', 'Owned', 'Created']


_clock_lock = threading.Lock()


_last_timestamp = datetime.min


def now() -> datetime:
    # 数据库统一存储 UTC 无时区时间，序列化时附加 UTC 标记。
    # Windows 上 datetime.now() 只有约 15.6ms 精度，同一批写入可能落在同一时刻，
    # 导致“最近一次作答/事件”按 id 随机排序；这里保证进程内严格递增。
    global _last_timestamp
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    with _clock_lock:
        if stamp <= _last_timestamp:
            stamp = _last_timestamp + timedelta(microseconds=1)
        _last_timestamp = stamp
    return stamp


def new_id() -> str:
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class Identity:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)


class Owned:
    user_id: Mapped[str] = mapped_column(
        String(100), default=lambda: current_user_id(allow_default=True), index=True
    )


class Created:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())

