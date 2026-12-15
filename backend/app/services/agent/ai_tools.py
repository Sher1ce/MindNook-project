"""应用内 AI 工具层（docs/design/ai-intelligence-ruling.md §4）。

参数由严格 schema 验证，结果和错误由 ai_contract 统一封装。
越权与不存在均为 forbidden，资料、知识点和学科范围取交集。
错题只返回题干/主题，答案类资料排除在引用外。
单次读取默认 2s，旧入口默认会话 ≤8 次、回合 ≤5 次，单结果 ≤16KiB。
审计日志仅含参数指纹、运行状态和预算用量。知识点可无归属学科。
"""
from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from typing import Any

from fastapi import HTTPException
from pydantic import Field, ValidationError
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ...models import Document, KnowledgeEvidence, KnowledgePoint, KnowledgePointDocument, MistakeState
from ...schemas.ai_assistant import (
    GetLearningPathArgs as GetLearningPathArgs,
    GetMasteryArgs,
    GetMistakesArgs,
    GetReviewDueArgs,
    QueryLearnerMemoryArgs as QueryLearnerMemoryArgs,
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
    COURSE_CREATE_TOOL_TIMEOUT_SECONDS,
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
from . import agent_actions, ai_tool_docs, ai_tool_math, ai_tool_subjects, chat_images, viz_templates, workspace, ai_tool_workspace
from .ai_tool_code import TOOL_DEFINITIONS as CODE_TOOLS
from .ai_tool_docs import ChunkScope, document_versions
from .ai_tool_paths import get_learning_path
from .ai_tools_helpers import (
    CHUNK_TEXT_CHARS as CHUNK_TEXT_CHARS,
    CHUNK_TITLE_CHARS as CHUNK_TITLE_CHARS,
    LOCATOR_CHARS as LOCATOR_CHARS,
    MAX_POINT_IDS as MAX_POINT_IDS,
    MISTAKE_QUESTION_CHARS as MISTAKE_QUESTION_CHARS,
    MISTAKE_TOPIC_CHARS as MISTAKE_TOPIC_CHARS,
    POINT_NAME_CHARS as POINT_NAME_CHARS,
    REASON_CHARS as REASON_CHARS,
    Tool as Tool,
    _ANSWER_KEY,
    _clip,
    _core_tools,
    _course_links,
    _empty,
    _format_chunks,
    _format_due,
    _format_mistakes,
    _is_answer_key_document,
    _json_list_contains,
    _owned_document,
    _owned_point,
    _owned_subject,
    _search_points,
    _tool_specs,
)
from ..platform.auth_context import (
    bind_user_context,
    bound_user_llm_override,
    current_user_id,
    current_user_role,
)
from ..review.due_service import due_reviews
from ..knowledge.knowledge import points_document_ids
from ..knowledge.mastery_policy import status_of
from ..knowledge.memory_bank import query_learner_memory
from ..materials.retrieval import retrieve
from ..materials.search import contains_text

_LOGGER = logging.getLogger(__name__)

MAX_OUTPUT_BYTES = MAX_RESULT_BYTES
WEB_SEARCH_TIMEOUT_SECONDS = 15.0
_EXECUTOR_WORKERS = 4
MAX_DEBUG_BUDGETS = 64
MAX_WEAK_REASONS = 3
_EXECUTOR = ThreadPoolExecutor(max_workers=_EXECUTOR_WORKERS, thread_name_prefix="ai-tool")
_COURSE_DISPATCH_SLOT = threading.BoundedSemaphore(1)
_BUDGETS: dict[tuple[str, str], ToolBudget] = {}
_BUDGET_LOCK = threading.Lock()


def _answer_key_document(document: Document) -> bool:
    return _is_answer_key_document(document, pattern=_ANSWER_KEY)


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
    return _search_points(db, user_id, args, course_links=_course_links, clip=_clip,
                          name_limit=POINT_NAME_CHARS, stage_of=status_of, matches_text=contains_text, empty=_empty)


class ListKnowledgePointsArgs(StrictArgs):
    subject_id: ai_tool_docs.Identifier | None = None
    limit: int = Field(default=30, ge=1, le=50)


def list_knowledge_points(db: Session, user_id: str, args: ListKnowledgePointsArgs,
                          *, scope: ChunkScope | None = None) -> ToolOutput:
    points = select(KnowledgePoint.id, KnowledgePoint.name, KnowledgePoint.subject_id).where(
        KnowledgePoint.user_id == user_id,
    )
    if args.subject_id:
        _owned_subject(db, user_id, args.subject_id)
        points = points.where(KnowledgePoint.subject_id == args.subject_id)
    if scope and scope.subject_id is not None:
        points = points.where(KnowledgePoint.subject_id == scope.subject_id)
    if scope and scope.document_ids is not None:
        visible = select(Document.id).where(*ai_tool_docs.document_scope(user_id, scope))
        points = points.where(KnowledgePoint.id.in_(select(KnowledgePointDocument.knowledge_point_id).where(
            KnowledgePointDocument.document_id.in_(visible),
        )))
    rows = db.execute(points.order_by(KnowledgePoint.name, KnowledgePoint.id).limit(args.limit + 1)).all()
    items = [{"point_id": row.id, "name": _clip(row.name, POINT_NAME_CHARS), "subject_id": row.subject_id}
             for row in rows[:args.limit]]
    return ToolOutput({"items": items}, empty=not items, truncated=len(rows) > args.limit)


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
    output = _format_chunks(hits, documents, versions, clip=_clip, text_limit=CHUNK_TEXT_CHARS,
                            title_limit=CHUNK_TITLE_CHARS, locator_limit=LOCATOR_CHARS, empty=_empty)
    for hit, item in zip(hits, output.data["items"], strict=True):
        if hit.parent_context:
            item["parent_context"] = hit.parent_context
    return output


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
    return _format_mistakes(db, user_id, states, clip=_clip, question_limit=MISTAKE_QUESTION_CHARS,
                            topic_limit=MISTAKE_TOPIC_CHARS, point_limit=MAX_POINT_IDS,
                            error_code=safe_error_code, as_iso_utc=iso_utc, now_iso=utc_now_iso)


def get_review_due(db: Session, user_id: str, args: GetReviewDueArgs) -> ToolOutput:
    if args.subject_id is not None:
        _owned_subject(db, user_id, args.subject_id)
    items = due_reviews(db, user_id, subject_id=args.subject_id)
    return _format_due(items, args.limit, clip=_clip, reason_limit=REASON_CHARS, empty=_empty)


# ---- 工具注册表 ----

TOOLS: dict[str, Tool] = {
    **_core_tools(search_knowledge_points, search_chunks, get_mastery, get_mistakes,
                  get_review_due, get_learning_path, query_learner_memory),
    **{definition[0]: Tool(*definition) for definition in (
        *ai_tool_docs.TOOL_DEFINITIONS,
        ai_tool_docs.SAVE_TOOL_DEFINITION,
        ai_tool_docs.COURSE_TOOL_DEFINITION,
        *ai_tool_docs.COURSE_EDIT_TOOL_DEFINITIONS,
        ("list_knowledge_points", "按学科列出知识点及其 ID", ListKnowledgePointsArgs, list_knowledge_points),
        ai_tool_math.TOOL_DEFINITION,
        *CODE_TOOLS,
        *ai_tool_subjects.TOOL_DEFINITIONS,
        *agent_actions.TOOL_DEFINITIONS,
        *chat_images.TOOL_DEFINITIONS,
        *viz_templates.TOOL_DEFINITIONS,
        *workspace.TOOL_DEFINITIONS, *ai_tool_workspace.TOOL_DEFINITIONS,
    )},
}

_COURSE_EDIT_TOOLS = {definition[0] for definition in ai_tool_docs.COURSE_EDIT_TOOL_DEFINITIONS}
_SCOPED_TOOLS = {"list_knowledge_points", "search_chunks", "get_wisdom_status", "get_paper_summary", "get_topic_snapshot",
                 *(definition[0] for definition in ai_tool_docs.TOOL_DEFINITIONS)}

def specs() -> list[dict]:
    """工具清单：名称、说明与参数 JSON Schema（供运行时/调试对齐）。"""
    return _tool_specs(TOOLS)


# ---- 执行器：schema 校验、预算、超时、体积上限、结构化信封、审计 ----

def _session_factory():
    from ...db import SessionLocal  # 延迟导入：测试会替换 SessionLocal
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
             chunk_scope: ChunkScope | None = None, deadline: float | None = None,
             llm_override=None, role: str = "member", course_turn=None) -> ToolOutput:
    factory = session_factory or _session_factory()
    with bind_user_context(user_id, role, llm_override=llm_override), factory() as session:
        try:
            if tool.name == "create_study_course":
                return tool.handler(session, user_id, args, scope=chunk_scope, deadline=deadline, course_turn=course_turn)
            if tool.name in _COURSE_EDIT_TOOLS or tool.name in {
                "verify_math", "run_code_sandbox", "save_text_to_library", "web_search",
            }:
                return tool.handler(session, user_id, args, deadline=deadline)
            if tool.name in _SCOPED_TOOLS and chunk_scope is not None:
                return tool.handler(session, user_id, args, scope=chunk_scope)
            return tool.handler(session, user_id, args)
        except ToolError:
            raise
        except TimeoutError:
            raise ToolError(CODE_TIMEOUT, "工具执行超时，请重试") from None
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
    envelope = error_envelope(code, as_of, elapsed_ms=(time.perf_counter() - started) * 1000)
    _audit(tool=name, user_id=user_id, args_hash=args_hash, started=started,
           status=envelope["status"], result_size=0, reason_code=code,
           truncated=False, budget=budget)
    return envelope


def call(name: str, arguments: Any, *, user_id: str,
         timeout: float | None = None,
         budget: ToolBudget | None = None, session_factory=None,
         chunk_scope: ChunkScope | None = None, course_turn=None) -> dict:
    """执行一个工具；失败返回 ToolResult 信封，不向调用方抛异常。"""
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
    course_job = name == "create_study_course"
    if course_job:
        if timeout is None:
            timeout = COURSE_CREATE_TOOL_TIMEOUT_SECONDS
        effective_timeout = normalize_timeout(timeout, max_timeout=COURSE_CREATE_TOOL_TIMEOUT_SECONDS)
    else:
        if timeout is None and name == "web_search":
            timeout = WEB_SEARCH_TIMEOUT_SECONDS
        effective_timeout = normalize_timeout(timeout)
    if course_job and not _COURSE_DISPATCH_SLOT.acquire(blocking=False):
        return _failure(name, started, as_of, CODE_UNAVAILABLE, args_hash, user_id, budget)
    deadline = time.monotonic() + effective_timeout
    # Math has its own nonwaiting admission and cancellable subprocess deadline.
    # It can report a busy slot even when the shared tool executor is saturated.
    future = None
    try:
        if name != "verify_math":
            future = _EXECUTOR.submit(_execute, tool, args, user_id, session_factory, chunk_scope,
                                      deadline, bound_user_llm_override(), current_user_role(), course_turn)
    except BaseException:
        if course_job:
            _COURSE_DISPATCH_SLOT.release()
        raise
    if course_job:
        # A response timeout may leave the synchronous worker running.
        future.add_done_callback(lambda _: _COURSE_DISPATCH_SLOT.release())
    try:
        output = (future.result(timeout=effective_timeout) if future is not None else
                  _execute(tool, args, user_id, session_factory, chunk_scope, deadline,
                           bound_user_llm_override(), current_user_role()))
    except FuturesTimeout:
        if future is not None:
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
        truncated=bool(output.truncated or trimmed),
        elapsed_ms=(time.perf_counter() - started) * 1000)
    if encode_size(envelope) > MAX_OUTPUT_BYTES:
        return _failure(name, started, as_of, CODE_OUTPUT_TOO_LARGE,
                        args_hash, user_id, budget)
    _audit(tool=name, user_id=user_id, args_hash=args_hash, started=started,
           status=envelope["status"], result_size=encode_size(data),
           reason_code=None, truncated=envelope["truncated"], budget=budget)
    return envelope
