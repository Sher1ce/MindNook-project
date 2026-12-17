"""Pure precedence rules for learner preferences. No database writes or queries."""

from datetime import timedelta
from .base import now


def serialize(a):
    return {
        k: getattr(a, k)
        for k in (
            "id",
            "action",
            "field",
            "value",
            "reason",
            "scope",
            "scope_id",
            "origin",
            "created_at",
            "undo_id",
        )
    }


def resolve(p, rows, context, temporary=None, baseline=None):
    result = dict(difficulty_level=3, primary_goal="期末", teaching_preference="先思路")
    result.update(baseline or {})
    undone = {a.undo_id for a in rows}
    layers = [{}, {}, temporary or {}, {}]
    if p:
        layers[1].update(
            primary_goal=p.goal,
            teaching_preference=p.teaching_preference or p.preference,
        )
        if p.level and p.level != "未设置":
            layers[1]["difficulty_level"] = p.level
    hidden = []
    ai = []
    cutoff = now() - timedelta(days=30)
    for a in reversed(rows):
        if (
            a.id in undone
            or a.undo_id
            or (a.scope != "global" and context.get(a.scope) != a.scope_id)
        ):
            continue
        if a.origin == "ai":
            if a.created_at < cutoff:
                continue
            ai.append(serialize(a))
        if a.action == "suppress":
            hidden.append(str(a.value))
        else:
            layers[0 if a.origin == "ai" else 3 if a.action == "lock" else 1][
                a.field
            ] = a.value
    for layer in layers:
        result.update(layer)
    return dict(
        result,
        locked_fields=list(layers[3]),
        suppressed_weaknesses=hidden,
        recent_ai_adjustments=ai[::-1][:10],
        revision=p.revision if p else 0,
    )
