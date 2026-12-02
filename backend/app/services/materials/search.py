"""Literal, Unicode-aware matching shared by global search and event filters."""
from sqlalchemy import String, cast, func, select

from ...models import LearningEvent


def contains_text(column, query: str):
    return func.casefold(column).contains(query.casefold(), autoescape=True)


def event_detail_match(query: str):
    # JSON is stored with escaped Unicode in older databases. Search decoded leaf
    # values so Chinese notes and nested summaries work with either encoding.
    values = func.json_tree(LearningEvent.detail).table_valued("atom", joins_implicitly=True)
    return select(1).select_from(values).where(
        contains_text(cast(values.c.atom, String), query),
    ).correlate(LearningEvent).exists()


def detail_text(value) -> str:
    if isinstance(value, dict):
        return " · ".join(detail_text(item) for item in value.values())
    if isinstance(value, list):
        return " · ".join(detail_text(item) for item in value)
    return "" if value is None else str(value)


def snippet(text: str, query: str, length: int = 160) -> str:
    position = text.casefold().find(query.casefold())
    start = max(0, position - 40)
    end = start + length
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")
