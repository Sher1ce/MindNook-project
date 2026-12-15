"""Owner-scoped consolidation of active learner memories."""
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ...models import now
from .memory_lifecycle import _reserve_writer
from ...models.memory_models import LearnerMemory

MemoryId = Annotated[str, Field(min_length=1, max_length=64)]


class MergeIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source_ids: list[MemoryId] = Field(min_length=1, max_length=50)
    target_id: MemoryId | None = None
    title: str | None = Field(None, min_length=1, max_length=200)
    summary: str | None = Field(None, min_length=1, max_length=2000)


def merge_memories(db, user_id, body):
    ids = list(dict.fromkeys(([body.target_id] if body.target_id else []) + body.source_ids))
    if len(ids) < 2:
        raise HTTPException(422, "请至少选择两条不同记忆")
    _reserve_writer(db)
    rows = {row.id: row for row in db.scalars(select(LearnerMemory).where(
        LearnerMemory.user_id == user_id, LearnerMemory.id.in_(ids),
    ).order_by(LearnerMemory.id).with_for_update())}
    if len(rows) != len(ids):
        raise HTTPException(404, "未找到指定记忆条目")
    if any(row.status != "active" for row in rows.values()):
        raise HTTPException(409, "仅可合并活动记忆")
    ordered = [rows[key] for key in ids]
    target = rows.get(body.target_id)
    if target is None:
        def shared(field):
            values = {getattr(row, field) for row in ordered}
            return values.pop() if len(values) == 1 else None

        tier = shared("tier") or "core"
        if tier == "event" and not shared("event_kind"):
            tier = "core"
        if tier == "chapter" and not shared("chapter_id"):
            tier = "subject" if shared("subject_id") else "core"
        if tier == "subject" and not shared("subject_id"):
            tier = "core"
        target = LearnerMemory(
            user_id=user_id, tier=tier, subject_id=shared("subject_id"), chapter_id=shared("chapter_id"),
            knowledge_point_id=shared("knowledge_point_id"), error_tag=shared("error_tag"),
            event_kind=shared("event_kind") if tier == "event" else None,
        )
        db.add(target)
    target.title = body.title or ordered[0].title
    target.summary = body.summary or "\n".join(dict.fromkeys(row.summary for row in ordered))
    if len(target.summary) > 2000:
        raise HTTPException(422, "合并内容超过 2000 字，请提供精简摘要")
    sources = [row for row in ordered if row is not target]
    previous = (target.detail or {}).get("merged_from")
    history = previous if isinstance(previous, list) else []
    target.detail = {**(target.detail or {}), "merged_from": [*history, *(row.id for row in sources)]}
    target.updated_at = now()
    for row in sources:
        row.status = "superseded"
    db.flush()
    return target
