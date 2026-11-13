from sqlalchemy import select

from ..config import get_settings
from ..models import KnowledgePoint, now
from ..schemas import CramOut
from .knowledge import points_out, point_groups
from .wordbook import cram_items
from .mastery_policy import is_weak, level_index, progress_percent


def today(db, limit):
    points = db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == get_settings().default_user_id
    ).order_by(KnowledgePoint.id)).all()
    items = []
    weak = critical = 0
    representatives = [min(group, key=lambda p: (level_index(p), -p.wrong_count, p.id))
                       for group in point_groups(points)]
    points = points_out(db, representatives)
    for kp in points:
        serialized = kp
        mastery = progress_percent(kp)
        weak += is_weak(kp)
        critical += level_index(kp) < 2
        if level_index(kp) >= 4 and kp.wrong_count == 0:
            continue
        priority = (0.4 * (100 - mastery) + 0.3 * (kp.importance / 5 * 100)
                    + 0.3 * (min(kp.wrong_count, 5) / 5 * 100))
        items.append({"knowledge_point": serialized, "priority": round(priority, 1),
                      "mastery": mastery, "wrong_count": kp.wrong_count, "importance": kp.importance,
                      "reason": f"错 {kp.wrong_count} 次 · 重要度 {kp.importance} · 掌握度 {mastery:g}，建议优先复习"})
    word_items = cram_items(db, get_settings().default_user_id, limit)
    items.extend(word_items)
    items.sort(key=lambda item: item["priority"], reverse=True)
    return CramOut(generated_at=now(), items=items[:limit],
                   summary={"total": len(points), "weak": weak, "critical": critical})
