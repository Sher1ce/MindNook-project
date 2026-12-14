"""Prepare scoped course excerpts and verify exact, attributable model citations."""

import json
import re
import unicodedata
from dataclasses import dataclass, field
from hashlib import sha256
from html import escape
from types import SimpleNamespace

import numpy as np
from fastapi import HTTPException
from sqlalchemy import select

from ...models import Chapter, Chunk, Document
from ...models.curation_models import active_chunk
from ...schemas.teaching import GeneratedCourseLesson
from ..materials.documents import is_answer_document
from ..materials.retrieval import (
    Hit, _is_safe_chunk, adjacent_course_chunks, retrieve, retrieve_many, scoped_course_chunks,
)
from .course_selection import balanced_topics, planning_view

EVIDENCE_BYTES = 4800
MAX_EXCERPTS = 12
RICH_EVIDENCE_BYTES = 6200
RICH_EXCERPT_BYTES = 620
_FRONT_MATTER = re.compile(
    r"(?:(?:课程)?封\s*面|扉\s*页|版权页|(?:课程)?目\s*录|table\s+of\s+contents|contents|title\s+page|cover(?:\s+page)?)",
    re.I,
)
_COVER_METADATA = re.compile(
    r"(?m)^\s*(?:课程名称|授课教师|主讲教师|讲师|汇报人|指导老师|学院|班级|学号|日期)\s*[:：]",
)
_INTRO = re.compile(
    r"^(?:课程)?(?:导言|绪论|前言|导读|序言|课程介绍|课程简介|导论|概述|introduction|overview|preface)"
    r"(?=$|[\s:：—与及（(._-])",
    re.I,
)
_SUBSTANTIVE = re.compile(
    r"定义|是指|意味着|等于|满足|条件|反例|推导|计算|步骤|输出|语法|\b(?:defined|when|input|output|returns?)\b|[=→]",
    re.I,
)
_ADMINISTRATION = re.compile(
    r"课程安排|授课安排|学时安排|考勤|学分|教学计划|课程大纲|考核方式|联系我们|课件下载|讲师|教材选用|作业提交"
    r"|office hours|course schedule|grading policy",
    re.I,
)
_EXAMPLE = re.compile(r"(?:反例|示例|实例|例题|案例|演示|\bexample\b|\bcounterexample\b)", re.I)
_PRACTICE = re.compile(r"(?:习题|练习|自测|实训|\bexercise\b|\bpractice\b)", re.I)
_MD_HEADING = re.compile(r"(?m)^[ \t]*#{1,6}[ \t]+(?P<title>[^\n]+)\n?")
_HEADING_DECORATION = re.compile(
    r"^(?:第[一二三四五六七八九十百千万零〇\d]+[章节篇]|[\d.]+[、.\s]+)\s*|"
    r"(?:[·：:—\s]*(?:上篇|下篇|上册|下册|续篇|续讲|续|进阶|基础|第[一二三四五六七八九十\d]+部分))$",
)
_SCOPE_OPTIONS = {"strict_document_scope": True, "safe_chunks_only": True,
                  "include_answer_keys": False, "cloud_allowed": False}


def teaching_terms(text: str) -> set[str]:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    terms = set(re.findall(r"[a-z][a-z0-9_]{1,}", normalized))
    for run in re.findall(r"[\u3400-\u9fff]+", normalized):
        terms.update(run[index:index + 2] for index in range(len(run) - 1))
    return terms


def _plain_heading(text: str) -> str:
    return _HEADING_DECORATION.sub("", text.strip(" #：:。—-")).strip().casefold()


@dataclass
class TeachingExcerpt:
    hit: Hit
    heading: str
    role: str
    text: str


@dataclass
class TeachingTopic:
    id: int
    title: str
    excerpts: list[TeachingExcerpt] = field(default_factory=list)
    terms: set[str] = field(default_factory=set)
    vector: np.ndarray | None = field(default=None, repr=False, compare=False)


def teaching_excerpts(hit: Hit) -> list[TeachingExcerpt]:
    """Separate material roles while preserving contiguous text and the original locator."""
    chunk = hit.chunk
    if not chunk.locator or not chunk.text.strip():
        return []
    heading = chunk.heading or hit.document_title
    parts = []
    position = 0
    for match in _MD_HEADING.finditer(chunk.text):
        if chunk.text[position:match.start()].strip():
            parts.append((heading, chunk.text[position:match.start()]))
        heading, position = match["title"], match.start()
    parts.append((heading, chunk.text[position:]))
    excerpts = []
    for heading, raw in parts:
        value = raw.strip()
        label = _plain_heading(heading)
        first_line = _plain_heading(value.splitlines()[0]) if value else ""
        prose = _MD_HEADING.sub("", value).strip()
        if not prose or any(_FRONT_MATTER.fullmatch(name) for name in (label, first_line)):
            continue
        if len(_COVER_METADATA.findall(value)) >= 2 and not _SUBSTANTIVE.search(prose):
            continue
        technical = " ".join(line for line in re.split(r"[。！？\n]", prose) if not _ADMINISTRATION.search(line))
        if _INTRO.search(label) and len(_SUBSTANTIVE.findall(technical)) < 2:
            role = "introduction"
        elif _PRACTICE.search(label):
            role = "practice"
        elif _EXAMPLE.search(label):
            role = "example"
        elif len(" ".join(prose.split())) >= 55:
            role = "concept"
        else:
            role = "context"
        excerpts.append(TeachingExcerpt(hit, heading, role, value))
    return excerpts


def _similar(left: set[str], right: set[str]) -> float:
    return len(left & right) / max(1, len(left | right))


def _excerpt_key(text: str) -> str:
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", _MD_HEADING.sub("", text)).casefold())


def _local_vector(encoded: bytes | None) -> np.ndarray | None:
    if not encoded or len(encoded) % 4:
        return None
    vector = np.frombuffer(encoded, dtype=np.float32)
    norm = np.linalg.norm(vector)
    return vector / norm if np.isfinite(norm) and norm > 0 else None


def _related_topic(topic: TeachingTopic, heading: str, terms: set[str], vector, document_id: str) -> bool:
    overlap = _similar(topic.terms, terms)
    if overlap >= .30 or (_similar(teaching_terms(topic.title), teaching_terms(heading)) >= .34 and overlap >= .12):
        return True
    return (vector is not None and topic.vector is not None and vector.shape == topic.vector.shape
            and topic.excerpts[0].hit.chunk.document_id != document_id
            and float(vector @ topic.vector) >= .86)


def course_topics(db, user_id: str, document_ids: list[str], query: str, *,
                  rank: bool = True, diversify: bool = False, topic_limit: int = 12
                  ) -> tuple[list[TeachingTopic], list[str]]:
    ranked = retrieve(db, query, document_ids, user_id=user_id, k=36, **_SCOPE_OPTIONS) if query and rank else []
    scanned = scoped_course_chunks(db, user_id, document_ids)
    order = {doc_id: index for index, doc_id in enumerate(document_ids)}
    hits = sorted({hit.chunk.id: hit for hit in (*ranked, *scanned)}.values(),
                  key=lambda hit: (order[hit.chunk.document_id], hit.chunk.ordinal))
    topics, intros = [], []
    seen = set()
    previous: dict[str, TeachingTopic] = {}
    for hit in hits:
        vector = _local_vector(hit.chunk.embedding)
        for excerpt in teaching_excerpts(hit):
            key = _excerpt_key(excerpt.text)
            if key in seen:
                continue
            seen.add(key)
            if excerpt.role == "introduction":
                if len(intros) < 2:
                    intros.append(" ".join(excerpt.text.split())[:150])
                continue
            scoped_previous = previous.get(hit.chunk.document_id)
            heading = _plain_heading(excerpt.heading)
            topic = next((item for item in topics if heading == _plain_heading(item.title)
                          and (not _INTRO.fullmatch(heading) or item is scoped_previous)), None)
            if diversify and excerpt.role == "concept":
                # Repeated slide/page headings alone do not establish a teaching topic.
                topic = None
                terms = teaching_terms(_MD_HEADING.sub("", excerpt.text)[:480])
            else:
                terms = teaching_terms(excerpt.heading + "\n" + excerpt.text[:480])
            if topic is None and excerpt.role == "concept":
                topic = next((item for item in topics
                              if _related_topic(item, excerpt.heading, terms, vector, hit.chunk.document_id)), None)
            if topic is None and excerpt.role in {"example", "practice", "context"}:
                if scoped_previous is not None:
                    scoped_previous.excerpts.append(excerpt)
                continue
            if topic is None:
                topic = TeachingTopic(len(topics) + 1, excerpt.heading[:160], terms=terms, vector=vector)
                topics.append(topic)
            topic.excerpts.append(excerpt)
            previous[hit.chunk.document_id] = topic
    if not topics:
        raise HTTPException(422, "所选资料只有导览或缺少可学习的正文，请补充资料后重试")
    relevance = teaching_terms(query)
    if diversify:
        return balanced_topics(topics, relevance, limit=topic_limit), intros
    if len(topics) > 12:
        topics = sorted(sorted(topics, key=lambda item: len(item.terms & relevance), reverse=True)[:12],
                        key=lambda item: item.id)
    return topics, intros


def _source(excerpt: TeachingExcerpt, identifier: int, text: str) -> dict:
    chunk = excerpt.hit.chunk
    return {"source_id": identifier, "document_id": chunk.document_id, "chunk_id": chunk.id,
            "document_title": excerpt.hit.document_title[:160], "locator": chunk.locator[:120],
            "text": text}


def outline_sources(topics: list[TeachingTopic], *, compact=False, wide=False) -> tuple[list[dict], list[Hit]]:
    sources, hits = [], []
    document_numbers = {}
    excerpt_limit = 480 if wide else min(480, (3000 if compact else 3850) // max(1, len(topics)))
    for depth in range(2):
        ordered = topics
        if compact and depth:
            shown = {s["document_id"] for s in sources}
            ordered = sorted(topics, key=lambda t: len(t.excerpts) <= depth
                             or t.excerpts[depth].hit.chunk.document_id in shown)
        for topic in ordered:
            if depth >= len(topic.excerpts):
                continue
            excerpt = topic.excerpts[depth]
            if wide and depth and (excerpt.role != "concept" or
                                   excerpt.hit.chunk.document_id == topic.excerpts[0].hit.chunk.document_id):
                continue
            text = excerpt.text.encode()[:excerpt_limit].decode(errors="ignore")
            source = _source(excerpt, len(sources) + 1, text) | {
                "topic_id": topic.id, "heading": topic.title, "role": excerpt.role,
            }
            if compact or wide:
                # Internal IDs and locators stay on the server. Budget only the planning view.
                source["document_number"] = document_numbers.get(source["document_id"], len(document_numbers) + 1)
            if not wide:
                preview = [planning_view(s) for s in [*sources, source]] if compact else [*sources, source]
                if len(json.dumps(preview, ensure_ascii=False).encode()) > 5800:
                    continue
            sources.append(source)
            hits.append(excerpt.hit)
            if compact or wide:
                document_numbers[source["document_id"]] = source["document_number"]
    return sources, hits


def lesson_sources(db, user_id, document_ids, lessons, topics):
    """Re-query selected documents per objective and preserve safe adjacent chunks as separate citations."""
    by_topic = {topic.id: topic for topic in topics}
    queries = [" ".join([item.title, *item.objectives, item.assessment_focus, terms])[:600]
               for item in lessons for terms in ("定义 适用条件", "示例 输入 步骤 结果 反例")]
    results = retrieve_many(db, queries, document_ids, user_id=user_id, k=6, **_SCOPE_OPTIONS)
    collected, used_hits = [], []
    for index, lesson in enumerate(lessons):
        topic = by_topic[lesson.topic_id]
        terms = teaching_terms(" ".join([topic.title, lesson.title, lesson.assessment_focus]))
        known_ids = {item.hit.chunk.id for item in topic.excerpts}
        matched = {hit.chunk.id: hit for hits in results[2 * index:2 * index + 2] for hit in hits
                   if hit.chunk.id in known_ids or len(teaching_terms(
                       (hit.chunk.heading or "") + " " + hit.chunk.text[:450]) & terms) >= 2}
        chosen = [topic.excerpts[0]]
        for hits in reversed(results[2 * index:2 * index + 2]):
            for hit in hits:
                if hit.chunk.id in matched and hit.chunk.id != chosen[0].hit.chunk.id:
                    picked = next((item for item in teaching_excerpts(hit) if item.role not in ("introduction", "practice")), None)
                    if picked:
                        chosen.append(picked)
                        break
        # Prefer a second document for a cross-document explanation when ranking underrepresents it.
        chosen.extend(sorted(topic.excerpts[1:], key=lambda item: (
            item.hit.chunk.document_id == chosen[0].hit.chunk.document_id, item.role != "example"))[:2])
        centers = [excerpt.hit for excerpt in chosen[:4]]
        adjacent = adjacent_course_chunks(db, user_id, centers)
        ordered = []
        for excerpt in chosen:
            ordered.append(excerpt)
            ordered.extend(part for hit in adjacent.get(excerpt.hit.chunk.id, ())
                           for part in teaching_excerpts(hit) if part.role not in ("introduction", "practice"))
        sources, seen = [], set()
        for excerpt in ordered:
            key = _excerpt_key(excerpt.text)
            if not key or key in seen:
                continue
            seen.add(key)
            source = _source(excerpt, len(sources) + 1, excerpt.text.encode()[:1200].decode(errors="ignore"))
            if len(json.dumps([*sources, source], ensure_ascii=False).encode()) > 3900:
                continue
            sources.append(source)
            used_hits.append(excerpt.hit)
        collected.append(sources)
    return collected, used_hits


def _substantive_excerpt(hit: Hit) -> bool:
    chunk = hit.chunk
    text = " ".join(chunk.text.split())
    heading = " ".join((chunk.heading or "").split())
    if not chunk.locator or len(text) < 60 or text == heading:
        return False
    first_line = chunk.text.strip().splitlines()[0].strip()
    if any(_FRONT_MATTER.fullmatch(value.strip(" #：:。—-")) for value in (heading, first_line)):
        return False
    return not (chunk.ordinal <= 1 and len(text) < 240 and len(_COVER_METADATA.findall(chunk.text)) >= 2)


def _covered_hits(db, document_ids, query, options) -> list[Hit]:
    candidates: dict[str, list[Hit]] = {doc_id: [] for doc_id in document_ids}
    seen_text: set[str] = set()

    def add(hits):
        for hit in hits:
            if not _substantive_excerpt(hit):
                continue
            text = " ".join(hit.chunk.text.split())
            if text not in seen_text:
                seen_text.add(text)
                candidates[hit.chunk.document_id].append(hit)

    add(retrieve(db, query, document_ids, **(options | {"k": MAX_EXCERPTS * 2})))
    # Bound extra work even for large selections. Fill poorly covered documents
    # from their own scoped corpus, where the global ranking cannot crowd them out.
    desired = max(2, (MAX_EXCERPTS + len(candidates) - 1) // max(1, len(candidates)))
    underrepresented = (doc_id for doc_id, hits in candidates.items() if len(hits) < desired)
    for doc_id in list(underrepresented)[:MAX_EXCERPTS]:
        add(retrieve(db, "", [doc_id], **(options | {"k": min(18, desired * 3)})))

    ordered = []
    for index in range(max((len(hits) for hits in candidates.values()), default=0)):
        ordered.extend(hits[index] for hits in candidates.values() if index < len(hits))
        if len(ordered) >= MAX_EXCERPTS:
            break
    return ordered[:MAX_EXCERPTS]


def course_evidence(db, user_id, document_ids, query, *, richer_coverage=False):
    options = {"user_id": user_id, "strict_document_scope": True, "safe_chunks_only": True,
               "include_answer_keys": False, "cloud_allowed": False, "k": MAX_EXCERPTS}
    if richer_coverage:
        hits = _covered_hits(db, document_ids, query, options)
        byte_budget, excerpt_limit = RICH_EVIDENCE_BYTES, RICH_EXCERPT_BYTES
    else:
        hits = retrieve(db, query, document_ids, **options)
        if not hits and query.strip():
            hits = retrieve(db, "", document_ids, **options)
        byte_budget, excerpt_limit = EVIDENCE_BYTES, 580
    sources = []
    used_hits = []
    for hit in hits:
        chunk = hit.chunk
        if not chunk.locator or not chunk.text.strip():
            continue
        excerpt = {"source_id": len(sources) + 1, "document_id": chunk.document_id, "chunk_id": chunk.id,
                   "document_title": hit.document_title[:160], "locator": chunk.locator[:120],
                   "text": chunk.text.strip().encode("utf-8")[:excerpt_limit].decode("utf-8", errors="ignore")}
        if len(json.dumps([*sources, excerpt], ensure_ascii=False).encode("utf-8")) > byte_budget:
            break
        sources.append(excerpt)
        used_hits.append(hit)
    if not sources:
        raise HTTPException(422, "所选资料没有可引用的正文，请补充资料后重试")
    return used_hits, sources


def _quote_matches_excerpt(quote: str, excerpt: str) -> bool:
    if quote in excerpt:
        return True

    def _strip(s: str) -> str:
        return re.sub(r"[\s`*_#>\-—·•,:;!?()（）【】《》“”\"'。，、：；！？]+", "", s).casefold()

    nq, ne = _strip(quote), _strip(excerpt)
    if len(nq) >= 10 and nq in ne:
        return True
    if len(nq) >= 12 and len(ne) >= 12:
        grams = [nq[i:i + 2] for i in range(len(nq) - 1)]
        hits = sum(1 for g in grams if g in ne)
        return hits / len(grams) >= 0.75
    return False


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
        if not min(12, len(excerpt)) <= len(quote) <= 200 or not _quote_matches_excerpt(quote, excerpt):
            raise ValueError("引用与提供的原文不一致")
        if (source_id, quote) in seen:
            raise ValueError("同一条资料引用不能重复")
        seen.add((source_id, quote))
        checked.append({key: value for key, value in source.items() if key != "text"} | {"quote": quote})
    if permitted is not None and permitted.isdisjoint(item["source_id"] for item in checked):
        raise ValueError("讲义引用与该课时的大纲证据不一致")
    return checked


def cited_lesson(content: str, citations: list[dict], *, escape_labels: bool = False) -> str:
    content = content.strip()
    if len(content) < 40:
        raise ValueError("讲义正文不完整")
    ids = {item["source_id"] for item in citations}
    if any(int(value) not in ids for value in re.findall(r"\[L(\d{1,8})\]", content)):
        raise ValueError("讲义包含未校验的资料编号")
    labels = {}
    for item in citations:
        title = " ".join(item["document_title"].split())
        locator = " ".join(item["locator"].split())
        if escape_labels:
            title, locator = _plain_markdown(title), _plain_markdown(locator)
        labels[f'> [L{item["source_id"]}] {title} · {locator}'] = None
    labels = "\n".join(labels)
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


V4_SOURCE_LIMIT = 24


def _v4_locked_answers(document):
    labels = (document.doc_role or "", *(document.tags or ()))
    return any(label.strip().casefold() == "answer_key_locked" for label in labels)


def v4_documents(db, user_id, document_ids, chapter_ids=(), subject_id=None, *, expand_chapters=False):
    if chapter_ids:
        chapters = select(Chapter.id).where(Chapter.id.in_(chapter_ids), Chapter.user_id == user_id)
        if subject_id:
            chapters = chapters.where(Chapter.subject_id == subject_id)
        if set(db.scalars(chapters)) != set(chapter_ids):
            raise HTTPException(404, "未找到指定章节")
    if not document_ids and not (chapter_ids and expand_chapters):
        return []
    query = select(Document).where(Document.user_id == user_id)
    if document_ids:
        query = query.where(Document.id.in_(document_ids))
    else:
        query = query.where(Document.status == "ready", Document.superseded_by.is_(None))
    if chapter_ids:
        query = query.where(Document.chapter_id.in_(chapter_ids))
    rows = list(db.scalars(query.order_by(Document.created_at, Document.id).limit(V4_SOURCE_LIMIT + 1)
                           .execution_options(populate_existing=True)))
    if len(rows) > V4_SOURCE_LIMIT:
        raise HTTPException(422, f"最多可选择 {V4_SOURCE_LIMIT} 份教学资料")
    by_id = {row.id: row for row in rows}
    if document_ids and (set(by_id) != set(document_ids) or any(_v4_locked_answers(row) for row in rows)):
        raise HTTPException(404, "未找到指定资料")
    eligible = [row for row in rows if row.status == "ready" and row.superseded_by is None
                and not (_v4_locked_answers(row) or is_answer_document(row, metadata_only=True))]
    if not eligible or (document_ids and len(eligible) != len(document_ids)):
        raise HTTPException(422, "请选择已入库的教学资料，答案资料不能用于备课")
    return [by_id[identifier] for identifier in document_ids] if document_ids else eligible


def v4_scope_version(documents):
    return [[row.id, row.chapter_id, row.title, row.updated_at.isoformat() if row.updated_at else None]
            for row in documents]


def _v4_active_hits(db, user_id, documents, identifiers):
    by_doc = {doc.id: doc for doc in documents}
    if not identifiers or not by_doc:
        return {}
    return {chunk.id: Hit(chunk, by_doc[chunk.document_id].title) for chunk in db.scalars(select(Chunk).where(
        Chunk.id.in_(identifiers), Chunk.document_id.in_(by_doc), Chunk.user_id == user_id, active_chunk(),
    ).execution_options(populate_existing=True))
        if chunk.locator and _is_safe_chunk(chunk, by_doc[chunk.document_id].title)}


def _v4_chunk_version(chunk):
    payload = [chunk.document_id, chunk.heading, chunk.locator, chunk.section_id, chunk.text]
    return sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()


def v4_source_versions(db, user_id, documents, sources):
    hits = _v4_active_hits(db, user_id, documents, [source["chunk_id"] for source in sources])
    return {identifier: _v4_chunk_version(hit.chunk) for identifier, hit in hits.items()}


def v4_lesson_sources(db, user_id, documents, plan):
    if not documents:
        return [], {}
    identifiers = [item["chunk_id"] for item in plan["evidence"]]
    anchors = list(_v4_active_hits(db, user_id, documents, identifiers).values())
    query = " ".join([plan["title"], *plan["objectives"], plan["assessment_focus"]])[:600]
    ranked = retrieve(db, query, [doc.id for doc in documents], user_id=user_id, k=8, **_SCOPE_OPTIONS)
    centers = list({hit.chunk.id: hit for hit in [*anchors, *ranked]}.values())[:5]
    adjacent = adjacent_course_chunks(db, user_id, centers)
    sources, versions, seen = [], {}, set()
    # Rank matching sections inside a chunk before consuming the budget on its neighbours.
    terms = teaching_terms(query)
    neighbours = [item for hit in centers for item in adjacent.get(hit.chunk.id, ())]
    for group in (centers, neighbours):
        for candidate in group:
            parts = teaching_excerpts(candidate)
            parts.sort(key=lambda p: len(teaching_terms(p.heading + p.text[:350]) & terms), reverse=True)
            for part in parts:
                if part.role in {"practice", "introduction"}:
                    continue
                text = part.text.encode()[:950].decode(errors="ignore")
                key = _excerpt_key(text)
                if not key or key in seen:
                    continue
                source = _source(part, len(sources) + 1, text)
                if len(json.dumps([*sources, source], ensure_ascii=False).encode()) > 3900:
                    continue
                sources.append(source)
                versions[candidate.chunk.id] = _v4_chunk_version(candidate.chunk)
                seen.add(key)
    return sources, versions
