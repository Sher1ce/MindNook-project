"""Read-only mastery overview, scoped to the current user's points and evidence.

Understanding status is maintained by knowledge_evidence when answers are saved.
Heat follows that status; evidence supplies counts and the rolling seven-day rate.
Accuracy is a percentage of graded evidence, or None when there is no evidence.
"""
from datetime import timedelta, timezone

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from ...models import KnowledgeEvidence, KnowledgePoint, Subject, now
from ..materials.documents import owned
from .knowledge_evidence import STATUSES
from .mastery_policy import is_weak


def mastery_map(db: Session, user_id: str, subject_id: str | None = None) -> dict:
    if subject_id:
        owned(db, Subject, subject_id)

    subject_query = select(Subject).where(Subject.user_id == user_id)
    if subject_id:
        subject_query = subject_query.where(Subject.id == subject_id)
    subjects = [{"id": row.id, "name": row.name, "total": 0,
                 "levels": dict.fromkeys(STATUSES, 0)}
                for row in db.scalars(subject_query.order_by(Subject.created_at, Subject.id))]
    groups = {row["id"]: row for row in subjects}

    end = now()
    recent = (KnowledgeEvidence.created_at >= end - timedelta(days=7)) & (KnowledgeEvidence.created_at <= end)
    evidence = select(
        KnowledgeEvidence.knowledge_point_id.label("point_id"),
        func.count().label("count"),
        func.sum(case((KnowledgeEvidence.correct.is_(False), 1), else_=0)).label("wrong"),
        func.max(KnowledgeEvidence.created_at).label("last_at"),
        func.sum(case((recent & KnowledgeEvidence.correct.is_not(None), 1), else_=0)).label("recent_count"),
        func.sum(case((recent & KnowledgeEvidence.correct.is_(True), 1), else_=0)).label("recent_correct"),
    ).where(KnowledgeEvidence.user_id == user_id).group_by(KnowledgeEvidence.knowledge_point_id).subquery()
    query = select(
        KnowledgePoint, evidence.c.count, evidence.c.wrong, evidence.c.last_at,
        evidence.c.recent_count, evidence.c.recent_correct,
    ).outerjoin(Subject, Subject.id == KnowledgePoint.subject_id).outerjoin(
        evidence, evidence.c.point_id == KnowledgePoint.id,
    ).where(KnowledgePoint.user_id == user_id,
            or_(KnowledgePoint.subject_id.is_(None), Subject.user_id == user_id))
    if subject_id:
        query = query.where(KnowledgePoint.subject_id == subject_id)

    points = []
    recent_count = recent_correct = 0
    for point, count, wrong, last_at, count_7d, correct_7d in db.execute(
        query.order_by(KnowledgePoint.created_at, KnowledgePoint.id)
    ):
        if point.subject_id not in groups:
            group = {"id": None, "name": "未归属学科", "total": 0, "levels": dict.fromkeys(STATUSES, 0)}
            groups[None] = group
            subjects.append(group)
        group = groups[point.subject_id]
        status = point.understanding_status if point.understanding_status in STATUSES else STATUSES[0]
        group["total"] += 1
        group["levels"][status] += 1
        activity = max(stamp for stamp in (point.last_activity_at, last_at) if stamp is not None)
        points.append({
            "id": point.id, "name": point.name, "subject_id": point.subject_id,
            "subject_name": group["name"], "status": status, "evidence_count": count or 0,
            # Stored wrong_count includes older practice without evidence; don't double count.
            "wrong_count": max(point.wrong_count, wrong or 0),
            "last_activity_at": activity.replace(tzinfo=timezone.utc).isoformat(),
            "heat": STATUSES.index(status),
        })
        recent_count += count_7d or 0
        recent_correct += correct_7d or 0

    candidates = sorted((point for point in points if is_weak(point["status"])),
                        key=lambda point: (point["heat"], -point["wrong_count"], point["id"]))
    weak = [{key: point[key] for key in ("id", "name", "subject_name", "status", "wrong_count")} | {
        "reason": (f"累计答错 {point['wrong_count']} 次，建议优先复习" if point["wrong_count"] else
                   "还没有开始，建议先学习基础概念" if point["heat"] == 0 else "尚不能独立做，建议继续独立练习"),
    } for point in candidates[:10]]
    return {"subjects": subjects, "points": points, "weak": weak, "summary": {
        "total": len(points), "mastered": sum(point["heat"] >= 3 for point in points),
        "learning": sum(0 < point["heat"] < 3 for point in points),
        "untouched": sum(point["heat"] == 0 for point in points),
        "accuracy_7d": round(recent_correct / recent_count * 100, 1) if recent_count else None,
    }}
