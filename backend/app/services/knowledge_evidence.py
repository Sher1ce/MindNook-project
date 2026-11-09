"""Replayable understanding evidence; deliberately independent of SRS scheduling.

An unassisted correct answer scores 1, or 2 for a review at least 24 hours
after the point's previous evidence. Hint/answer use scores -1 (once even
if both were used); other wrong answers score 0. Scores are not clamped.
An unassisted failed variant is neutral, preserving the current level while
its separate review item schedules more practice.
"""
from datetime import timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select

from ..models import KnowledgeEvidence, now
from .concurrency import atomic_update

STATUSES = ("未接触", "初步理解", "掌握中", "基本掌握", "熟练掌握")
SPACED_INTERVAL = timedelta(hours=24)


def _utc(timestamp):
    return (timestamp.astimezone(timezone.utc).replace(tzinfo=None)
            if timestamp.tzinfo is not None else timestamp)


def calculate_understanding(evidence):
    rows = sorted(evidence, key=lambda row: (_utc(row.created_at), row.id or ""))
    score, independent_count, recent = 0, 0, []
    previous = None
    for row in rows:
        independent = row.correct and not row.used_hint and not row.used_answer
        timestamp = _utc(row.created_at)
        if row.used_hint or row.used_answer:
            score -= 1
        elif independent:
            spaced = (row.source == "review" and previous is not None
                      and timestamp - previous >= SPACED_INTERVAL)
            score += 2 if spaced else 1
            independent_count += 1
        if row.source != "variant" or row.correct or row.used_hint or row.used_answer:
            recent = (recent + [bool(independent)])[-3:]
        previous = timestamp
    if independent_count < 2 or score <= 0:
        status = STATUSES[0]
    elif score <= 2:
        status = STATUSES[1]
    elif score <= 5:
        status = STATUSES[2]
    elif score < 10 or len(recent) < 3 or not all(recent):
        status = STATUSES[3]
    else:
        status = STATUSES[4]
    return {"understanding_status": status, "score": score,
            "independent_correct_count": independent_count, "evidence_count": len(rows)}


def evidence_for_points(db, points):
    if not points:
        return []
    return list(db.scalars(select(KnowledgeEvidence).where(
        KnowledgeEvidence.user_id == points[0].user_id,
        KnowledgeEvidence.knowledge_point_id.in_([point.id for point in points]),
    ).order_by(KnowledgeEvidence.created_at, KnowledgeEvidence.id)))


def recompute_understanding(db, point):
    result = calculate_understanding(evidence_for_points(db, [point]))
    # No write on a repeated recompute, including updated_at/version.
    if point.understanding_status != result["understanding_status"]:
        atomic_update(db, point, {"understanding_status": result["understanding_status"]})
    return result


def record_question_evidence(db, question, *, source, correct, used_hint=False,
                             used_answer=False, duration_ms=None, difficulty=None):
    from .knowledge import points_for_question

    if source not in {"quiz", "review", "correction", "variant"}:
        raise ValueError("未知证据来源")
    points = points_for_question(db, question)
    timestamp = now()
    for point in points:
        if point.user_id != question.user_id:
            raise HTTPException(404, "未找到指定知识点")
        db.add(KnowledgeEvidence(
            user_id=question.user_id, knowledge_point_id=point.id,
            question_id=question.id, source=source, correct=correct,
            used_hint=used_hint, used_answer=used_answer, duration_ms=duration_ms,
            difficulty=question.difficulty or difficulty, created_at=timestamp,
        ))
    db.flush()
    for point in points:
        recompute_understanding(db, point)
