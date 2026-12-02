from sqlalchemy import select

from ..platform.auth_context import current_user_id
from ...models import KnowledgePoint, now
from ...schemas import CramOut
from ..knowledge.knowledge import merged_view, point_groups, points_out
from .wordbook import cram_items
from ..knowledge.mastery_policy import is_weak, level_index, progress_percent


def today(db, limit):
    points = db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == current_user_id()
    ).order_by(KnowledgePoint.id)).all()
    items = []
    # 与知识点列表同一合并口径：代表点取组内最早创建者，统计值聚合；
    # 薄弱/临界按「组内任一成员」判定，避免代表点掩盖真实薄弱点
    groups = point_groups(points)
    weak = sum(1 for group in groups if any(is_weak(point) for point in group))
    critical = sum(1 for group in groups if any(level_index(point) < 2 for point in group))
    points = points_out(db, [merged_view(group) for group in groups])
    for kp in points:
        serialized = kp
        mastery = progress_percent(kp)
        if level_index(kp) >= 4 and kp.wrong_count == 0:
            continue
        priority = (0.4 * (100 - mastery) + 0.3 * (kp.importance / 5 * 100)
                    + 0.3 * (min(kp.wrong_count, 5) / 5 * 100))
        items.append({"knowledge_point": serialized, "priority": round(priority, 1),
                      "mastery": mastery, "wrong_count": kp.wrong_count, "importance": kp.importance,
                      "reason": f"错 {kp.wrong_count} 次 · 重要度 {kp.importance} · 掌握度 {mastery:g}，建议优先复习"})
    word_items = cram_items(db, current_user_id(), limit)
    items.extend(word_items)
    items.sort(key=lambda item: item["priority"], reverse=True)
    return CramOut(generated_at=now(), items=items[:limit],
                   summary={"total": len(points), "weak": weak, "critical": critical})
