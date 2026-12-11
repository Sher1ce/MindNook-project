"""知域：Q10 热力图 / 弱项数据（决策 §24），供热力图与学科档案页共用一套口径。

两个只读入口：
* `mastery_overview(db, user_id)`：按学科返回六档计数与比例、已掌握数、
  近期（14 天）有证据的知识点数；分母为 0 时比例固定 0.0，绝不产生 NaN。
* `weak_by_subject(db, user_id, per_subject)`：按学科分组，每科最多 N 条真薄弱
  （有证据、非"没接触过"，且错题≥1 或档位≤能跟做），按"错题数 × 近期性"排序；
  另给全局 `pending_learn_count`（没接触过）供"待学"引导。

已掌握 = 后三档（能独立做/熟练稳定/能讲明白）计数，整数；错因统一投影为
shared `ai_contract.SafeErrorEnum`，与 AI 工具层/复习页同一口径。
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from ..review.mistake_states import ERROR_TAG_LABELS, ERROR_TAGS, resolve_error_tag
from ...models import (
    Course,
    CourseLesson,
    KnowledgeEvidence,
    KnowledgePoint,
    LessonPoint,
    MistakeState,
    Subject,
    now,
)
from ..agent.ai_contract import SAFE_ERRORS, safe_error_code
from .knowledge import grouped_progress
from .knowledge_evidence import STATUSES
from .mastery_policy import status_of

MASTERED_STAGES = STATUSES[3:]
STAGE_ORDER = {stage: index for index, stage in enumerate(STATUSES)}
RECENT_DAYS = 14
_UNASSIGNED_NAME = "未归属学科"
_CAUSE_LABELS = {"concept": "概念", "step": "步骤", "condition": "条件",
                 "method": "方法", "calculation": "计算", "unknown": "其他"}


def _iso(stamp: datetime | None) -> str | None:
    if stamp is None:
        return None
    if stamp.tzinfo is not None:
        stamp = stamp.astimezone(timezone.utc).replace(tzinfo=None)
    return stamp.replace(tzinfo=timezone.utc).isoformat()


def _ratio(count: int, total: int) -> float:
    return round(count / total, 4) if total else 0.0


def _recency_weight(stamp: datetime | None, reference: datetime) -> float:
    if stamp is None:
        return 0.0
    age = (reference - stamp).total_seconds()
    if age <= 7 * 86400:
        return 1.0
    if age <= 14 * 86400:
        return 0.75
    if age <= 30 * 86400:
        return 0.5
    return 0.25


def _evidence_stats(db: Session, user_id: str) -> dict[str, dict]:
    """每个知识点的去重证据统计（一次聚合查询）。"""
    end = now()
    recent_cutoff = end - timedelta(days=RECENT_DAYS)
    rows = db.execute(
        select(
            KnowledgeEvidence.knowledge_point_id,
            func.count(KnowledgeEvidence.id),
            func.sum(case((KnowledgeEvidence.correct.is_(False), 1), else_=0)),
            func.max(KnowledgeEvidence.created_at),
            func.sum(case((KnowledgeEvidence.created_at >= recent_cutoff, 1), else_=0)),
        ).where(KnowledgeEvidence.user_id == user_id)
        .group_by(KnowledgeEvidence.knowledge_point_id)
    )
    return {point_id: {"count": int(count or 0), "wrong": int(wrong or 0),
                       "last_at": last_at, "recent": int(recent or 0)}
            for point_id, count, wrong, last_at, recent in rows}


def _causes_by_point(db: Session, user_id: str) -> tuple[dict[str, list], dict[str, list[str]]]:
    rows = db.execute(select(MistakeState.point_ids, MistakeState.cause, MistakeState.error_tag).where(
        MistakeState.user_id == user_id,
        MistakeState.cause.is_not(None) | MistakeState.error_tag.is_not(None),
    ))
    causes: dict[str, list] = defaultdict(list)
    tags: dict[str, list[str]] = defaultdict(list)
    for point_ids, cause, error_tag in rows:
        resolved = resolve_error_tag(error_tag, cause)
        for point_id in point_ids or []:
            key = str(point_id)
            if cause is not None:
                causes[key].append(cause)
            tags[key].append(resolved)
    return causes, tags


def _error_tag_stats(tags: list[str] | None) -> list[dict]:
    if not tags:
        return []
    counts = Counter(tags)
    ordered = sorted(counts.items(), key=lambda item: (-item[1], ERROR_TAGS.index(item[0])))
    return [{"tag": tag, "label": ERROR_TAG_LABELS[tag], "count": count} for tag, count in ordered]


def _cause_summary(causes: list) -> str | None:
    if not causes:
        return None
    counts = Counter(safe_error_code(cause) for cause in causes)
    ordered = sorted(counts.items(),
                     key=lambda item: (-item[1], SAFE_ERRORS.index(item[0])))
    return "、".join(f"{_CAUSE_LABELS[code]} {count} 次"
                     for code, count in ordered[:2])


def _course_titles(db: Session, user_id: str, point_ids: list[str]) -> dict[str, str]:
    if not point_ids:
        return {}
    rows = db.execute(
        select(LessonPoint.point_id, Course.title)
        .join(CourseLesson, CourseLesson.id == LessonPoint.lesson_id)
        .join(Course, and_(Course.id == CourseLesson.course_id, Course.user_id == user_id))
        .where(LessonPoint.point_id.in_(point_ids))
        .order_by(LessonPoint.point_id, Course.created_at, CourseLesson.order_index,
                  CourseLesson.id)
    )
    titles: dict[str, str] = {}
    for point_id, title in rows:
        titles.setdefault(point_id, title)
    return titles


def _subjects(db: Session, user_id: str) -> list[Subject]:
    return list(db.scalars(select(Subject).where(Subject.user_id == user_id).order_by(
        Subject.created_at, Subject.id)))


def _points(db: Session, user_id: str) -> list[KnowledgePoint]:
    return list(db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == user_id).order_by(
        KnowledgePoint.created_at, KnowledgePoint.id)))


def _new_group(subject_id: str | None, subject_name: str) -> dict:
    counts = {stage: 0 for stage in STATUSES}
    return {"subject_id": subject_id, "subject_name": subject_name, "total": 0,
            "counts": counts, "ratios": {stage: 0.0 for stage in STATUSES},
            "mastered": 0, "changed_recently": 0}


def mastery_overview(db: Session, user_id: str) -> dict:
    """六档计数/比例 + 已掌握数 + 近 14 天有证据的知识点数。"""
    subjects = _subjects(db, user_id)
    groups = {subject.id: _new_group(subject.id, subject.name) for subject in subjects}
    unassigned = _new_group(None, _UNASSIGNED_NAME)
    has_unassigned = False
    evidence = _evidence_stats(db, user_id)
    for point, point_ids in grouped_progress(db, _points(db, user_id)):
        group = groups.get(point.subject_id) or unassigned
        has_unassigned = has_unassigned or group is unassigned
        stage = status_of(point)
        group["counts"][stage] += 1
        group["total"] += 1
        if stage in MASTERED_STAGES:
            group["mastered"] += 1
        if any(evidence.get(point_id, {}).get("recent") for point_id in point_ids):
            group["changed_recently"] += 1
    ordered = list(groups.values()) + ([unassigned] if has_unassigned else [])
    for group in ordered:
        group["ratios"] = {stage: _ratio(group["counts"][stage], group["total"])
                           for stage in STATUSES}
    summary = {
        "total": sum(group["total"] for group in ordered),
        "mastered": sum(group["mastered"] for group in ordered),
        "changed_recently": sum(group["changed_recently"] for group in ordered),
        "pending_learn": sum(group["counts"][STATUSES[0]] for group in ordered),
    }
    return {"subjects": ordered, "summary": summary}


def _is_weak(stage: str, wrong_count: int) -> bool:
    """真薄弱：有证据（调用方保证）且非没接触过；错题≥1 或档位≤能跟做。"""
    if stage == STATUSES[0]:
        return False
    return wrong_count >= 1 or STAGE_ORDER[stage] <= 2


def weak_by_subject(db: Session, user_id: str, per_subject: int = 3,
                    *, include_error_tags: bool = False) -> dict:
    per_subject = max(1, min(int(per_subject), 10))
    subjects = _subjects(db, user_id)
    subject_names = {subject.id: subject.name for subject in subjects}
    groups: dict[str | None, dict] = {}
    evidence = _evidence_stats(db, user_id)
    causes, tags_by_point = _causes_by_point(db, user_id)
    reference = now()
    candidates: dict[str | None, list[tuple]] = defaultdict(list)
    pending = 0
    for point, point_ids in grouped_progress(db, _points(db, user_id)):
        stage = status_of(point)
        if stage == STATUSES[0]:
            pending += 1
        stats = [evidence[point_id] for point_id in point_ids if point_id in evidence]
        if not stats:
            continue  # 无证据不入弱项
        wrong_count = max(int(point.wrong_count or 0), sum(item["wrong"] for item in stats))
        if not _is_weak(stage, wrong_count):
            continue
        last_at = max((item["last_at"] for item in stats if item["last_at"]), default=point.last_activity_at)
        recency = _recency_weight(last_at, reference)
        key = point.subject_id if point.subject_id in subject_names else None
        candidates[key].append((-(wrong_count * recency), -(last_at.timestamp()
                                                           if last_at else 0.0),
                                point.id, point, stage, wrong_count, last_at, point_ids))
    weak_ids = [point_id for rows in candidates.values() for item in rows for point_id in item[7]]
    courses = _course_titles(db, user_id, weak_ids)
    for key, rows in candidates.items():
        rows.sort(key=lambda item: item[:3])
        name = subject_names.get(key, _UNASSIGNED_NAME)
        group = groups.get(key)
        if group is None:
            group = {"subject_id": key, "subject_name": name,
                     "total_weak": 0, "items": []}
            groups[key] = group
        group["total_weak"] = len(rows)
        group_tags: list[str] = []
        for _, _, _, point, stage, wrong_count, last_at, point_ids in rows[:per_subject]:
            item = {
                "point_id": point.id,
                "name": point.name,
                "subject": name,
                "course": next((courses[point_id] for point_id in point_ids if point_id in courses), None),
                "stage": stage,
                "wrong_count": wrong_count,
                "error_cause_summary": _cause_summary([cause for point_id in point_ids for cause in causes[point_id]]),
                "last_at": _iso(last_at),
            }
            if include_error_tags:
                point_tags = [tag for point_id in point_ids for tag in tags_by_point[point_id]]
                item["error_tags"] = _error_tag_stats(point_tags)
                group_tags.extend(point_tags)
            group["items"].append(item)
        if include_error_tags:
            group["top_error_tags"] = _error_tag_stats(group_tags)[:3]
    ordered = []
    for subject in subjects:
        group = groups.get(subject.id)
        if group is not None:
            ordered.append(group)
    if None in groups:
        ordered.append(groups[None])
    return {"per_subject": per_subject, "pending_learn_count": pending,
            "groups": ordered}


__all__ = ["RECENT_DAYS", "MASTERED_STAGES", "mastery_overview", "weak_by_subject"]
