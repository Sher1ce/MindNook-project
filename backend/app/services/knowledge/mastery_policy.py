"""知域：six evidence-gated statuses are the sole mastery decision authority.

Legacy numeric mastery and five-level history never determine weakness. Invalid
or missing statuses fall back to the lowest level, without certifying mastery.
"""
from sqlalchemy import case, select

from ..platform.auth_context import current_user_id
from ...models import KnowledgePoint
from .knowledge_evidence import STATUSES


def status_of(point_or_status) -> str:
    value = getattr(point_or_status, "understanding_status", point_or_status)
    return value if isinstance(value, str) and value in STATUSES else STATUSES[0]


def level_index(point_or_status) -> int:
    return STATUSES.index(status_of(point_or_status))


def is_weak(point_or_status) -> bool:
    """没接触过、见过、能跟做 are weak; independent work and above are not."""
    return level_index(point_or_status) < 3


def weak_condition():
    """SQL equivalent of is_weak, including the conservative invalid fallback."""
    column = KnowledgePoint.understanding_status
    return column.is_(None) | column.not_in(STATUSES[3:])


def status_rank():
    return case({status: index for index, status in enumerate(STATUSES)},
                value=KnowledgePoint.understanding_status, else_=0)


def weak_points(db, subject_id=None, limit=None, *, user_id=None):
    """Read owned weak points, ordered by status, error count, then stable ID."""
    query = select(KnowledgePoint).where(
        KnowledgePoint.user_id == (user_id or current_user_id()),
        weak_condition(),
    )
    if subject_id is not None:
        query = query.where(KnowledgePoint.subject_id == subject_id)
    query = query.order_by(status_rank(), KnowledgePoint.wrong_count.desc(), KnowledgePoint.id)
    if limit is not None:
        if limit < 0:
            raise ValueError("limit must be nonnegative")
        query = query.limit(limit)
    return list(db.scalars(query))


def progress_percent(status, evidence_count=0) -> float:
    """Display-only six-level progress: 0/20/40/60/80/100, not accuracy.

    Evidence count alone cannot establish independence or certify a higher level;
    promotion remains owned by knowledge_evidence, so it never changes this value.
    """
    return float(level_index(status) * 20)
