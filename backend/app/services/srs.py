from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy.orm import object_session

from .concurrency import atomic_update

from ..models import now


def schedule(item, correct: bool, quality: int | None = None):
    db = object_session(item) if hasattr(item, "_sa_instance_state") else None
    if db is None:
        return _schedule(item, correct, quality)
    fields = ("interval_days", "ease", "wrong_count", "due_at", "last_reviewed_at", "status")
    state = SimpleNamespace(**{field: getattr(item, field) for field in fields})
    _schedule(state, correct, quality)
    return atomic_update(db, item, {field: getattr(state, field) for field in fields
                                    if field != "wrong_count"},
                         {"wrong_count": state.wrong_count - item.wrong_count})


def _schedule(item, correct: bool, quality: int | None = None):
    if quality == 3:
        item.interval_days = max(1, round(item.interval_days * item.ease * 0.6))
    elif quality == 5 or (quality is None and correct):
        item.interval_days = max(1, round(item.interval_days * item.ease))
        item.ease = min(2.8, round(item.ease + 0.1, 2))
    else:
        item.interval_days = 0 if quality == 0 else 1
        item.ease = max(1.3, round(item.ease - 0.2, 2))
        item.wrong_count += 1
    item.last_reviewed_at = now()
    item.due_at = item.last_reviewed_at + timedelta(days=item.interval_days)
    item.status = "mastered" if item.interval_days > 30 else "learning"
    return item
