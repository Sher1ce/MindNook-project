"""应用内 AI 只读工具层（docs/design/ai-intelligence-ruling.md §4）。

参数由严格 schema 验证，结果和错误由 ai_contract 统一封装。
越权与不存在均为 forbidden，资料、知识点和学科范围取交集。
错题只返回题干/主题，答案类资料排除在引用外。
单次读取默认 2s，旧入口默认会话 ≤8 次、回合 ≤5 次，单结果 ≤16KiB。
审计日志仅含参数指纹、运行状态和预算用量。知识点可无归属学科。
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import dataclass
from typing import Any, Callable

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..models import (
    Course,
    CourseLesson,
    Document,
    KnowledgeEvidence,
    KnowledgePoint,
    LessonPoint,
    MistakeState,
    Question,
    Subject,
)
from ..schemas.ai_assistant import (
    GetLearningPathArgs,
    GetMasteryArgs,
    GetMistakesArgs,
    GetReviewDueArgs,
    QueryLearnerMemoryArgs,
    SearchChunksArgs,
    SearchKnowledgePointsArgs,
    StrictArgs,
)
from .ai_contract import (
    CODE_FORBIDDEN,
    CODE_INTERNAL,
    CODE_INVALID_ARGS,
    CODE_OUTPUT_TOO_LARGE,
    CODE_TIMEOUT,
    CODE_TOOL_NOT_FOUND,
    CODE_UNAVAILABLE,
    MAX_RESULT_BYTES,
    STATUS_EMPTY,
    STATUS_OK,
    ToolBudget,
    ToolError,
    ToolOutput,
    bound_result,
    encode_size,
    error_envelope,
    hash_args,
    iso_utc,
    normalize_timeout,
    result_envelope,
    safe_error_code,
    safe_error_codes,
    utc_now_iso,
    validation_message,
)
from . import agent_actions, ai_tool_docs, ai_tool_math, ai_tool_subjects, chat_images, viz_templates, workspace
from .ai_tool_code import TOOL_DEFINITIONS as CODE_TOOLS
from .ai_tool_docs import ChunkScope, document_versions
from .ai_tool_paths import get_learning_path
from .auth_context import bind_user_context, current_user_id
from .due_service import due_reviews
from .knowledge import points_document_ids
from .mastery_policy import status_of
from .memory_bank import query_learner_memory
from .retrieval import retrieve
from .search import contains_text

_LOGGER = logging.getLogger(__name__)

MAX_OUTPUT_BYTES = MAX_RESULT_BYTES
_EXECUTOR_WORKERS = 4
MAX_DEBUG_BUDGETS = 64
MAX_POINT_IDS = 5
MAX_WEAK_REASONS = 3
CHUNK_TEXT_CHARS = 800
CHUNK_TITLE_CHARS = 160
LOCATOR_CHARS = 160
POINT_NAME_CHARS = 100
MISTAKE_QUESTION_CHARS = 240
MISTAKE_TOPIC_CHARS = 100
REASON_CHARS = 120
_ANSWER_KEY = re.compile(r"答案|解答|answer\s*key", re.I)
_EXECUTOR = ThreadPoolExecutor(max_workers=_EXECUTOR_WORKERS, thread_name_prefix="ai-tool")
_BUDGETS: dict[tuple[str, str], ToolBudget] = {}
_BUDGET_LOCK = threading.Lock()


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


def _answer_key_document(document: Document) -> bool:
    """P0 防剧透：答案/解答类资料不进入 AI 引用，即使被显式范围命中。"""
    haystack = " ".join([document.title or "", document.filename or "",
                         " ".join(document.tags or [])])
    return bool(_ANSWER_KEY.search(haystack))


def _json_list_contains(column, value: str):
    elements = func.json_each(column).table_valued("value")
    return select(1).select_from(elements).where(
        elements.c.value == value).correlate(column.table).exists()


def _weak_reasons(db: Session, user_id: str, point_id: str) -> list[str]:
    causes = db.scalars(select(MistakeState.cause).where(
        MistakeState.user_id == user_id,
        MistakeState.cause.is_not(None),
        _json_list_contains(MistakeState.point_ids, point_id),
    ))
    return safe_error_codes(causes, limit=MAX_WEAK_REASONS)


def search_knowledge_points(db: Session, user_id: str,
                            args: SearchKnowledgePointsArgs) -> ToolOutput:
    if args.subject_id is not None:
        _owned_subject(db, user_id, args.subject_id)
    query = args.query
    matches = or_(
        contains_text(KnowledgePoint.name, query),
        contains_text(KnowledgePoint.summary, query),
        contains_text(KnowledgePoint.detail, query),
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
    links = _course_links(db, user_id, [point.id for point, _ in rows])
    items = []
    truncated = False
    for point, subject_name in rows:
        item = {
            "id": point.id,
            "name": _clip(point.name, POINT_NAME_CHARS),
            "subject_id": point.subject_id if subject_name is not None else None,
            "subject": _clip(subject_name or "未归属", POINT_NAME_CHARS),
            "stage": status_of(point),
            "calibrated": bool(point.calibrated),
        }
        if point.id in links:
            item["course_id"], item["lesson_id"] = links[point.id]
        truncated = truncated or len(point.name or "") > POINT_NAME_CHARS
        items.append(item)
    if not items:
        return _empty({"items": [], "total_returned": 0})
    return ToolOutput({"items": items, "total_returned": len(items)},
                      truncated=truncated)


def search_chunks(db: Session, user_id: str, args: SearchChunksArgs,
                  *, scope: ChunkScope | None = None) -> ToolOutput:
    empty = {"items": [], "total_returned": 0}
    if scope and scope.subject_id and args.subject_id not in (None, scope.subject_id):
        return _empty(empty)
    subject_id = args.subject_id or (scope.subject_id if scope else None)
    subject = _owned_subject(db, user_id, subject_id) if subject_id else None
    point = _owned_point(db, user_id, args.knowledge_point_id) \
        if args.knowledge_point_id else None
    document = _owned_document(db, user_id, args.document_id) if args.document_id else None
    # 范围取交集：任一已声明范围互不相交时直接 empty，绝不退到全库检索。
    if point is not None and subject is not None and point.subject_id != subject.id:
        return _empty(empty)
    if document is not None and subject is not None and document.subject_id != subject.id:
        return _empty(empty)
    document_ids: list[str] | None = None
    if point is not None:
        point_docs = [str(item) for item in points_document_ids(db, point)]
        if document is not None:
            if document.id not in point_docs:
                return _empty(empty)
            document_ids = [document.id]
        elif point_docs:
            document_ids = point_docs
        else:
            return _empty(empty)
    elif document is not None:
        document_ids = [document.id]
    if scope and scope.document_ids is not None:
        document_ids = (list(scope.document_ids) if document_ids is None else
                        [identifier for identifier in document_ids if identifier in scope.document_ids])
        if not document_ids:
            return _empty(empty)
    try:
        hits = retrieve(db, args.query, document_ids=document_ids,
                        k=min(max(args.limit * 3, args.limit), 60),
                        user_id=user_id, subject_id=subject_id, safe_chunks_only=scope is not None)
    except SQLAlchemyError:
        _LOGGER.warning("AI 工具检索失败", exc_info=True)
        raise ToolError(CODE_UNAVAILABLE, "资料检索暂时不可用") from None
    documents = {row.id: row for row in db.scalars(select(Document).where(
        Document.user_id == user_id,
        Document.id.in_({hit.chunk.document_id for hit in hits}),
    ))} if hits else {}
    hits = [hit for hit in hits if hit.chunk.document_id in documents
            and not _answer_key_document(documents[hit.chunk.document_id])]
    hits = hits[: args.limit]
    versions = document_versions(db, user_id, {hit.chunk.document_id for hit in hits})
    items = []
    truncated = False
    for hit in hits:
        chunk = hit.chunk
        document_row = documents[chunk.document_id]
        item = {
            "chunk_id": chunk.id,
            "text": _clip(chunk.text, CHUNK_TEXT_CHARS),
            "locator": None if chunk.locator is None else _clip(chunk.locator, LOCATOR_CHARS),
            "doc_id": chunk.document_id,
            "title": _clip(document_row.title, CHUNK_TITLE_CHARS),
            "version": versions[chunk.document_id],
            "source_ref": f"chunk:{chunk.id}",
        }
        truncated = truncated or len(chunk.text or "") > CHUNK_TEXT_CHARS \
            or len(document_row.title or "") > CHUNK_TITLE_CHARS
        items.append(item)
    if not items:
        return _empty(empty)
    return ToolOutput(
        {"items": items, "total_returned": len(items)},
        source_versions=tuple(dict.fromkeys(item["version"] for item in items)),
        truncated=truncated,
    )


def get_mastery(db: Session, user_id: str, args: GetMasteryArgs) -> ToolOutput:
    point = _owned_point(db, user_id, args.point_id)
    count, independent_correct, last_evidence = db.execute(
        select(
            func.count(KnowledgeEvidence.id),
            func.sum(case(
                (and_(KnowledgeEvidence.independent.is_(True),
                      KnowledgeEvidence.correct.is_(True)), 1), else_=0)),
            func.max(KnowledgeEvidence.created_at),
        ).where(KnowledgeEvidence.user_id == user_id,
                KnowledgeEvidence.knowledge_point_id == point.id)
    ).one()
    last_activity = max((stamp for stamp in (last_evidence, point.last_activity_at)
                         if stamp is not None), default=None)
    return ToolOutput({
        "point_id": point.id,
        "stage": status_of(point),
        "calibrated": bool(point.calibrated),
        "evidence_count": int(count or 0),
        "independent_correct_count": int(independent_correct or 0),
        "last_activity": iso_utc(last_activity),
        "weak_reasons": _weak_reasons(db, user_id, point.id),
    })


def get_mistakes(db: Session, user_id: str, args: GetMistakesArgs) -> ToolOutput:
    statement = select(MistakeState).where(MistakeState.user_id == user_id)
    if args.point_id is not None:
        _owned_point(db, user_id, args.point_id)
        statement = statement.where(
            _json_list_contains(MistakeState.point_ids, args.point_id))
    else:
        _owned_subject(db, user_id, args.subject_id)
        elements = func.json_each(MistakeState.point_ids).table_valued("value")
        subject_points = select(KnowledgePoint.id).where(
            KnowledgePoint.user_id == user_id,
            KnowledgePoint.subject_id == args.subject_id)
        statement = statement.where(or_(
            MistakeState.subject_id == args.subject_id,
            select(1).select_from(elements).where(elements.c.value.in_(subject_points))
            .correlate(MistakeState).exists(),
        ))
    states = list(db.scalars(statement.order_by(
        MistakeState.updated_at.desc(), MistakeState.id.desc()).limit(args.limit)))
    empty = {"count_window": "lifetime", "items": []}
    if not states:
        return _empty(empty)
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
            "prompt": ({"question": _clip(stem, MISTAKE_QUESTION_CHARS)} if stem
                       else {"topic_summary": _clip(topic, MISTAKE_TOPIC_CHARS)}),
            "point_ids": linked[:MAX_POINT_IDS],
            "wrong_count": max(int(state.cycle or 1),
                               wrong_counts.get(state.question_id, 0)),
            "error_cause": safe_error_code(state.cause),
            "last_at": iso_utc(state.updated_at or state.created_at) or utc_now_iso(),
            "state": state.status if state.status in
            {"pending", "corrected", "redo_passed"} else "unknown",
            "source_ref": f"mistake:{state.id}",
        }
        if state.question_id:
            item["question_id"] = state.question_id
        truncated = truncated or len(stem) > MISTAKE_QUESTION_CHARS \
            or len(linked) > MAX_POINT_IDS
        items.append(item)
    return ToolOutput({"count_window": "lifetime", "items": items},
                      truncated=truncated)


def get_review_due(db: Session, user_id: str, args: GetReviewDueArgs) -> ToolOutput:
    if args.subject_id is not None:
        _owned_subject(db, user_id, args.subject_id)
    items = due_reviews(db, user_id, subject_id=args.subject_id)
    by_kind = {"srs": 0, "retention": 0, "mistake_redo": 0}
    for item in items:
        if item.kind in by_kind:
            by_kind[item.kind] += 1
    selected = items[: args.limit]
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
            "reason": _clip(item.reason, REASON_CHARS),
        } for item in selected],
        "has_more": len(items) > len(selected),
    }
    if not items:
        return _empty(data)
    return ToolOutput(data, truncated=bool(data["has_more"]))


# ---- 工具注册表 ----

@dataclass
class Tool:
    name: str
    description: str
    args_model: type[StrictArgs]
    handler: Callable[..., ToolOutput]


TOOLS: dict[str, Tool] = {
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
    **{definition[0]: Tool(*definition) for definition in (
        *ai_tool_docs.TOOL_DEFINITIONS,
        ai_tool_math.TOOL_DEFINITION,
        *CODE_TOOLS,
        *ai_tool_subjects.TOOL_DEFINITIONS,
        *agent_actions.TOOL_DEFINITIONS,
        *chat_images.TOOL_DEFINITIONS,
        *viz_templates.TOOL_DEFINITIONS,
        *workspace.TOOL_DEFINITIONS,
    )},
}

_SCOPED_TOOLS = {"search_chunks", "get_wisdom_status", "get_paper_summary", "get_topic_snapshot",
                 *(definition[0] for definition in ai_tool_docs.TOOL_DEFINITIONS)}

def specs() -> list[dict]:
    """工具清单：名称、说明与参数 JSON Schema（供运行时/调试对齐）。"""
    return [{
        "name": tool.name,
        "description": tool.description,
        "arguments": tool.args_model.model_json_schema(),
    } for tool in TOOLS.values()]


# ---- 执行器：schema 校验、预算、超时、体积上限、结构化信封、审计 ----

def _session_factory():
    from ..db import SessionLocal  # 延迟导入：测试会替换 SessionLocal
    return SessionLocal


def budget_for(session_id: str, user_id: str | None = None) -> ToolBudget:
    """调试端点用进程内预算会话；正式运行时由 ai_assistant_policy 持久化预算。"""
    key = (user_id if user_id is not None else current_user_id(), session_id)
    with _BUDGET_LOCK:
        budget = _BUDGETS.get(key)
        if budget is None:
            if len(_BUDGETS) >= MAX_DEBUG_BUDGETS:
                _BUDGETS.pop(next(iter(_BUDGETS)))
            budget = ToolBudget(session_id=session_id)
            _BUDGETS[key] = budget
        return budget


def reset_budgets() -> None:
    with _BUDGET_LOCK:
        _BUDGETS.clear()


def _execute(tool: Tool, args: StrictArgs, user_id: str, session_factory=None,
             chunk_scope: ChunkScope | None = None, deadline: float | None = None) -> ToolOutput:
    factory = session_factory or _session_factory()
    with bind_user_context(user_id), factory() as session:
        try:
            if tool.name in {"verify_math", "run_code_sandbox"}:
                return tool.handler(session, user_id, args, deadline=deadline)
            if tool.name in _SCOPED_TOOLS and chunk_scope is not None:
                return tool.handler(session, user_id, args, scope=chunk_scope)
            return tool.handler(session, user_id, args)
        except ToolError:
            raise
        except HTTPException as exc:
            code = CODE_FORBIDDEN if exc.status_code == 404 else (
                CODE_INVALID_ARGS if exc.status_code in {400, 422} else CODE_UNAVAILABLE)
            message = exc.detail.get("message") if isinstance(exc.detail, dict) \
                else str(exc.detail)
            raise ToolError(code, message or "工具请求不合法") from None
        except SQLAlchemyError:
            _LOGGER.warning("AI 工具读取失败: %s", tool.name, exc_info=True)
            raise ToolError(CODE_UNAVAILABLE, "读取失败") from None


def _audit(*, tool: str, user_id: str, args_hash: str, started: float,
           status: str, result_size: int, reason_code: str | None,
           truncated: bool, budget: ToolBudget | None) -> None:
    record = {
        "tool": tool, "user_id": user_id, "args_hash": args_hash,
        "status": status, "truncated": bool(truncated),
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        "result_size": int(result_size),
    }
    if reason_code is not None:
        record["reason_code"] = reason_code
    if budget is not None:
        record["budget_session_id"] = budget.session_id
        record["budget_uses"] = budget.uses
    _LOGGER.info("ai_tool_call %s", json.dumps(record, ensure_ascii=False, sort_keys=True))


def _failure(name: str, started: float, as_of: str, code: str, args_hash: str,
             user_id: str, budget: ToolBudget | None) -> dict:
    envelope = error_envelope(code, as_of)
    _audit(tool=name, user_id=user_id, args_hash=args_hash, started=started,
           status=envelope["status"], result_size=0, reason_code=code,
           truncated=False, budget=budget)
    return envelope


def call(name: str, arguments: Any, *, user_id: str,
         timeout: float | None = None,
         budget: ToolBudget | None = None, session_factory=None,
         chunk_scope: ChunkScope | None = None) -> dict:
    """执行一个只读工具；失败返回 ToolResult 信封，不向调用方抛异常。"""
    started = time.perf_counter()
    as_of = utc_now_iso()
    args_hash = hash_args(arguments)
    budget = budget or ToolBudget(session_id="__single__")
    tool = TOOLS.get(name)
    if tool is None:
        return _failure(str(name), started, as_of, CODE_TOOL_NOT_FOUND,
                        args_hash, user_id, budget)
    try:
        budget.consume()  # 失败/超时也占调用数（裁决 §7.1）
    except ToolError as exc:
        return _failure(name, started, as_of, exc.code, args_hash, user_id, budget)
    try:
        args = tool.args_model.model_validate(arguments)
    except ValidationError as exc:
        _LOGGER.info("AI 工具参数不合法: %s %s", name, validation_message(exc))
        return _failure(name, started, as_of, CODE_INVALID_ARGS,
                        args_hash, user_id, budget)
    effective_timeout = normalize_timeout(timeout)
    future = _EXECUTOR.submit(_execute, tool, args, user_id, session_factory, chunk_scope,
                              time.monotonic() + effective_timeout)
    try:
        output = future.result(timeout=effective_timeout)
    except FuturesTimeout:
        future.cancel()
        return _failure(name, started, as_of, CODE_TIMEOUT, args_hash, user_id, budget)
    except ToolError as exc:
        return _failure(name, started, as_of, exc.code, args_hash, user_id, budget)
    except Exception:  # noqa: BLE001 — 工具失败必须结构化，不能冒泡成 500
        _LOGGER.exception("AI 工具执行失败: %s", name)
        return _failure(name, started, as_of, CODE_INTERNAL, args_hash, user_id, budget)
    data, trimmed = bound_result(output.data)
    envelope = result_envelope(
        status=STATUS_EMPTY if output.empty else STATUS_OK, data=data,
        as_of_utc=as_of, source_versions=output.source_versions,
        truncated=bool(output.truncated or trimmed))
    if encode_size(envelope) > MAX_OUTPUT_BYTES:
        return _failure(name, started, as_of, CODE_OUTPUT_TOO_LARGE,
                        args_hash, user_id, budget)
    _audit(tool=name, user_id=user_id, args_hash=args_hash, started=started,
           status=envelope["status"], result_size=encode_size(data),
           reason_code=None, truncated=envelope["truncated"], budget=budget)
    return envelope
