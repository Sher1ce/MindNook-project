"""Prepare scoped course excerpts and verify exact, attributable model citations."""

import json
import re
from html import escape
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import select

from ...models import Chunk, Document
from ...models.curation_models import active_chunk
from ...schemas.teaching import GeneratedCourseLesson
from ..materials.documents import is_answer_document
from ..materials.retrieval import retrieve

EVIDENCE_BYTES = 4800
MAX_EXCERPTS = 12


def course_evidence(db, user_id, document_ids, query):
    options = {"user_id": user_id, "strict_document_scope": True, "safe_chunks_only": True,
               "include_answer_keys": False, "cloud_allowed": False, "k": MAX_EXCERPTS}
    hits = retrieve(db, query, document_ids, **options)
    if not hits and query.strip():
        hits = retrieve(db, "", document_ids, **options)
    sources = []
    used_hits = []
    for hit in hits:
        chunk = hit.chunk
        if not chunk.locator or not chunk.text.strip():
            continue
        excerpt = {"source_id": len(sources) + 1, "document_id": chunk.document_id, "chunk_id": chunk.id,
                   "document_title": hit.document_title[:160], "locator": chunk.locator[:120],
                   "text": chunk.text.strip().encode("utf-8")[:580].decode("utf-8", errors="ignore")}
        if len(json.dumps([*sources, excerpt], ensure_ascii=False).encode("utf-8")) > EVIDENCE_BYTES:
            break
        sources.append(excerpt)
        used_hits.append(hit)
    if not sources:
        raise HTTPException(422, "所选资料没有可引用的正文，请补充资料后重试")
    return used_hits, sources


def checked_citations(citations, sources, *, permitted=None):
    if not isinstance(citations, list) or not 1 <= len(citations) <= 3:
        raise ValueError("每节课必须引用一到三条资料证据")
    available = {item["source_id"]: item for item in sources}
    checked = []
    seen = set()
    for item in citations:
        if not isinstance(item, dict):
            raise ValueError("证据格式错误")
        source_id, quote = item.get("source_id"), item.get("quote")
        if type(source_id) is not int or source_id not in available:
            raise ValueError("引用编号不在提供的资料范围内")
        source = available[source_id]
        if not isinstance(quote, str):
            raise ValueError("引用必须包含原文")
        quote = " ".join(quote.split())
        excerpt = " ".join(source["text"].split())
        if not min(12, len(excerpt)) <= len(quote) <= 200 or quote not in excerpt:
            raise ValueError("引用与提供的原文不一致")
        if (source_id, quote) in seen:
            raise ValueError("同一条资料引用不能重复")
        seen.add((source_id, quote))
        checked.append({key: value for key, value in source.items() if key != "text"} | {"quote": quote})
    if permitted is not None and permitted.isdisjoint(item["source_id"] for item in checked):
        raise ValueError("讲义引用与该课时的大纲证据不一致")
    return checked


def cited_lesson(content: str, citations: list[dict]) -> str:
    content = content.strip()
    if len(content) < 40:
        raise ValueError("讲义正文不完整")
    ids = {item["source_id"] for item in citations}
    if any(int(value) not in ids for value in re.findall(r"\[L(\d{1,8})\]", content)):
        raise ValueError("讲义包含未校验的资料编号")
    labels = "\n".join(f'> [L{item["source_id"]}] {" ".join(item["document_title"].split())} · '
                       f'{" ".join(item["locator"].split())}' for item in citations)
    return f"{content}\n\n{labels}"


def _plain_markdown(value: str) -> str:
    """Render imported text as text, including brackets, math and raw HTML."""
    return re.sub(r"([\\`*_{}\[\]#!|$~])", r"\\\1", escape(value, quote=False))


def grounded_reading_draft(hits, sources, goal, title, subject_name, count):
    """Build an explicitly incomplete study plan from unique, scoped excerpts."""
    chunks = {hit.chunk.id: hit.chunk for hit in hits}
    by_document: dict[str, list[dict]] = {}
    seen = set()
    for source in sources:
        excerpt = " ".join(source["text"].split())
        if len(excerpt) < 60 or excerpt in seen:
            continue
        seen.add(excerpt)
        by_document.setdefault(source["document_id"], []).append(source)
    if not by_document:
        raise HTTPException(422, "已找到资料，但正文片段太短，无法生成可用讲义或阅读稿。")

    # Start with one excerpt per document, then add the next excerpt in each.
    chosen = []
    for index in range(max((len(group) for group in by_document.values()), default=0)):
        chosen.extend(group[index] for group in by_document.values() if index < len(group))
        if len(chosen) >= count:
            break
    chosen = sorted(chosen[:count], key=lambda source: (
        list(by_document).index(source["document_id"]), chunks[source["chunk_id"]].ordinal,
    ))

    course_title = title or subject_name or goal[:160] or sources[0]["document_title"]
    description = "已按所选资料整理阅读草稿，完整讲义待生成。每节都附有原文摘录和位置。"
    items, evidence = [], []
    for index, source in enumerate(chosen, 1):
        chunk = chunks[source["chunk_id"]]
        heading = " ".join((chunk.heading or source["document_title"]).split())[:100]
        lesson_title = f"资料研读 {index}｜{heading}"
        quote = " ".join(source["text"].split())
        citations = checked_citations(
            [{"source_id": source["source_id"], "quote": quote[:120]}], sources,
        )
        objectives = ["用自己的话复述原文中的一个观点", "回到资料核对该观点的依据"]
        body = (
            f"# {_plain_markdown(lesson_title)}\n\n"
            "资料阅读草稿，完整讲义待补全。\n\n"
            f"## 原文摘录\n> {_plain_markdown(quote)}\n\n"
            "## 阅读任务\n"
            "读完后，用一句话复述这段资料在讨论什么。回到原文，找到支持你判断的句子，"
            "再记下一个需要继续查证的问题。"
        )
        items.append(GeneratedCourseLesson(order_index=index, title=lesson_title,
            objectives=objectives, content_md=cited_lesson(body, citations), evidence=citations))
        evidence.append(citations)
    return SimpleNamespace(title=course_title, description=description, lessons=items), items, evidence


def validate_sources(db, document_ids, hits, user_id) -> None:
    """Detect updates, retirement and scope changes just before persisting generated work."""
    documents = {doc.id: doc for doc in db.scalars(select(Document).where(
        Document.id.in_(document_ids), Document.user_id == user_id, Document.status == "ready",
        Document.superseded_by.is_(None),
    ).execution_options(populate_existing=True))}
    expected = {(hit.chunk.id, hit.chunk.document_id, hit.chunk.text, hit.chunk.heading, hit.chunk.locator)
                for hit in hits}
    actual = set(db.execute(select(
        Chunk.id, Chunk.document_id, Chunk.text, Chunk.heading, Chunk.locator,
    ).where(active_chunk(), Chunk.id.in_([hit.chunk.id for hit in hits]), Chunk.user_id == user_id,
            Chunk.document_id.in_(document_ids))))
    if (documents.keys() != set(document_ids) or actual != expected
            or any(documents[hit.chunk.document_id].title != hit.document_title
                   or is_answer_document(documents[hit.chunk.document_id], metadata_only=True) for hit in hits)):
        raise HTTPException(409, "课程资料在生成期间发生变化，请重新生成")
