"""Scope checks, query projections and schemas for the AI tool registry."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from ...models import (
    Course, CourseLesson, Document, KnowledgeEvidence, KnowledgePoint,
    LessonPoint, Question, Subject,
)
from ...schemas.ai_assistant import (
    GetLearningPathArgs, GetMasteryArgs, GetMistakesArgs, GetReviewDueArgs,
    QueryLearnerMemoryArgs, SearchChunksArgs, SearchKnowledgePointsArgs, StrictArgs,
)
from .ai_contract import CODE_FORBIDDEN, ToolError, ToolOutput


MAX_POINT_IDS = 5
CHUNK_TEXT_CHARS = 800
CHUNK_TITLE_CHARS = 160
LOCATOR_CHARS = 160
POINT_NAME_CHARS = 100
MISTAKE_QUESTION_CHARS = 240
MISTAKE_TOPIC_CHARS = 100
REASON_CHARS = 120
_ANSWER_KEY = re.compile(r"答案|解答|answer\s*key", re.I)


def _clip(value: Any, limit: int) -> str:
    text = "" if value is None else str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _empty(data: Any) -> ToolOutput:
    return ToolOutput(data, empty=True)


def _owned_point(db: Session, user_id: str, point_id: str) -> KnowledgePoint:
    point = db.get(KnowledgePoint, point_id)
    if point is None or point.user_id != user_id:
        raise ToolError(CODE_FORBIDDEN, "未找到指定知识点")
    return point


def _owned_subject(db: Session, user_id: str, subject_id: str) -> Subject:
    subject = db.get(Subject, subject_id)
    if subject is None or subject.user_id != user_id:
        raise ToolError(CODE_FORBIDDEN, "未找到指定学科")
    return subject


def _owned_document(db: Session, user_id: str, document_id: str) -> Document:
    document = db.get(Document, document_id)
    if document is None or document.user_id != user_id:
        raise ToolError(CODE_FORBIDDEN, "未找到指定资料")
    return document


def _course_links(db: Session, user_id: str,
                  point_ids: list[str]) -> dict[str, tuple[str, str]]:
    if not point_ids:
        return {}
    rows = db.execute(
        select(LessonPoint.point_id, Course.id, CourseLesson.id)
        .join(CourseLesson, CourseLesson.id == LessonPoint.lesson_id)
        .join(Course, and_(Course.id == CourseLesson.course_id, Course.user_id == user_id))
        .where(LessonPoint.point_id.in_(point_ids))
        .order_by(LessonPoint.point_id, Course.created_at, CourseLesson.order_index,
                  CourseLesson.id)
    )
    links: dict[str, tuple[str, str]] = {}
    for point_id, course_id, lesson_id in rows:
        links.setdefault(point_id, (course_id, lesson_id))
    return links


def _is_answer_key_document(document: Document, *, pattern: re.Pattern[str]) -> bool:
    """P0 防剧透：答案/解答类资料不进入 AI 引用，即使被显式范围命中。"""
    haystack = " ".join([document.title or "", document.filename or "",
                         " ".join(document.tags or [])])
    return bool(pattern.search(haystack))


def _json_list_contains(column, value: str):
    elements = func.json_each(column).table_valued("value")
    return select(1).select_from(elements).where(
        elements.c.value == value).correlate(column.table).exists()


def _search_points(db, user_id, args, *, course_links, clip, name_limit, stage_of, matches_text, empty):
    query = args.query
    matches = or_(
        matches_text(KnowledgePoint.name, query),
        matches_text(KnowledgePoint.summary, query),
        matches_text(KnowledgePoint.detail, query),
    )
    rank = case(
        (func.casefold(KnowledgePoint.name) == query.casefold(), 0),
        (func.casefold(KnowledgePoint.name).startswith(query.casefold(), autoescape=True), 1),
        else_=2,
    )
    statement = select(KnowledgePoint, Subject.name).outerjoin(
        Subject, and_(Subject.id == KnowledgePoint.subject_id, Subject.user_id == user_id),
    ).where(KnowledgePoint.user_id == user_id, matches)
    if args.subject_id is not None:
        statement = statement.where(KnowledgePoint.subject_id == args.subject_id)
    rows = db.execute(statement.order_by(
        rank, func.casefold(KnowledgePoint.name), KnowledgePoint.id,
    ).limit(args.limit)).all()
    links = course_links(db, user_id, [point.id for point, _ in rows])
    items = []
    truncated = False
    for point, subject_name in rows:
        item = {
            "id": point.id,
            "name": clip(point.name, name_limit),
            "subject_id": point.subject_id if subject_name is not None else None,
            "subject": clip(subject_name or "未归属", name_limit),
            "stage": stage_of(point),
            "calibrated": bool(point.calibrated),
        }
        if point.id in links:
            item["course_id"], item["lesson_id"] = links[point.id]
        truncated = truncated or len(point.name or "") > name_limit
        items.append(item)
    if not items:
        return empty({"items": [], "total_returned": 0})
    return ToolOutput({"items": items, "total_returned": len(items)},
                      truncated=truncated)


def _format_chunks(hits, documents, versions, *, clip, text_limit, title_limit, locator_limit, empty):
    items = []
    truncated = False
    for hit in hits:
        chunk = hit.chunk
        document_row = documents[chunk.document_id]
        item = {
            "chunk_id": chunk.id,
            "text": clip(chunk.text, text_limit),
            "locator": None if chunk.locator is None else clip(chunk.locator, locator_limit),
            "doc_id": chunk.document_id,
            "title": clip(document_row.title, title_limit),
            "version": versions[chunk.document_id],
            "source_ref": f"chunk:{chunk.id}",
        }
        truncated = truncated or len(chunk.text or "") > text_limit \
            or len(document_row.title or "") > title_limit
        items.append(item)
    if not items:
        return empty({"items": [], "total_returned": 0})
    return ToolOutput(
        {"items": items, "total_returned": len(items)},
        source_versions=tuple(dict.fromkeys(item["version"] for item in items)),
        truncated=truncated,
    )


def _format_mistakes(db, user_id, states, *, clip, question_limit, topic_limit, point_limit,
                     error_code, as_iso_utc, now_iso):
    question_ids = [state.question_id for state in states if state.question_id]
    stems = {row.id: row.stem for row in db.scalars(select(Question).where(
        Question.user_id == user_id, Question.id.in_(question_ids)))} if question_ids else {}
    wrong_counts = {}
    if question_ids:
        wrong_counts = {question_id: int(total) for question_id, total in db.execute(
            select(KnowledgeEvidence.question_id, func.count(KnowledgeEvidence.id))
            .where(KnowledgeEvidence.user_id == user_id,
                   KnowledgeEvidence.correct.is_(False),
                   KnowledgeEvidence.question_id.in_(question_ids))
            .group_by(KnowledgeEvidence.question_id))}
    point_ids = {str(item) for state in states for item in (state.point_ids or []) if item}
    names = {row.id: row.name for row in db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == user_id, KnowledgePoint.id.in_(point_ids)))} \
        if point_ids else {}
    items = []
    truncated = False
    for state in states:
        snapshot = state.origin_snapshot or {}
        stem = snapshot.get("stem") or stems.get(state.question_id) or ""
        linked = [str(item) for item in (state.point_ids or []) if item]
        topic = "、".join(names[item] for item in linked if item in names) \
            or state.item_key or "错题"
        item = {
            "mistake_id": state.id,
            "prompt": ({"question": clip(stem, question_limit)} if stem
                       else {"topic_summary": clip(topic, topic_limit)}),
            "point_ids": linked[:point_limit],
            "wrong_count": max(int(state.cycle or 1),
                               wrong_counts.get(state.question_id, 0)),
            "error_cause": error_code(state.cause),
            "last_at": as_iso_utc(state.updated_at or state.created_at) or now_iso(),
            "state": state.status if state.status in
            {"pending", "corrected", "redo_passed"} else "unknown",
            "source_ref": f"mistake:{state.id}",
        }
        if state.question_id:
            item["question_id"] = state.question_id
        truncated = truncated or len(stem) > question_limit \
            or len(linked) > point_limit
        items.append(item)
    return ToolOutput({"count_window": "lifetime", "items": items},
                      truncated=truncated)


def _format_due(items, limit, *, clip, reason_limit, empty):
    by_kind = {"srs": 0, "retention": 0, "mistake_redo": 0}
    for item in items:
        if item.kind in by_kind:
            by_kind[item.kind] += 1
    selected = items[: limit]
    data = {
        "total": len(items),
        "by_kind": by_kind,
        "oldest_due_at": selected[0].due_at if selected else None,
        "items": [{
            "id": item.id,
            "kind": item.kind,
            "subject_id": item.subject_id,
            "knowledge_point_id": item.knowledge_point_id,
            "due_at": item.due_at,
            "reason": clip(item.reason, reason_limit),
        } for item in selected],
        "has_more": len(items) > len(selected),
    }
    if not items:
        return empty(data)
    return ToolOutput(data, truncated=bool(data["has_more"]))


@dataclass
class Tool:
    name: str
    description: str
    args_model: type[StrictArgs]
    handler: Callable[..., ToolOutput]


def _tool_specs(tools):
    """工具清单：名称、说明与参数 JSON Schema（供运行时/调试对齐）。"""
    return [{
        "name": tool.name,
        "description": tool.description,
        "arguments": tool.args_model.model_json_schema(),
    } for tool in tools.values()]


def _core_tools(search_knowledge_points, search_chunks, get_mastery, get_mistakes,
                get_review_due, get_learning_path, query_learner_memory) -> dict[str, Tool]:
    return {
        "search_knowledge_points": Tool(
            "search_knowledge_points", "按关键词检索当前范围可见知识点（六档 + 课程映射）",
            SearchKnowledgePointsArgs, search_knowledge_points),
        "search_chunks": Tool(
            "search_chunks", "检索可溯源资料片段（学科/知识点/资料范围交集，答案类资料除外）",
            SearchChunksArgs, search_chunks),
        "get_mastery": Tool(
            "get_mastery", "读取单点六档、去重证据统计与已记录错因投影",
            GetMasteryArgs, get_mastery),
        "get_mistakes": Tool(
            "get_mistakes", "按知识点或学科读取错题事实（题干/主题 + SafeErrorEnum 错因）",
            GetMistakesArgs, get_mistakes),
        "get_review_due": Tool(
            "get_review_due", "读取三类到期事实总量、各类型计数与最紧条目",
            GetReviewDueArgs, get_review_due),
        "get_learning_path": Tool(
            "get_learning_path", "读取指定知识点的先修路径或推荐优先学习的知识点",
            GetLearningPathArgs, get_learning_path),
        "query_learner_memory": Tool(
            "query_learner_memory", "按层级（core/subject/chapter/event）与关键词检索学习者分层会话记忆库",
            QueryLearnerMemoryArgs, query_learner_memory),
    }
