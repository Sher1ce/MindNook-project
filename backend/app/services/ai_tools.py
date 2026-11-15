"""应用内 AI 工具层第一批 5 个只读工具（裁决 §2 / 工具层规格 v1）。

设计约束（docs/design/ai-intelligence-ruling.md、agent-tool-layer-spec.md）：
* 每个工具 = pydantic 参数 schema（未知字段拒绝）+ 显式 user_id 隔离的只读查询；
* 统一执行器给 3s 超时、输出 ≤8KB、失败一律结构化返回，不向调用方抛 500；
* 审计只写结构化日志（tool/args_hash/duration_ms/result_size/user_id），不落库；
* 写操作不在本层：裁决明确排除，本模块不含 INSERT/UPDATE/DELETE。

工具名与输出字段严格对齐裁决 §2 表格；`call()` 是唯一执行入口，调试端点
`POST /api/ai/tools/{name}` 与后续 AI 运行时共用同一套校验/超时/裁剪语义。
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from ..models import (
    Course,
    CourseLesson,
    KnowledgeEvidence,
    KnowledgePoint,
    LearningEvent,
    LessonPoint,
    MistakeState,
    Question,
    ReviewItem,
    Subject,
    now,
)
from .due_service import due_reviews
from .knowledge import points_document_ids
from .mastery_policy import is_weak, status_of
from .retrieval import retrieve
from .search import contains_text

_LOGGER = logging.getLogger(__name__)

MAX_OUTPUT_BYTES = 8 * 1024
MAX_DATA_BYTES = MAX_OUTPUT_BYTES - 256  # 预留 ok/tool/meta 包装
DEFAULT_TIMEOUT_SECONDS = 3.0
MIN_TIMEOUT_SECONDS = 0.01
MAX_TIMEOUT_SECONDS = 30.0
_EXECUTOR_WORKERS = 4

INVALID_ARGUMENTS = "INVALID_ARGUMENTS"
TOOL_NOT_FOUND = "TOOL_NOT_FOUND"
NOT_FOUND = "NOT_FOUND"
TIMEOUT = "TIMEOUT"
OUTPUT_TOO_LARGE = "OUTPUT_TOO_LARGE"
INTERNAL_ERROR = "INTERNAL_ERROR"

SEARCH_POINT_LIMIT = 8
CHUNK_TEXT_CHARS = 280
CHUNK_TITLE_CHARS = 120
MISTAKE_TEXT_CHARS = 300
MISTAKE_CAUSE_CHARS = 200
DUE_TITLE_CHARS = 80
STALE_DAYS = 14
MAX_WEAK_REASONS = 5
MAX_TOP_DUE = 5

_executor: ThreadPoolExecutor | None = None


class ToolError(Exception):
    """工具级失败：由 `call()` 转成结构化错误，不穿透为 HTTP 500。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class _ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SearchKnowledgePointsArgs(_ToolArgs):
    query: str = Field(min_length=1, max_length=200)
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)


class SearchChunksArgs(_ToolArgs):
    query: str = Field(min_length=1, max_length=200)
    knowledge_point_id: str | None = Field(default=None, min_length=1, max_length=64)
    limit: int = Field(default=5, ge=1, le=8)


class GetMasteryArgs(_ToolArgs):
    point_id: str = Field(min_length=1, max_length=64)


class GetMistakesArgs(_ToolArgs):
    point_id: str | None = Field(default=None, min_length=1, max_length=64)
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    limit: int = Field(default=10, ge=1, le=10)


class GetReviewDueArgs(_ToolArgs):
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)


# ---------------------------------------------------------------------------
# 只读工具实现（每个函数只 SELECT，用户范围必须显式传入）
# ---------------------------------------------------------------------------

def _clip(value: Any, limit: int) -> str:
    text = "" if value is None else str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _iso(stamp: datetime | None) -> str | None:
    if stamp is None:
        return None
    if stamp.tzinfo is not None:
        stamp = stamp.astimezone(timezone.utc).replace(tzinfo=None)
    return stamp.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def _owned_point(db: Session, user_id: str, point_id: str) -> KnowledgePoint:
    point = db.get(KnowledgePoint, point_id)
    if point is None or point.user_id != user_id:
        raise ToolError(NOT_FOUND, "未找到指定知识点")
    return point


def _owned_subject(db: Session, user_id: str, subject_id: str) -> Subject:
    subject = db.get(Subject, subject_id)
    if subject is None or subject.user_id != user_id:
        raise ToolError(NOT_FOUND, "未找到指定学科")
    return subject


def _course_titles(db: Session, user_id: str, point_ids: list[str]) -> dict[str, str]:
    """知识点 → 所属课程标题（经课时映射）；无课程或跨用户关联时缺省。"""
    if not point_ids:
        return {}
    rows = db.execute(
        select(LessonPoint.point_id, Course.title)
        .join(CourseLesson, CourseLesson.id == LessonPoint.lesson_id)
        .join(Course, and_(Course.id == CourseLesson.course_id, Course.user_id == user_id))
        .where(LessonPoint.point_id.in_(point_ids))
        .order_by(LessonPoint.point_id, CourseLesson.order_index, Course.id)
    )
    titles: dict[str, str] = {}
    for point_id, title in rows:
        titles.setdefault(point_id, _clip(title, CHUNK_TITLE_CHARS))
    return titles


def search_knowledge_points(db: Session, user_id: str,
                            args: SearchKnowledgePointsArgs) -> list[dict]:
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
    rows = db.execute(
        statement.order_by(rank, func.casefold(KnowledgePoint.name),
                           KnowledgePoint.id).limit(SEARCH_POINT_LIMIT)
    ).all()
    courses = _course_titles(db, user_id, [point.id for point, _ in rows])
    return [{
        "id": point.id,
        "name": point.name,
        "subject": subject_name,
        "course": courses.get(point.id),
        "stage": status_of(point),
    } for point, subject_name in rows]


def search_chunks(db: Session, user_id: str, args: SearchChunksArgs) -> list[dict]:
    document_ids: list[str] | None = None
    if args.knowledge_point_id is not None:
        point = _owned_point(db, user_id, args.knowledge_point_id)
        document_ids = [str(row) for row in points_document_ids(db, point)]
        if not document_ids:
            return []  # 空列表不能交给 retrieve，否则会退化为全库检索
    hits = retrieve(db, args.query, document_ids=document_ids, k=args.limit,
                    user_id=user_id)
    return [{
        "chunk_id": hit.chunk.id,
        "text": _clip(hit.chunk.text, CHUNK_TEXT_CHARS),
        "locator": _clip(hit.chunk.locator, CHUNK_TITLE_CHARS),
        "doc_title": _clip(hit.document_title, CHUNK_TITLE_CHARS),
    } for hit in hits]


def _mastery_evidence(db: Session, user_id: str,
                      point_id: str) -> tuple[int, int, datetime | None]:
    count, independent, last_at = db.execute(
        select(
            func.count(KnowledgeEvidence.id),
            func.sum(case((KnowledgeEvidence.independent.is_(True), 1), else_=0)),
            func.max(KnowledgeEvidence.created_at),
        ).where(KnowledgeEvidence.user_id == user_id,
                KnowledgeEvidence.knowledge_point_id == point_id)
    ).one()
    return int(count or 0), int(independent or 0), last_at


def get_mastery(db: Session, user_id: str, args: GetMasteryArgs) -> dict:
    point = _owned_point(db, user_id, args.point_id)
    evidence_count, independent_count, evidence_last_at = _mastery_evidence(
        db, user_id, point.id)
    stage = status_of(point)
    last_at = max((stamp for stamp in (evidence_last_at, point.last_activity_at)
                   if stamp is not None), default=None)
    reasons: list[str] = []
    if is_weak(point):
        reasons.append(f"掌握档位仍为「{stage}」")
        if point.wrong_count:
            reasons.append(f"知识点累计答错 {point.wrong_count} 次")
        if not evidence_count:
            reasons.append("尚无作答证据，档位仅来自初始状态")
        elif not independent_count:
            reasons.append("缺少独立作答证据，尚不能证明已掌握")
        if last_at is not None and now() - last_at > timedelta(days=STALE_DAYS):
            reasons.append(f"超过 {STALE_DAYS} 天没有新的学习记录")
    return {
        "stage": stage,
        "evidence_count": evidence_count,
        "last_at": _iso(last_at),
        "weak_reasons": reasons[:MAX_WEAK_REASONS],
    }


def _json_list_contains(column, value: str):
    """SQLite json_each 成员判断；point_ids 为 JSON 数组，NULL 视为不命中。"""
    elements = func.json_each(column).table_valued("value")
    return select(1).select_from(elements).where(
        elements.c.value == value).correlate(column.table).exists()


def _subject_point_ids(db: Session, user_id: str, subject_id: str):
    return select(KnowledgePoint.id).where(
        KnowledgePoint.user_id == user_id, KnowledgePoint.subject_id == subject_id)


def get_mistakes(db: Session, user_id: str, args: GetMistakesArgs) -> list[dict]:
    if args.point_id is None and args.subject_id is None:
        raise ToolError(INVALID_ARGUMENTS, "point_id 与 subject_id 至少提供一个")
    if args.point_id is not None:
        _owned_point(db, user_id, args.point_id)
    if args.subject_id is not None:
        _owned_subject(db, user_id, args.subject_id)
    statement = select(MistakeState).where(MistakeState.user_id == user_id)
    if args.point_id is not None:
        statement = statement.where(
            _json_list_contains(MistakeState.point_ids, args.point_id))
    if args.subject_id is not None:
        point_ids = _subject_point_ids(db, user_id, args.subject_id)
        elements = func.json_each(MistakeState.point_ids).table_valued("value")
        statement = statement.where(or_(
            MistakeState.subject_id == args.subject_id,
            select(1).select_from(elements).where(elements.c.value.in_(point_ids))
            .correlate(MistakeState).exists(),
        ))
    states = list(db.scalars(statement.order_by(
        MistakeState.updated_at.desc(), MistakeState.id.desc()).limit(args.limit)))
    if not states:
        return []
    question_ids = [state.question_id for state in states if state.question_id]
    stems = {row.id: row.stem for row in db.scalars(select(Question).where(
        Question.user_id == user_id, Question.id.in_(question_ids)))} if question_ids else {}
    wrong_counts: dict[str, int] = {}
    if question_ids:
        wrong_counts = {question_id: int(count) for question_id, count in db.execute(
            select(KnowledgeEvidence.question_id, func.count(KnowledgeEvidence.id))
            .where(KnowledgeEvidence.user_id == user_id,
                   KnowledgeEvidence.correct.is_(False),
                   KnowledgeEvidence.question_id.in_(question_ids))
            .group_by(KnowledgeEvidence.question_id))}
    items = []
    for state in states:
        snapshot = state.origin_snapshot or {}
        stem = snapshot.get("stem") or stems.get(state.question_id) or state.item_key
        # wrong_count = 错题轮次与同题错证计数的较大值：轮次覆盖规则，证据覆盖次数。
        wrong = max(int(state.cycle or 1), wrong_counts.get(state.question_id, 0))
        items.append({
            "question": _clip(stem, MISTAKE_TEXT_CHARS),
            "wrong_count": wrong,
            "error_cause": _clip(state.cause, MISTAKE_CAUSE_CHARS) if state.cause else None,
            "last_at": _iso(state.updated_at),
        })
    return items


def _due_titles(db: Session, user_id: str, items: list[Any]) -> dict[str, str]:
    titles: dict[str, str] = {}
    srs_ids = [item.id.split(":", 1)[1] for item in items if item.kind == "srs"]
    if srs_ids:
        for review_id, stem in db.execute(
            select(ReviewItem.id, Question.stem)
            .join(Question, Question.id == ReviewItem.question_id)
            .where(ReviewItem.user_id == user_id, Question.user_id == user_id,
                   ReviewItem.id.in_(srs_ids))
        ):
            titles[f"srs:{review_id}"] = _clip(stem, DUE_TITLE_CHARS)
    retention_ids = [item.id.split(":", 1)[1] for item in items if item.kind == "retention"]
    if retention_ids:
        for event in db.scalars(select(LearningEvent).where(
                LearningEvent.user_id == user_id, LearningEvent.id.in_(retention_ids))):
            detail = event.detail if isinstance(event.detail, dict) else {}
            titles[f"retention:{event.id}"] = _clip(detail.get("question"), DUE_TITLE_CHARS)
    # 复做到期 id 形如 redo:{mistake_id}:{cycle}，键必须与 DueItem.id 完全一致。
    redo_ids = [item.id.split(":")[1] for item in items if item.kind == "mistake_redo"]
    if redo_ids:
        states = list(db.scalars(select(MistakeState).where(
            MistakeState.user_id == user_id, MistakeState.id.in_(redo_ids))))
        question_ids = [state.question_id for state in states if state.question_id]
        stems = {row.id: row.stem for row in db.scalars(select(Question).where(
            Question.user_id == user_id, Question.id.in_(question_ids)))} if question_ids else {}
        for state in states:
            snapshot = state.origin_snapshot or {}
            titles[f"redo:{state.id}:{int(state.cycle or 1)}"] = _clip(
                snapshot.get("stem") or stems.get(state.question_id) or state.item_key,
                DUE_TITLE_CHARS)
    return titles


def get_review_due(db: Session, user_id: str, args: GetReviewDueArgs) -> dict:
    items = due_reviews(db, user_id, subject_id=args.subject_id)
    top = items[:MAX_TOP_DUE]
    titles = _due_titles(db, user_id, top)
    return {
        "count": len(items),
        "top5": [{**item.to_dict(), "title": titles.get(item.id)} for item in top],
    }


@dataclass
class Tool:
    name: str
    description: str
    args_model: type[_ToolArgs]
    handler: Callable[..., Any]


TOOLS: dict[str, Tool] = {
    "search_knowledge_points": Tool(
        "search_knowledge_points", "按关键词检索当前用户的知识点，返回学科/课程/六档",
        SearchKnowledgePointsArgs, search_knowledge_points),
    "search_chunks": Tool(
        "search_chunks", "检索资料原文片段（可限定知识点），返回可溯源定位",
        SearchChunksArgs, search_chunks),
    "get_mastery": Tool(
        "get_mastery", "读取单个知识点的六档、证据数、最近活动与薄弱原因",
        GetMasteryArgs, get_mastery),
    "get_mistakes": Tool(
        "get_mistakes", "读取指定知识点或学科下的错题、错因与轮次",
        GetMistakesArgs, get_mistakes),
    "get_review_due": Tool(
        "get_review_due", "读取当前用户三类到期事实的数量与最紧急 5 条",
        GetReviewDueArgs, get_review_due),
}


def specs() -> list[dict]:
    """工具清单：名称、说明与参数 JSON Schema（供运行时/调试对齐）。"""
    return [{
        "name": tool.name,
        "description": tool.description,
        "arguments": tool.args_model.model_json_schema(),
    } for tool in TOOLS.values()]


# ---------------------------------------------------------------------------
# 执行器：schema 校验、用户隔离、超时、体积上限、结构化错误、审计
# ---------------------------------------------------------------------------

def _worker_pool() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=_EXECUTOR_WORKERS,
                                       thread_name_prefix="ai-tool")
    return _executor


def _session_factory():
    from ..db import SessionLocal  # 延迟导入：测试会替换 SessionLocal
    return SessionLocal


def _validation_message(exc: ValidationError) -> str:
    error = exc.errors()[0]
    location = ".".join(str(part) for part in error.get("loc", ())) or "参数"
    kind = str(error.get("type", ""))
    if kind == "missing":
        return f"缺少必填参数：{location}"
    if kind in {"string_too_short", "too_short"}:
        return f"参数不能为空：{location}"
    if kind in {"string_too_long", "too_long"}:
        return f"参数超出长度上限：{location}"
    if kind == "extra_forbidden":
        return f"不支持的参数：{location}"
    if kind in {"int_parsing", "int_type", "string_type", "float_parsing", "bool_type"}:
        return f"参数类型不正确：{location}"
    if kind in {"greater_than_equal", "less_than_equal", "greater_than", "less_than"}:
        return f"参数超出允许范围：{location}"
    return f"参数不合法：{location}"


def _normalize_timeout(timeout: float | None) -> float:
    if timeout is None:
        return DEFAULT_TIMEOUT_SECONDS
    return max(MIN_TIMEOUT_SECONDS, min(float(timeout), MAX_TIMEOUT_SECONDS))


def _hash_args(arguments: Any) -> str:
    try:
        payload = json.dumps(arguments, ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        payload = repr(arguments)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _encode_size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, default=str).encode("utf-8"))


def _trim_longest_list(value: Any) -> bool:
    """递归裁掉字典里最长的列表尾部一项；返回是否有改动。"""
    if isinstance(value, list):
        if not value:
            return False
        value.pop()
        return True
    if isinstance(value, dict):
        candidates = [key for key, item in value.items() if isinstance(item, list) and item]
        if not candidates:
            return False
        key = max(candidates, key=lambda name: _encode_size(value[name]))
        return _trim_longest_list(value[key])
    return False


def _bounded(data: Any) -> Any:
    """兜底裁剪：工具自身已限长，这里只防未来新增字段意外撑破 8KB。"""
    for _ in range(128):
        if _encode_size(data) <= MAX_DATA_BYTES:
            return data
        if not _trim_longest_list(data):
            return data
    return data


def _execute(tool: Tool, args: _ToolArgs, user_id: str,
             session_factory=None) -> Any:
    factory = session_factory or _session_factory()
    with factory() as session:
        try:
            return tool.handler(session, user_id, args)
        except ToolError:
            raise
        except HTTPException as exc:
            code = NOT_FOUND if exc.status_code == 404 else (
                INVALID_ARGUMENTS if exc.status_code in {400, 422} else INTERNAL_ERROR)
            message = exc.detail.get("message") if isinstance(exc.detail, dict) else str(exc.detail)
            raise ToolError(code, message or "工具请求不合法") from None


def _audit(*, tool: str, user_id: str, args_hash: str, started: float,
           ok: bool, result_size: int, code: str | None = None) -> None:
    record = {
        "tool": tool, "user_id": user_id, "args_hash": args_hash, "ok": ok,
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        "result_size": result_size,
    }
    if code is not None:
        record["error"] = code
    _LOGGER.info("ai_tool_call %s", json.dumps(record, ensure_ascii=False, sort_keys=True))


def _failure(name: str, started: float, code: str, message: str,
             args_hash: str = "", user_id: str = "") -> dict:
    _audit(tool=name, user_id=user_id, args_hash=args_hash, started=started,
           ok=False, result_size=0, code=code)
    return {
        "ok": False,
        "tool": name,
        "error": {"code": code, "message": message},
        "meta": {"duration_ms": round((time.perf_counter() - started) * 1000, 2)},
    }


def call(name: str, arguments: Any, *, user_id: str,
         timeout: float | None = DEFAULT_TIMEOUT_SECONDS,
         session_factory=None) -> dict:
    """执行一个只读工具；任何失败都返回结构化错误，不向调用方抛异常。"""
    started = time.perf_counter()
    args_hash = _hash_args(arguments)
    tool = TOOLS.get(name)
    if tool is None:
        return _failure(str(name), started, TOOL_NOT_FOUND, "未找到指定 AI 工具",
                        args_hash, user_id)
    try:
        args = tool.args_model.model_validate(arguments)
    except ValidationError as exc:
        return _failure(name, started, INVALID_ARGUMENTS, _validation_message(exc),
                        args_hash, user_id)
    try:
        effective_timeout = _normalize_timeout(timeout)
    except (TypeError, ValueError):
        effective_timeout = DEFAULT_TIMEOUT_SECONDS
    future = _worker_pool().submit(_execute, tool, args, user_id, session_factory)
    try:
        data = future.result(timeout=effective_timeout)
    except FuturesTimeout:
        future.cancel()
        return _failure(name, started, TIMEOUT, "工具执行超时，请稍后重试",
                        args_hash, user_id)
    except ToolError as exc:
        return _failure(name, started, exc.code, exc.message, args_hash, user_id)
    except Exception:  # noqa: BLE001 — 工具失败必须结构化，不能冒泡成 500
        _LOGGER.exception("AI 工具执行失败: %s", name)
        return _failure(name, started, INTERNAL_ERROR, "工具执行失败，未取到结果",
                        args_hash, user_id)
    data = _bounded(data)
    duration = round((time.perf_counter() - started) * 1000, 2)
    result_size = _encode_size(data)
    envelope = {
        "ok": True,
        "tool": name,
        "data": data,
        "meta": {"duration_ms": duration, "bytes": result_size},
    }
    if _encode_size(envelope) > MAX_OUTPUT_BYTES:
        return _failure(name, started, OUTPUT_TOO_LARGE,
                        "工具输出超过 8KB 上限，已拒绝返回", args_hash, user_id)
    _audit(tool=name, user_id=user_id, args_hash=args_hash, started=started,
           ok=True, result_size=result_size)
    return envelope
