from datetime import timedelta

from ..models import now


def schedule(item, correct: bool, quality: int | None = None):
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
