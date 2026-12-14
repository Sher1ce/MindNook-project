"""知域：S1 主观学情观察去重流水、诊断急诊记忆直写（跳过 3 次固化阈值）与会话后台任务入队。"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..platform.auth_context import current_user_id
from ...models.memory_models import LearnerMemory
from ...models import ChatMessage, ChatSession, KnowledgePoint, Question, Subject, now
from ...models.wisdom_models import WisdomJob, WisdomObservation
from ..knowledge.memory_lifecycle import URGENT_TTL_DAYS, direct_question_skills

__all__ = [
    "MAX_SESSION_WISDOM_LLM_CALLS",
    "URGENT_TTL_DAYS",
    "record_observation",
    "record_urgent_diagnostic_memory",
    "emit_domain_signal",
    "enqueue_post_chat_extraction",
]

MAX_SESSION_WISDOM_LLM_CALLS = 2


def record_observation(
    db: Session,
    user_id: str | None,
    *,
    memory_id: str | None = None,
    origin_key: str,
    focus_key: str,
    origin_kind: str = "chat",
    evidence_id: str | None = None,
    message_id: str | None = None,
    verification: str = "unverified",
    detail_json: dict[str, Any] | None = None,
) -> WisdomObservation:
    """按 (user_id, origin_key, focus_key) 幂等记录观察流水，防止同一对话或重复总结虚增支持来源。"""
    uid = user_id or current_user_id()
    clean_origin = (origin_key or "").strip()[:160]
    clean_focus = (focus_key or "").strip()[:160]
    if not clean_origin or not clean_focus:
        raise ValueError("origin_key 与 focus_key 不可为空")

    existing = db.scalar(
        select(WisdomObservation).where(
            WisdomObservation.user_id == uid,
            WisdomObservation.origin_key == clean_origin,
            WisdomObservation.focus_key == clean_focus,
        )
    )
    if existing is not None:
        if memory_id and not existing.memory_id:
            existing.memory_id = memory_id
        if evidence_id and not existing.evidence_id:
            existing.evidence_id = evidence_id
        if message_id and not existing.message_id:
            existing.message_id = message_id
        if verification and verification != "unverified":
            existing.verification = verification
        if detail_json:
            existing.detail_json = {**(existing.detail_json or {}), **detail_json}
        db.flush()
        return existing

    row = WisdomObservation(
        user_id=uid,
        memory_id=memory_id,
        origin_key=clean_origin,
        focus_key=clean_focus,
        origin_kind=(origin_kind or "chat")[:30],
        evidence_id=evidence_id,
        message_id=message_id,
        verification=(verification or "unverified")[:30],
        detail_json=dict(detail_json or {}),
        observed_at=now(),
    )
    db.add(row)
    db.flush()
    return row


def record_urgent_diagnostic_memory(
    db: Session,
    user_id: str | None,
    *,
    subject_id: str | None,
    wisdom_node_id: str | None = None,
    sub_skill_id: str | None = None,
    title: str,
    summary: str,
    origin_key: str,
    focus_key: str | None = None,
    origin_kind: str = "chat",
    message_id: str | None = None,
    chapter_id: str | None = None,
    knowledge_point_id: str | None = None,
    error_tag: str | None = None,
    occurred_at: datetime | None = None,
) -> LearnerMemory:
    """跳过 3 次固化阈值，同事务立即写入或升级 failure_mode + urgent 记忆（有效期 7 天）并挂观察记录。"""
    uid = user_id or current_user_id()
    clean_title = (title or "诊断急诊卡点").strip()[:200]
    clean_summary = (summary or clean_title).strip()[:2000]
    if focus_key is None:
        focus_key = f"subskill:{sub_skill_id}" if sub_skill_id else (
            f"node:{wisdom_node_id}" if wisdom_node_id else f"title:{clean_title[:48]}"
        )

    observed = db.scalar(
        select(WisdomObservation).where(
            WisdomObservation.user_id == uid,
            WisdomObservation.origin_key == (origin_key or "").strip()[:160],
            WisdomObservation.focus_key == focus_key[:160],
        )
    )
    if observed is not None and observed.memory_id:
        recorded = db.get(LearnerMemory, observed.memory_id)
        if recorded is not None and recorded.user_id == uid:
            if message_id and not observed.message_id:
                observed.message_id = message_id
                db.flush()
            return recorded

    stamp = observed.observed_at if observed is not None else (occurred_at or now())
    urgent_until = stamp + timedelta(days=URGENT_TTL_DAYS)

    existing: LearnerMemory | None = None
    if wisdom_node_id is not None and sub_skill_id is not None:
        existing = db.scalar(
            select(LearnerMemory).where(
                LearnerMemory.user_id == uid,
                LearnerMemory.wisdom_node_id == wisdom_node_id,
                LearnerMemory.sub_skill_id == sub_skill_id,
                LearnerMemory.memory_kind.in_(("wisdom_chapter", "failure_mode")),
            )
        )
    else:
        existing = db.scalar(select(LearnerMemory).where(
            LearnerMemory.user_id == uid,
            LearnerMemory.memory_kind == "failure_mode",
            LearnerMemory.title == clean_title,
            LearnerMemory.subject_id == subject_id,
            LearnerMemory.wisdom_node_id == wisdom_node_id,
            LearnerMemory.sub_skill_id == sub_skill_id,
            LearnerMemory.knowledge_point_id == knowledge_point_id,
        ).order_by(LearnerMemory.updated_at.desc(), LearnerMemory.id))

    if existing is None:
        mem = LearnerMemory(
            user_id=uid,
            tier="chapter",
            subject_id=subject_id,
            chapter_id=chapter_id,
            knowledge_point_id=knowledge_point_id,
            wisdom_node_id=wisdom_node_id,
            sub_skill_id=sub_skill_id,
            memory_kind="failure_mode",
            urgency="urgent",
            urgent_until=urgent_until,
            title=clean_title,
            summary=clean_summary,
            error_tag=(error_tag or "method")[:40],
            status="active",
            is_baseline=False,
            attempt_count=1,
            occurrence_count=1,
            source_ref=(origin_key or "")[:120] or None,
            detail={"origin_key": origin_key, "urgent_triggered_at": stamp.isoformat()},
            created_at=stamp,
            updated_at=stamp,
        )
        db.add(mem)
        db.flush()
    elif observed is None and stamp > existing.updated_at:
        mem = existing
        mem.memory_kind = "failure_mode"
        mem.urgency = "urgent"
        mem.urgent_until = urgent_until
        mem.status = "active"
        mem.title = clean_title
        mem.summary = clean_summary
        if subject_id and not mem.subject_id:
            mem.subject_id = subject_id
        if chapter_id and not mem.chapter_id:
            mem.chapter_id = chapter_id
        if knowledge_point_id and not mem.knowledge_point_id:
            mem.knowledge_point_id = knowledge_point_id
        mem.error_tag = (error_tag or "method")[:40]
        mem.source_ref = (origin_key or "")[:120] or None
        mem.detail = {**(mem.detail or {}), "origin_key": origin_key, "urgent_triggered_at": stamp.isoformat()}
        mem.occurrence_count = int(mem.occurrence_count or 1) + 1
        mem.updated_at = stamp
        db.flush()
    else:
        mem = existing

    record_observation(
        db,
        uid,
        memory_id=mem.id,
        origin_key=origin_key,
        focus_key=focus_key,
        origin_kind=origin_kind,
        message_id=message_id,
        verification="unverified",
    )
    return mem


def _record_quiz_failure(
    db: Session,
    user_id: str,
    question: Question,
    subject_id: str | None,
    point_id: str | None,
    occurred_at: datetime,
    **diagnostic: str,
) -> None:
    links = direct_question_skills(db, user_id, question.id)
    if links:
        for link, skill_subject_id in links:
            record_urgent_diagnostic_memory(
                db, user_id, subject_id=skill_subject_id, wisdom_node_id=link.node_id,
                sub_skill_id=link.sub_skill_id, chapter_id=question.chapter_id, knowledge_point_id=point_id,
                occurred_at=occurred_at, **diagnostic,
            )
        return
    if point_id is None:
        from ..knowledge.knowledge import points_for_question

        points = points_for_question(db, question)
        if points:
            point_id, subject_id = points[0].id, points[0].subject_id
    record_urgent_diagnostic_memory(
        db, user_id, subject_id=subject_id, knowledge_point_id=point_id,
        chapter_id=question.chapter_id, occurred_at=occurred_at, **diagnostic,
    )


def enqueue_post_chat_extraction(
    db: Session,
    user_id: str | None,
    session_id: str,
    message_id: str,
) -> WisdomJob | None:
    """落一条幂等 WisdomJob(kind='candidate_extract')，严格服从单会话 wisdom_llm_calls <= 2 预算。"""
    uid = user_id or current_user_id()
    session_row = db.get(ChatSession, session_id)
    if session_row is None or session_row.user_id != uid:
        return None
    if int(session_row.wisdom_llm_calls or 0) >= MAX_SESSION_WISDOM_LLM_CALLS:
        return None

    origin_key = f"chat:{session_id}:{message_id}"[:160]
    existing = db.scalar(
        select(WisdomJob).where(
            WisdomJob.user_id == uid,
            WisdomJob.kind == "candidate_extract",
            WisdomJob.origin_key == origin_key,
        )
    )
    if existing is not None:
        return existing

    msg_row = db.get(ChatMessage, message_id) if message_id else None
    job = WisdomJob(
        user_id=uid,
        kind="candidate_extract",
        origin_key=origin_key,
        session_id=session_id,
        message_id=msg_row.id if (msg_row and msg_row.user_id == uid) else None,
        status="queued",
        not_before=now(),
        attempts=0,
        llm_calls=0,
        payload_json={"session_id": session_id, "message_id": message_id},
    )
    db.add(job)
    db.flush()
    return job


def emit_domain_signal(
    db: Session,
    user_id: str | None,
    *,
    origin_kind: str,
    origin_key: str,
    focus_key: str,
    subject_id: str | None = None,
    subject_name: str | None = None,
    point_ids: list[str] | None = None,
    correct: bool | None = None,
    evidence_id: str | None = None,
    urgent_title: str | None = None,
    urgent_summary: str | None = None,
    detail_json: dict[str, Any] | None = None,
) -> WisdomObservation:
    """全站角落统一向 S1 智慧库回流观察流水；答错或薄弱时同步写入急诊记忆。"""
    uid = user_id or current_user_id()
    resolved_subject_id = subject_id
    first_point_id = point_ids[0] if point_ids else None
    if not resolved_subject_id and first_point_id:
        resolved_subject_id = db.scalar(
            select(KnowledgePoint.subject_id).where(
                KnowledgePoint.id == first_point_id, KnowledgePoint.user_id == uid,
            ),
        )
    if not resolved_subject_id and subject_name:
        resolved_subject_id = db.scalar(
            select(Subject.id).where(Subject.user_id == uid, Subject.name == subject_name),
        )

    verification = "verified" if correct is not None else "unverified"
    obs = record_observation(
        db,
        uid,
        origin_key=origin_key,
        focus_key=focus_key,
        origin_kind=origin_kind,
        evidence_id=evidence_id,
        verification=verification,
        detail_json={
            **(detail_json or {}),
            **({"correct": correct} if correct is not None else {}),
            **({"subject_id": resolved_subject_id} if resolved_subject_id else {}),
        },
    )
    if correct is False and urgent_title:
        diagnostic = {
            "title": urgent_title[:200], "summary": (urgent_summary or origin_key)[:400], "origin_key": origin_key,
        }
        question = db.get(Question, focus_key[2:]) if origin_kind == "quiz" and focus_key.startswith("q:") else None
        if question is not None and question.user_id == uid:
            _record_quiz_failure(db, uid, question, resolved_subject_id, first_point_id, obs.observed_at, **diagnostic)
        else:
            record_urgent_diagnostic_memory(
                db, uid, subject_id=resolved_subject_id, knowledge_point_id=first_point_id,
                occurred_at=obs.observed_at, **diagnostic,
            )
    return obs
