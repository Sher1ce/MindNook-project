"""R7 M1：三类到期事实（SRS / 延迟复测 / 错题复做）的只读归一化服务（shared 域）。

依据 docs/design/r7-entry-convergence.md §3。本模块只做归一化、同用户归属检查、
时间判定和稳定标识：不调用 router、不启动 LLM、不写数据库，也没有 quota /
limit / minutes 配额或截断；跨类型合并与执行判定属于计划编排（M2）。

- 公开入口 ``due_reviews(db, user, subject_id=None, kinds=None, *, as_of=None)``
  返回统一七字段 DueItem 列表；``scan_due(...)`` 额外暴露只读诊断 issues。
- 时间口径：数据库无时区时间按 UTC 解释；``as_of`` 默认为单次捕获的 UTC now。
- 诊断只说明问题（invalid_schedule / source_missing / source_mismatch），
  不回显答案、不修改 JSON、不写审计行；原始记录保持不变。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session, aliased

from ...models import (
    Chapter,
    Course,
    Document,
    KnowledgePoint,
    KnowledgePointQuestion,
    LearningEvent,
    LectureBlock,
    LessonPoint,
    MistakeState,
    Question,
    ReviewItem,
    Subject,
    now,
)
from .review_queue import is_due

KINDS = ("srs", "retention", "mistake_redo")
KIND_RANK = {kind: index for index, kind in enumerate(KINDS)}
REASONS = {
    "srs": "间隔复习已到期",
    "retention": "讲义延迟复测已到期",
    "mistake_redo": "订正后等待期已结束",
}
PRIORITY_CAP_DAYS = 365


@dataclass(frozen=True)
class DueItem:
    """公共到期事实契约（设计 §3.2 七字段）。"""

    id: str
    kind: str
    subject_id: str | None
    knowledge_point_id: str | None
    due_at: str
    priority: int
    reason: str

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "subject_id": self.subject_id,
            "knowledge_point_id": self.knowledge_point_id,
            "due_at": self.due_at,
            "priority": self.priority,
            "reason": self.reason,
        }


@dataclass
class ScanResult:
    """归一化结果：公开列表 + 只读诊断（供 plan 层决定 deferred）。"""

    items: list[DueItem]
    issues: list[dict]


# ---------------------------------------------------------------------------
# 参数归一化
# ---------------------------------------------------------------------------

def _user_id(user) -> str:
    identifier = user if isinstance(user, str) else getattr(user, "user_id", None)
    if not identifier:
        raise HTTPException(422, detail={"code": "MISSING_USER_ID",
                                         "message": "缺少用户上下文"})
    return identifier


def _utc(stamp: datetime) -> datetime:
    if stamp.tzinfo is not None:
        return stamp.astimezone(timezone.utc).replace(tzinfo=None)
    return stamp


def _as_of(as_of: datetime | None) -> datetime:
    """单次捕获的 UTC 时刻；一次计划构建只取一次。"""
    return _utc(as_of if as_of is not None else now())


def _iso(stamp: datetime) -> str:
    return _utc(stamp).replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def _priority(as_of: datetime, due: datetime) -> int:
    """仅表示逾期整天数（解释性数据），不是掌握度，不替代默认排序。"""
    return min(PRIORITY_CAP_DAYS, max(0, int((as_of - _utc(due)).total_seconds() // 86400)))


def _validate_kinds(kinds) -> set[str]:
    if kinds is None:
        return set(KINDS)
    requested = set(kinds)
    unknown = sorted(requested - set(KINDS))
    if unknown:
        raise HTTPException(422, detail={"code": "INVALID_DUE_KIND",
                                         "message": f"未知的到期类型: {unknown}"})
    return requested


def _issue(kind: str, source_id: str, reason_code: str, subject_id: str | None) -> dict:
    """诊断条目：不回显答案，不写审计行。"""
    return {"kind": kind, "source_id": source_id,
            "reason_code": reason_code, "subject_id": subject_id}


def _owned_subject_ids(db: Session, user_id: str, identifiers: set[str]) -> set[str]:
    if not identifiers:
        return set()
    return set(db.scalars(select(Subject.id).where(
        Subject.id.in_(identifiers), Subject.user_id == user_id)))


def _owned_point_ids(db: Session, user_id: str, identifiers: set[str]) -> set[str]:
    if not identifiers:
        return set()
    return set(db.scalars(select(KnowledgePoint.id).where(
        KnowledgePoint.id.in_(identifiers), KnowledgePoint.user_id == user_id)))


def _parse_due(value) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return _utc(stamp)


# ---------------------------------------------------------------------------
# 批量加载（避免逐候选 N+1）
# ---------------------------------------------------------------------------

def _blocks_with_courses(db: Session, block_ids: set[str]) -> dict[str, tuple[LectureBlock, Course]]:
    mapping: dict[str, tuple[LectureBlock, Course]] = {}
    if not block_ids:
        return mapping
    for block, course in db.execute(select(LectureBlock, Course).join(
        Course, Course.id == LectureBlock.course_id,
    ).where(LectureBlock.id.in_(block_ids))):
        mapping[block.id] = (block, course)
    return mapping


def _lesson_points(db: Session, lesson_ids: set[str]) -> dict[str, list[str]]:
    mapping: dict[str, list[str]] = {}
    if not lesson_ids:
        return mapping
    for row in db.scalars(select(LessonPoint).where(
        LessonPoint.lesson_id.in_(lesson_ids),
    ).order_by(LessonPoint.lesson_id, LessonPoint.order_index, LessonPoint.point_id)):
        mapping.setdefault(row.lesson_id, []).append(row.point_id)
    return mapping


def _block_questions(block: LectureBlock) -> list[dict]:
    rows = block.questions or []
    if isinstance(rows, str):
        try:
            rows = json.loads(rows)
        except ValueError:
            rows = []
    if isinstance(rows, dict):
        rows = rows.get("questions") or []
    return [row for row in rows if isinstance(row, dict)]


def _primary_points(db: Session, user_id: str, question_ids: set[str]) -> dict[str, str]:
    """points_for_question 的批量等价：稳定 (created_at, id) 顺序取第一个点。"""
    mapping: dict[str, str] = {}
    if not question_ids:
        return mapping
    rows = db.execute(select(KnowledgePointQuestion.question_id, KnowledgePoint.id).join(
        KnowledgePoint, KnowledgePoint.id == KnowledgePointQuestion.knowledge_point_id,
    ).where(
        KnowledgePointQuestion.question_id.in_(question_ids),
        KnowledgePoint.user_id == user_id,
    ).order_by(KnowledgePoint.created_at, KnowledgePoint.id)).all()
    for question_id, point_id in rows:
        mapping.setdefault(question_id, point_id)
    return mapping


# ---------------------------------------------------------------------------
# srs：本用户 ReviewItem + 本用户 Question，沿用 is_due 的日内两次上限
# ---------------------------------------------------------------------------

def _srs_rows(db: Session, user_id: str, subject_id: str | None) -> list:
    """与 review_queue.review_rows 同形的用户参数化查询：章节 → 题源文档 /
    复习文档 → 文档章节回退，并逐关联验证用户归属。"""
    source = aliased(Document)
    chapter = aliased(Chapter)
    doc_chapter = aliased(Chapter)
    subject_key = func.coalesce(chapter.subject_id, source.subject_id,
                                doc_chapter.subject_id)
    query = (select(ReviewItem, Question, Subject.id)
             .join(Question, Question.id == ReviewItem.question_id)
             .outerjoin(chapter, and_(chapter.id == Question.chapter_id,
                                      chapter.user_id == user_id))
             .outerjoin(source, and_(
                 source.id == func.coalesce(Question.source_document_id,
                                            ReviewItem.document_id),
                 source.user_id == user_id))
             .outerjoin(doc_chapter, and_(doc_chapter.id == source.chapter_id,
                                          doc_chapter.user_id == user_id))
             .outerjoin(Subject, and_(Subject.id == subject_key,
                                      Subject.user_id == user_id))
             .where(ReviewItem.user_id == user_id, Question.user_id == user_id))
    if subject_id is not None:
        query = query.where(Subject.id == subject_id)
    return db.execute(query.order_by(ReviewItem.due_at, ReviewItem.id)).all()


def _scan_srs(db: Session, user_id: str, subject_id: str | None,
              stamp: datetime) -> list[tuple]:
    rows = _srs_rows(db, user_id, subject_id)
    points = _primary_points(db, user_id, {question.id for _, question, _ in rows})
    out = []
    for item, question, resolved_subject in rows:
        if not is_due(item, stamp):
            continue
        out.append((item.due_at, KIND_RANK["srs"], f"srs:{item.id}",
                    DueItem(id=f"srs:{item.id}", kind="srs",
                            subject_id=resolved_subject,
                            knowledge_point_id=points.get(question.id),
                            due_at=_iso(item.due_at),
                            priority=_priority(stamp, item.due_at),
                            reason=REASONS["srs"])))
    return out


# ---------------------------------------------------------------------------
# retention：排期 check 事件；课堂检查判别在前，坏排期进诊断
# ---------------------------------------------------------------------------

def _classroom_check(detail: dict) -> bool:
    """课堂 checkpoint check 判别必须在前：answer 非空 / checkpoint_id / result。"""
    if "checkpoint_id" in detail or "result" in detail:
        return True
    return "answer" in detail and detail.get("answer") is not None


def _retention_point(event: LearningEvent, detail: dict, block: LectureBlock,
                     owned_points: set[str],
                     lesson_points: dict[str, list[str]]) -> str | None:
    """优先顶层 knowledge_point_id，其次 detail 显式 ID，再按块内同题显式映射 /
    唯一 lesson_points 解析；歧义不猜，返回 None。"""
    for candidate in (event.knowledge_point_id, detail.get("knowledge_point_id")):
        if candidate and str(candidate) in owned_points:
            return str(candidate)
    question_id = event.question_id or detail.get("question_id")
    if question_id:
        for row in _block_questions(block):
            if str(row.get("id") or row.get("question_id") or "") == str(question_id):
                point = row.get("knowledge_point_id")
                if point and str(point) in owned_points:
                    return str(point)
                break
    bucket = lesson_points.get(block.lesson_id)
    if bucket is not None and len(bucket) == 1 and bucket[0] in owned_points:
        return bucket[0]
    return None


def _scan_retention(db: Session, user_id: str, subject_id: str | None,
                    stamp: datetime, issues: list[dict]) -> list[tuple]:
    events = list(db.scalars(select(LearningEvent).where(
        LearningEvent.user_id == user_id, LearningEvent.kind == "check",
    ).order_by(LearningEvent.created_at, LearningEvent.id)))
    answered = {row for row in db.scalars(select(
        LearningEvent.detail["check_event_id"].as_string(),
    ).where(LearningEvent.user_id == user_id,
            LearningEvent.kind == "retention")) if row}
    candidate_blocks = {event.block_id for event in events if event.block_id}
    candidate_blocks |= {str(event.detail.get("block_id")) for event in events
                         if isinstance(event.detail, dict)
                         and event.detail.get("block_id")}
    blocks = _blocks_with_courses(db, candidate_blocks)
    lesson_points = _lesson_points(db, {block.lesson_id for block, _ in blocks.values()})
    subject_candidates = {event.subject_id for event in events if event.subject_id}
    subject_candidates |= {course.subject_id for _, course in blocks.values()
                           if course.subject_id}
    owned_subjects = _owned_subject_ids(db, user_id, subject_candidates)
    point_candidates = {event.knowledge_point_id for event in events
                        if event.knowledge_point_id}
    point_candidates |= {str(event.detail.get("knowledge_point_id")) for event in events
                         if isinstance(event.detail, dict)
                         and event.detail.get("knowledge_point_id")}
    for block, _ in blocks.values():
        point_candidates |= {str(row.get("knowledge_point_id"))
                             for row in _block_questions(block)
                             if row.get("knowledge_point_id")}
    point_candidates |= {point_id for bucket in lesson_points.values()
                         for point_id in bucket}
    owned_points = _owned_point_ids(db, user_id, point_candidates)

    out = []
    for event in events:
        detail = event.detail
        if not isinstance(detail, dict):
            continue
        if _classroom_check(detail):
            continue
        if "question" not in detail and "due_at" not in detail:
            continue
        due = _parse_due(detail.get("due_at"))
        question = detail.get("question")
        if due is None or not isinstance(question, str) or not question.strip():
            issues.append(_issue("retention", event.id, "invalid_schedule",
                                 event.subject_id))
            continue
        if due > stamp:
            continue
        if event.id in answered:
            continue
        block_entry = blocks.get(event.block_id) or blocks.get(str(detail.get("block_id")))
        resolved_subject = (event.subject_id if event.subject_id in owned_subjects
                            else None)
        if subject_id is not None and resolved_subject != subject_id:
            continue
        if block_entry is None:
            # 缺块：保留事实并进入诊断，不静默归零。
            issues.append(_issue("retention", event.id, "source_missing",
                                 resolved_subject))
            out.append((due, KIND_RANK["retention"], f"retention:{event.id}",
                        DueItem(id=f"retention:{event.id}", kind="retention",
                                subject_id=resolved_subject,
                                knowledge_point_id=None,
                                due_at=_iso(due), priority=_priority(stamp, due),
                                reason=REASONS["retention"])))
            continue
        block, course = block_entry
        if course.user_id != user_id:
            issues.append(_issue("retention", event.id, "source_mismatch",
                                 resolved_subject))
            out.append((due, KIND_RANK["retention"], f"retention:{event.id}",
                        DueItem(id=f"retention:{event.id}", kind="retention",
                                subject_id=resolved_subject,
                                knowledge_point_id=None,
                                due_at=_iso(due), priority=_priority(stamp, due),
                                reason=REASONS["retention"])))
            continue
        if resolved_subject is None and course.subject_id in owned_subjects:
            resolved_subject = course.subject_id
        if subject_id is not None and resolved_subject != subject_id:
            continue
        out.append((due, KIND_RANK["retention"], f"retention:{event.id}",
                    DueItem(id=f"retention:{event.id}", kind="retention",
                            subject_id=resolved_subject,
                            knowledge_point_id=_retention_point(
                                event, detail, block, owned_points, lesson_points),
                            due_at=_iso(due), priority=_priority(stamp, due),
                            reason=REASONS["retention"])))
    return out


# ---------------------------------------------------------------------------
# mistake_redo：corrected 且 redo_at 到期的复做候选；保留 cycle，不截断
# ---------------------------------------------------------------------------

def _scan_redo(db: Session, user_id: str, subject_id: str | None,
               stamp: datetime, issues: list[dict]) -> list[tuple]:
    states = list(db.scalars(select(MistakeState).where(
        MistakeState.user_id == user_id, MistakeState.status == "corrected",
        MistakeState.redo_at.is_not(None), MistakeState.redo_at <= stamp,
    ).order_by(MistakeState.redo_at, MistakeState.id)))
    if not states:
        return []
    question_ids = {state.question_id for state in states if state.question_id}
    questions = {row.id: row for row in db.scalars(select(Question).where(
        Question.id.in_(question_ids)))} if question_ids else {}
    blocks = _blocks_with_courses(db, {state.block_id for state in states
                                       if state.block_id})
    owned_subjects = _owned_subject_ids(
        db, user_id, {state.subject_id for state in states if state.subject_id})
    owned_points = _owned_point_ids(
        db, user_id, {str(point) for state in states
                      for point in (state.point_ids or []) if point})

    out = []
    for state in states:
        resolved_subject = (state.subject_id if state.subject_id in owned_subjects
                            else None)
        if subject_id is not None and resolved_subject != subject_id:
            continue
        # 损坏或跨用户题源禁止执行并进入诊断；事实本身仍保留。
        if state.question_id:
            question = questions.get(state.question_id)
            if question is None:
                issues.append(_issue("mistake_redo", state.id, "source_missing",
                                     resolved_subject))
            elif question.user_id != user_id:
                issues.append(_issue("mistake_redo", state.id, "source_mismatch",
                                     resolved_subject))
        if state.block_id:
            block_entry = blocks.get(state.block_id)
            if block_entry is None:
                issues.append(_issue("mistake_redo", state.id, "source_missing",
                                     resolved_subject))
            elif block_entry[1].user_id != user_id:
                issues.append(_issue("mistake_redo", state.id, "source_mismatch",
                                     resolved_subject))
        if not state.question_id and not state.block_id:
            issues.append(_issue("mistake_redo", state.id, "source_missing",
                                 resolved_subject))
        cycle = state.cycle or 1
        point_ids = [str(point) for point in (state.point_ids or []) if point]
        primary = point_ids[0] if point_ids and point_ids[0] in owned_points else None
        due = _utc(state.redo_at)
        out.append((due, KIND_RANK["mistake_redo"],
                    f"redo:{state.id}:{cycle}",
                    DueItem(id=f"redo:{state.id}:{cycle}", kind="mistake_redo",
                            subject_id=resolved_subject,
                            knowledge_point_id=primary,
                            due_at=_iso(due), priority=_priority(stamp, due),
                            reason=REASONS["mistake_redo"])))
    return out


# ---------------------------------------------------------------------------
# 公开入口
# ---------------------------------------------------------------------------

def scan_due(db: Session, user, subject_id: str | None = None, kinds=None, *,
             as_of: datetime | None = None) -> ScanResult:
    """归一化三类到期事实并返回列表与只读诊断。

    ``kinds=None`` 等于三类全选；空集合返回空列表；非法 kind 抛 422
    INVALID_DUE_KIND；指定他人 / 不存在学科抛 404。列表稳定排序为
    ``(due_at ASC, kind_rank ASC, id ASC)``。
    """
    user_id = _user_id(user)
    requested = _validate_kinds(kinds)
    if not requested:
        return ScanResult([], [])
    if subject_id is not None:
        owned = db.scalar(select(Subject.id).where(
            Subject.id == subject_id, Subject.user_id == user_id))
        if owned is None:
            raise HTTPException(404, detail={"code": "SUBJECT_NOT_FOUND",
                                             "message": "未找到指定记录"})
    stamp = _as_of(as_of)
    rows: list[tuple] = []
    issues: list[dict] = []
    if "srs" in requested:
        rows.extend(_scan_srs(db, user_id, subject_id, stamp))
    if "retention" in requested:
        rows.extend(_scan_retention(db, user_id, subject_id, stamp, issues))
    if "mistake_redo" in requested:
        rows.extend(_scan_redo(db, user_id, subject_id, stamp, issues))
    rows.sort(key=lambda row: (row[0], row[1], row[2]))
    return ScanResult([row[3] for row in rows], issues)


def due_reviews(db: Session, user, subject_id: str | None = None, kinds=None, *,
                as_of: datetime | None = None) -> list[DueItem]:
    """统一业务签名 due_reviews(user, subject_id, kinds)；db 为显式会话依赖。

    只读、不扣配额、不截断、不按分钟预算筛选；跨类型合并与执行判定留给计划编排。
    """
    return scan_due(db, user, subject_id=subject_id, kinds=kinds, as_of=as_of).items
