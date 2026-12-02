"""资域：资料正文级搜索（FTS5 优先，无索引或 FTS 无命中时 LIKE 降级）。

供 `GET /api/documents/search` 使用：按正文片段命中把资料聚合成
`[{document_id, title, subject, snippets[{text, locator}], score, engine}]`。
* 用户范围由调用方显式传入（owned 校验在路由层完成）；
* `engine="fts"` 表示命中来自 chunks FTS5（含中文三字片段召回），score 为 RRF 融合分；
* `engine="like"` 表示 FTS 表缺失、查询过短或 FTS 无命中时的降级，score 为命中片段数；
* 只读：不写 FTS 索引、不落库；退休片段与未就绪资料不进入结果。
"""
from __future__ import annotations

import logging
import re

from sqlalchemy import and_, or_, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ...models.curation_models import active_chunk
from ...models import Chunk, Document, Subject
from .retrieval import retrieve
from .search import contains_text

logger = logging.getLogger(__name__)

SNIPPET_CHARS = 300
TITLE_CHARS = 200
LOCATOR_CHARS = 160
MAX_SNIPPETS = 3
FTS_MIN_QUERY = 3
LIKE_SCORE = 1.0


def _clip(value, limit: int) -> str:
    text = "" if value is None else str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def fts_ready(db: Session) -> bool:
    try:
        return db.scalar(text(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='chunk_fts'"
        )) is not None
    except SQLAlchemyError:
        return False


def _document_meta(db: Session, user_id: str, document_ids: set[str]):
    if not document_ids:
        return {}
    rows = db.execute(
        select(Document.id, Document.title, Subject.name)
        .outerjoin(Subject, and_(Subject.id == Document.subject_id,
                                 Subject.user_id == user_id))
        .where(Document.user_id == user_id, Document.id.in_(document_ids))
    )
    return {document_id: (title, subject_name)
            for document_id, title, subject_name in rows}


def _group(rows: list[dict], limit: int, engine: str) -> list[dict]:
    grouped: dict[str, dict] = {}
    order: list[str] = []
    for row in rows:
        document_id = row["document_id"]
        item = grouped.get(document_id)
        if item is None:
            item = {
                "document_id": document_id,
                "title": _clip(row["title"], TITLE_CHARS),
                "subject": row["subject"],
                "snippets": [],
                "score": 0.0,
                "engine": engine,
                "_chunks": set(),
            }
            grouped[document_id] = item
            order.append(document_id)
        item["score"] = round(item["score"] + float(row["score"]), 6)
        if row["chunk_id"] not in item["_chunks"] and len(item["snippets"]) < MAX_SNIPPETS:
            item["_chunks"].add(row["chunk_id"])
            item["snippets"].append({
                "text": _clip(row["text"], SNIPPET_CHARS),
                "locator": None if row["locator"] is None
                else _clip(row["locator"], LOCATOR_CHARS),
            })
    items = [grouped[document_id] for document_id in order]
    for item in items:
        item.pop("_chunks", None)
    if engine == "fts":
        items.sort(key=lambda item: (-item["score"], item["document_id"]))
    return [item for item in items if item["snippets"]][:limit]


def _fts_rows(db: Session, user_id: str, query: str, subject_id: str | None,
              limit: int) -> list[dict]:
    hits = retrieve(db, query, k=min(max(limit * 4, 8), 60),
                    user_id=user_id, subject_id=subject_id)
    meta = _document_meta(db, user_id, {hit.chunk.document_id for hit in hits})
    rows = []
    for hit in hits:
        title, subject_name = meta.get(hit.chunk.document_id,
                                       (hit.document_title, None))
        rows.append({
            "chunk_id": hit.chunk.id,
            "document_id": hit.chunk.document_id,
            "text": hit.chunk.text,
            "locator": hit.chunk.locator,
            "title": title,
            "subject": subject_name,
            "score": hit.score,
        })
    return rows


def _like_rows(db: Session, user_id: str, query: str, subject_id: str | None,
               limit: int) -> list[dict]:
    statement = (
        select(Chunk, Document, Subject.name)
        .join(Document, Document.id == Chunk.document_id)
        .outerjoin(Subject, and_(Subject.id == Document.subject_id,
                                 Subject.user_id == user_id))
        .where(Chunk.user_id == user_id, Document.user_id == user_id,
               Document.status == "ready", active_chunk())
    )
    if subject_id is not None:
        statement = statement.where(Document.subject_id == subject_id)
    statement = statement.where(or_(contains_text(Chunk.text, query),
                                    contains_text(Chunk.heading, query))
                                ).order_by(Document.created_at.desc(), Chunk.ordinal,
                                           Chunk.id).limit(min(max(limit * 4, 8), 80))
    rows = []
    for chunk, document, subject_name in db.execute(statement):
        rows.append({
            "chunk_id": chunk.id,
            "document_id": chunk.document_id,
            "text": chunk.text,
            "locator": chunk.locator,
            "title": document.title,
            "subject": subject_name,
            "score": LIKE_SCORE,
        })
    return rows


def search_content(db: Session, user_id: str, query: str,
                   subject_id: str | None = None, limit: int = 10) -> list[dict]:
    """正文级搜索入口；空查询由路由层拒绝，这里只做范围/降级。"""
    query = (query or "").strip()
    if not query:
        return []
    cleaned = " ".join(re.findall(r"[^\W_]+", query, flags=re.UNICODE))
    if fts_ready(db) and len(cleaned) >= FTS_MIN_QUERY:
        try:
            rows = _fts_rows(db, user_id, query, subject_id, limit)
        except SQLAlchemyError:
            logger.warning("正文搜索 FTS 读取失败，降级 LIKE")
            rows = []
        if rows:
            items = _group(rows, limit, "fts")
            if items:
                return items
    try:
        return _group(_like_rows(db, user_id, query, subject_id, limit),
                      limit, "like")
    except SQLAlchemyError:
        logger.warning("正文搜索 LIKE 降级失败", exc_info=True)
        return []
