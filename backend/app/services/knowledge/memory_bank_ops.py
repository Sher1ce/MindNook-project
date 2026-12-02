"""Database operations for legacy learner memories."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...models.memory_models import LearnerMemory, MemoryListOut, MemoryOut, PracticeBatchIn
from ...schemas.ai_assistant import QueryLearnerMemoryArgs
from ..agent.ai_contract import ToolOutput


def list_legacy_memories(
    db: Session, uid: str, *, tiers: tuple[str, ...], tier: str | None, event_kind: str | None,
    subject_id: str | None, chapter_id: str | None, knowledge_point_id: str | None,
    status: str | None, is_baseline: bool | None, error_tag: str | None, q: str | None,
    limit: int, offset: int,
) -> MemoryListOut:
    stmt = select(LearnerMemory).where(LearnerMemory.user_id == uid, LearnerMemory.memory_kind == "legacy")
    if tier is not None:
        stmt = stmt.where(LearnerMemory.tier == tier)
    if event_kind is not None:
        stmt = stmt.where(LearnerMemory.event_kind == event_kind)
    for col, val in (
        (LearnerMemory.subject_id, subject_id),
        (LearnerMemory.chapter_id, chapter_id),
        (LearnerMemory.knowledge_point_id, knowledge_point_id),
        (LearnerMemory.status, status),
        (LearnerMemory.error_tag, error_tag),
    ):
        if val is not None:
            stmt = stmt.where(col == val)
    if is_baseline is not None:
        stmt = stmt.where(LearnerMemory.is_baseline.is_(is_baseline))
    if q and q.strip():
        needle = f"%{q.strip()}%"
        stmt = stmt.where(or_(
            LearnerMemory.title.ilike(needle),
            LearnerMemory.summary.ilike(needle),
            LearnerMemory.self_note.ilike(needle),
        ))
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(db.scalars(
        stmt.order_by(LearnerMemory.updated_at.desc(), LearnerMemory.id.desc())
        .offset(offset).limit(limit)
    ))
    tier_counts = {name: 0 for name in tiers}
    for name, count in db.execute(
        select(LearnerMemory.tier, func.count(LearnerMemory.id))
        .where(LearnerMemory.user_id == uid, LearnerMemory.status == "active", LearnerMemory.memory_kind == "legacy")
        .group_by(LearnerMemory.tier)
    ):
        if name in tier_counts:
            tier_counts[name] = int(count)
    return MemoryListOut(
        items=[MemoryOut.model_validate(row) for row in rows],
        total=total, by_tier=tier_counts,
    )


def apply_practice_outcome(
    db: Session, uid: str, batch: PracticeBatchIn, *,
    clock: Callable[[], datetime], baseline_min_total: int,
    baseline_high_ratio: float, mastery_recovery_ratio: float,
) -> tuple[LearnerMemory, int]:
    accuracy = round(batch.correct_count / batch.total_questions, 4)
    scope = [LearnerMemory.user_id == uid, LearnerMemory.tier == "chapter", LearnerMemory.memory_kind == "legacy"]
    if batch.chapter_id is not None:
        scope.append(LearnerMemory.chapter_id == batch.chapter_id)
    elif batch.knowledge_point_id is not None:
        scope.append(LearnerMemory.knowledge_point_id == batch.knowledge_point_id)
    elif batch.subject_id is not None:
        scope.append(LearnerMemory.subject_id == batch.subject_id)

    existing_chapter = db.scalar(
        select(LearnerMemory).where(*scope, LearnerMemory.status == "active")
        .order_by(LearnerMemory.updated_at.desc(), LearnerMemory.id.desc()).limit(1)
    )
    tags = [t.strip()[:40] for t in batch.error_tags if t and t.strip()]
    primary_tag = tags[0] if tags else None
    is_exploratory = (
        existing_chapter is None
        and batch.total_questions >= baseline_min_total
        and accuracy < baseline_high_ratio
    )
    event_summary = batch.summary or (
        f"{'初学探索基线' if is_exploratory else '练习反馈'}："
        f"共 {batch.total_questions} 题，答对 {batch.correct_count} 题（正确率 {int(accuracy * 100)}%）。"
    )
    for tag in (tags or [None]):
        db.add(LearnerMemory(
            user_id=uid, tier="event", event_kind=batch.event_kind,
            subject_id=batch.subject_id, chapter_id=batch.chapter_id,
            knowledge_point_id=batch.knowledge_point_id,
            title=f"{'定时训练' if batch.event_kind == 'training' else '边学边练'}记录",
            summary=event_summary, error_tag=tag, is_baseline=is_exploratory,
            status="active", accuracy=accuracy, attempt_count=1, occurrence_count=1,
            source_ref=batch.source_ref,
            detail={"total_questions": batch.total_questions, "correct_count": batch.correct_count, "error_tags": tags},
        ))

    if existing_chapter is None:
        chapter_row = LearnerMemory(
            user_id=uid, tier="chapter", subject_id=batch.subject_id,
            chapter_id=batch.chapter_id, knowledge_point_id=batch.knowledge_point_id,
            title="章节初学基线快照" if is_exploratory else "章节掌握水位",
            summary=event_summary, error_tag=primary_tag, is_baseline=is_exploratory,
            status="active", accuracy=accuracy, attempt_count=1, occurrence_count=1,
            source_ref=batch.source_ref,
            detail={"history": [{"accuracy": accuracy, "total": batch.total_questions, "correct": batch.correct_count, "is_baseline": is_exploratory}], "error_tags": tags},
        )
        db.add(chapter_row)
        db.flush()
        return chapter_row, 0

    prev_accuracy = existing_chapter.accuracy or 0.0
    history = list((existing_chapter.detail or {}).get("history") or [])
    history.append({"accuracy": accuracy, "total": batch.total_questions, "correct": batch.correct_count, "is_baseline": False})
    existing_chapter.attempt_count = (existing_chapter.attempt_count or 1) + 1
    existing_chapter.accuracy = accuracy
    existing_chapter.updated_at = clock()
    resolved_count = 0
    if accuracy >= mastery_recovery_ratio or (existing_chapter.is_baseline and accuracy > prev_accuracy + 0.15):
        existing_chapter.is_baseline = False
        existing_chapter.title = "章节掌握水位（复练已提升）"
        existing_chapter.summary = (
            f"复练水位已从 {int(prev_accuracy * 100)}% 提升至 {int(accuracy * 100)}%"
            f"（累计 {existing_chapter.attempt_count} 次练习），原初学探索期错因已攻克。"
        )
        if accuracy >= mastery_recovery_ratio and not tags:
            existing_chapter.error_tag = None
        resolve_filters = [
            LearnerMemory.user_id == uid, LearnerMemory.status == "active",
            LearnerMemory.memory_kind == "legacy", LearnerMemory.id != existing_chapter.id,
        ]
        if batch.chapter_id is not None:
            resolve_filters.append(LearnerMemory.chapter_id == batch.chapter_id)
        elif batch.knowledge_point_id is not None:
            resolve_filters.append(LearnerMemory.knowledge_point_id == batch.knowledge_point_id)
        for item in db.scalars(select(LearnerMemory).where(*resolve_filters)):
            if (item.error_tag and item.error_tag not in tags) or item.is_baseline:
                item.status = "resolved"
                item.updated_at = clock()
                resolved_count += 1
    else:
        existing_chapter.is_baseline = False
        existing_chapter.title = "章节掌握水位（待巩固）"
        existing_chapter.summary = event_summary
        if primary_tag:
            existing_chapter.error_tag = primary_tag
        existing_chapter.occurrence_count = (existing_chapter.occurrence_count or 1) + 1
    existing_chapter.detail = {
        **(existing_chapter.detail or {}), "previous_accuracy": prev_accuracy,
        "history": history[-10:], "error_tags": tags,
    }
    db.flush()
    return existing_chapter, resolved_count


def promote_error_patterns(
    db: Session, uid: str, subject_id: str | None, *, threshold: int, clock: Callable[[], datetime],
) -> tuple[list[MemoryOut], list[MemoryOut]]:
    stmt = select(LearnerMemory).where(
        LearnerMemory.user_id == uid, LearnerMemory.status == "active", LearnerMemory.memory_kind == "legacy",
        LearnerMemory.tier.in_(("chapter", "event")), LearnerMemory.error_tag.is_not(None),
    )
    if subject_id is not None:
        stmt = stmt.where(LearnerMemory.subject_id == subject_id)
    candidates = list(db.scalars(stmt))

    by_subject_tag: dict[tuple[str | None, str], list[LearnerMemory]] = {}
    by_global_tag: dict[str, list[LearnerMemory]] = {}
    for row in candidates:
        tag = (row.error_tag or "").strip()
        if tag:
            by_subject_tag.setdefault((row.subject_id, tag), []).append(row)
            by_global_tag.setdefault(tag, []).append(row)

    promoted_subject: list[MemoryOut] = []
    promoted_core: list[MemoryOut] = []
    for (subj_id, tag), rows in by_subject_tag.items():
        non_baseline = [r for r in rows if not r.is_baseline]
        total_occ = sum(max(1, r.occurrence_count or 1) for r in rows)
        chapters = {r.chapter_id or r.knowledge_point_id or r.id for r in rows if r.chapter_id or r.knowledge_point_id}
        if (not non_baseline and total_occ < threshold) or (total_occ < threshold and len(chapters) < 2) or subj_id is None:
            continue
        existing = db.scalar(select(LearnerMemory).where(
            LearnerMemory.user_id == uid, LearnerMemory.tier == "subject", LearnerMemory.memory_kind == "legacy",
            LearnerMemory.subject_id == subj_id, LearnerMemory.error_tag == tag, LearnerMemory.status == "active",
        ))
        summary = f"学科共性弱项沉淀：错因「{tag}」在本学科跨 {max(1, len(chapters))} 个章节/知识点累计出现 {total_occ} 次，需在后续讲练中重点针对。"
        if existing is None:
            existing = LearnerMemory(
                user_id=uid, tier="subject", subject_id=subj_id, title=f"学科高频错因：{tag}",
                summary=summary, error_tag=tag, is_baseline=False, status="active",
                occurrence_count=total_occ, detail={"chapter_count": len(chapters), "source_memory_ids": [r.id for r in rows[:10]]},
            )
            db.add(existing)
        else:
            existing.occurrence_count = total_occ
            existing.summary = summary
            existing.updated_at = clock()
        db.flush()
        promoted_subject.append(MemoryOut.model_validate(existing))

    for tag, rows in by_global_tag.items():
        non_baseline = [r for r in rows if not r.is_baseline]
        total_occ = sum(max(1, r.occurrence_count or 1) for r in rows)
        subjects = {r.subject_id for r in rows if r.subject_id}
        chapters = {r.chapter_id or r.knowledge_point_id for r in rows if r.chapter_id or r.knowledge_point_id}
        if (not non_baseline and total_occ < threshold) or total_occ < threshold:
            continue
        existing_core = db.scalar(select(LearnerMemory).where(
            LearnerMemory.user_id == uid, LearnerMemory.tier == "core", LearnerMemory.memory_kind == "legacy",
            LearnerMemory.error_tag == tag, LearnerMemory.status == "active",
        ))
        core_summary = f"全局核心学情习惯：错因/卡点「{tag}」已累计出现 {total_occ} 次（覆盖 {max(1, len(chapters))} 个章节），属于需长期关注的核心薄弱模式。"
        if existing_core is None:
            existing_core = LearnerMemory(
                user_id=uid, tier="core", title=f"核心薄弱模式：{tag}", summary=core_summary,
                error_tag=tag, is_baseline=False, status="active", occurrence_count=total_occ,
                detail={"subject_ids": sorted(subjects), "chapter_count": len(chapters)},
            )
            db.add(existing_core)
        else:
            existing_core.occurrence_count = total_occ
            existing_core.summary = core_summary
            existing_core.updated_at = clock()
        db.flush()
        promoted_core.append(MemoryOut.model_validate(existing_core))

    return promoted_subject, promoted_core


def query_legacy_memories(
    db: Session, user_id: str, args: QueryLearnerMemoryArgs, *,
    tiers: tuple[str, ...], format_timestamp: Callable[[datetime | None], str | None],
) -> ToolOutput:
    stmt = select(LearnerMemory).where(LearnerMemory.user_id == user_id, LearnerMemory.memory_kind == "legacy")
    if not args.include_resolved:
        stmt = stmt.where(LearnerMemory.status == "active")
    if args.tier is not None:
        stmt = stmt.where(LearnerMemory.tier == args.tier)
    if args.event_kind is not None:
        stmt = stmt.where(LearnerMemory.event_kind == args.event_kind)
    if args.subject_id is not None:
        stmt = stmt.where(or_(LearnerMemory.subject_id == args.subject_id, LearnerMemory.tier == "core"))
    if args.chapter_id is not None:
        stmt = stmt.where(LearnerMemory.chapter_id == args.chapter_id)
    if args.query:
        needle = f"%{args.query.strip()}%"
        stmt = stmt.where(or_(
            LearnerMemory.title.ilike(needle), LearnerMemory.summary.ilike(needle), LearnerMemory.self_note.ilike(needle),
        ))
    rows = list(db.scalars(stmt.order_by(LearnerMemory.updated_at.desc(), LearnerMemory.id.desc()).limit(args.limit)))
    items = [{
        "id": row.id, "tier": row.tier, "event_kind": row.event_kind,
        "subject_id": row.subject_id, "chapter_id": row.chapter_id,
        "knowledge_point_id": row.knowledge_point_id, "title": row.title[:100],
        "summary": row.summary[:300], "error_tag": row.error_tag,
        "confidence_level": row.confidence_level, "is_baseline": bool(row.is_baseline),
        "status": row.status, "accuracy": row.accuracy,
        "occurrence_count": int(row.occurrence_count or 1),
        "updated_at": format_timestamp(row.updated_at), "source_ref": f"memory:{row.id}",
    } for row in rows]
    by_tier = {tier: [] for tier in tiers}
    for item in items:
        if item["tier"] in by_tier:
            by_tier[item["tier"]].append(item)
    return ToolOutput({"items": items, "by_tier": by_tier, "total_returned": len(items)},
                      source_versions=("learner_memory",), empty=not items)
