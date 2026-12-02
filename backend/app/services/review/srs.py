from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy.orm import object_session

from ..platform.concurrency import atomic_update
from ...models import now

INTERVALS = (1, 3, 7, 14, 30)


def review_date(timestamp):
    return (timestamp + timedelta(hours=8)).date()


def schedule(item, correct: bool, quality: int | None = None,
             confidence_level: str | None = None):
    db = object_session(item) if hasattr(item, "_sa_instance_state") else None
    fields = ("interval_days", "ease", "wrong_count", "due_at", "last_reviewed_at", "status",
              "consecutive_correct", "last_review_date", "reviews_today")
    if db is None:
        return _schedule(item, correct, quality, confidence_level)
    state = SimpleNamespace(**{field: getattr(item, field) for field in fields})
    _schedule(state, correct, quality, confidence_level)
    return atomic_update(db, item, {field: getattr(state, field) for field in fields
                                   if field != "wrong_count"},
                         {"wrong_count": state.wrong_count - item.wrong_count})


def _schedule(item, correct: bool, quality: int | None = None,
              confidence_level: str | None = None):
    timestamp = now()
    day = review_date(timestamp)
    count = (getattr(item, "reviews_today", 0) or 0) if getattr(item, "last_review_date", None) == day else 0
    item.reviews_today = count + 1
    item.last_review_date = day
    passed = correct if quality is None else quality >= 3
    if passed and confidence_level in {"guessed", "eliminated"}:
        # 防“蒙对/排除法”伪掌握：做对但信心不足时不盲目拉长复习间隔，也不晋级 mastered
        item.consecutive_correct = 0 if confidence_level == "guessed" else min(
            getattr(item, "consecutive_correct", 0) or 0, 1
        )
        item.interval_days = 1
        item.due_at = timestamp + timedelta(days=1)
        if confidence_level == "guessed":
            item.ease = max(1.3, round(item.ease - 0.1, 2))
        item.last_reviewed_at = timestamp
        item.status = "learning"
        return item
    if passed:
        item.consecutive_correct = (getattr(item, "consecutive_correct", 0) or 0) + 1
        item.interval_days = INTERVALS[min(item.consecutive_correct, len(INTERVALS)) - 1]
        if quality != 3:
            item.ease = min(2.8, round(item.ease + 0.1, 2))
        item.due_at = timestamp + timedelta(days=item.interval_days)
    else:
        item.consecutive_correct = 0
        item.interval_days = 1 if item.reviews_today >= 2 else 10 / (24 * 60)
        item.due_at = timestamp + (timedelta(days=1) if item.reviews_today >= 2 else timedelta(minutes=10))
        item.ease = max(1.3, round(item.ease - 0.2, 2))
        item.wrong_count += 1
    item.last_reviewed_at = timestamp
    item.status = "mastered" if item.consecutive_correct >= 3 and item.interval_days >= 14 else "learning"
    return item
