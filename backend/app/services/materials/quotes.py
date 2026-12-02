"""今日名言的确定性挑选、偏好与收藏。

挑选算法对 (user_id, 本地日期, 类别) 做 SHA-256 后取模，因此同一用户在同一天
同一类别下始终得到同一条；日期来自北京时间的自然日，跨天自动更换候选池索引。
"""

from datetime import datetime, timedelta
import hashlib
from types import SimpleNamespace

from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from ...data.quotes_seed import QUOTES
from ...models import DailyQuote, QuoteFavorite, QuotePreference, now

CATEGORIES = ("inspiration", "reflection")
ALL = "all"
DEFAULT_CATEGORY = ALL
DEFAULT_ENABLED = True


def quote_id(text: str) -> str:
    """由原文派生稳定 ID，方便不同数据库中的语料保持一致。"""
    return "dq-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


def today_date(timestamp: datetime | None = None) -> str:
    # 与今日任务一致，按北京时间划分自然日。
    timestamp = timestamp or now()
    return (timestamp + timedelta(hours=8)).date().isoformat()


def read_preferences(session: Session, user_id: str):
    """读取偏好；未保存时返回默认值且不写库。"""
    record = session.get(QuotePreference, user_id)
    if record is None:
        return SimpleNamespace(quote_categories=DEFAULT_CATEGORY, quote_enabled=DEFAULT_ENABLED)
    category = record.quote_categories if record.quote_categories in (*CATEGORIES, ALL) else DEFAULT_CATEGORY
    return SimpleNamespace(quote_categories=category, quote_enabled=bool(record.quote_enabled))


def resolve_category(requested: str | None, preferences) -> str:
    if requested is not None:
        return requested
    return preferences.quote_categories


def stable_index(user_id: str, day: str, category: str, size: int) -> int:
    if size <= 0:
        raise ValueError("候选池不能为空")
    digest = hashlib.sha256(f"{user_id}|{day}|{category}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % size


def pick_quote(session: Session, user_id: str, day: str, category: str) -> DailyQuote | None:
    statement = select(DailyQuote).where(DailyQuote.active.is_(True))
    if category != ALL:
        statement = statement.where(DailyQuote.category == category)
    # ID 确定且唯一，排序保证不同进程得到同一候选顺序。
    quotes = list(session.scalars(statement.order_by(DailyQuote.id)))
    if not quotes:
        return None
    return quotes[stable_index(user_id, day, category, len(quotes))]


def active_quote(session: Session, identifier: str) -> DailyQuote | None:
    quote = session.get(DailyQuote, identifier)
    return quote if quote is not None and quote.active else None


def is_favorite(session: Session, user_id: str, quote_id: str) -> bool:
    return session.get(QuoteFavorite, (user_id, quote_id)) is not None


def add_favorite(session: Session, user_id: str, quote_id: str) -> None:
    """幂等收藏：并发或重复收藏都只保留一行。"""
    session.execute(insert(QuoteFavorite).values(
        user_id=user_id, quote_id=quote_id,
    ).on_conflict_do_nothing())
    session.commit()


def remove_favorite(session: Session, user_id: str, quote_id: str) -> None:
    session.execute(delete(QuoteFavorite).where(
        QuoteFavorite.user_id == user_id, QuoteFavorite.quote_id == quote_id,
    ))
    session.commit()


def favorites(session: Session, user_id: str) -> list[DailyQuote]:
    return list(session.scalars(
        select(DailyQuote).join(QuoteFavorite, QuoteFavorite.quote_id == DailyQuote.id).where(
            QuoteFavorite.user_id == user_id, DailyQuote.active.is_(True),
        ).order_by(QuoteFavorite.created_at.desc(), DailyQuote.id)
    ))


def seed_quotes(session: Session) -> int:
    """按 text 幂等写入内置语料，返回本次新增条数。

    单条 INSERT ... ON CONFLICT(text) DO NOTHING 批量提交；重复启动或并发启动
    都不会产生重复行，也不覆盖已有收藏。
    """
    rows = [
        {
            "id": quote_id(item["text"]), "text": item["text"], "author": item["author"],
            "source": item["source"], "category": item["category"], "tags": item.get("tags"),
        }
        for item in QUOTES
    ]
    result = session.execute(
        insert(DailyQuote).values(rows).on_conflict_do_nothing(index_elements=["text"])
    )
    session.commit()
    return max(result.rowcount or 0, 0)
