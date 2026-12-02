"""知域：核心偏好替代、急诊有效期与正式证据解消。"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from ...models.memory_models import LearnerMemory
from ...models import KnowledgeEvidence, now
from ...models.wisdom_models import WisdomQuestionSkill, WisdomSubskill

URGENT_TTL_DAYS = 7
_PREFERENCE_TOPICS = {
    "order": re.compile(r"(?:讲解|教学|学习|呈现)(?:的)?(?:顺序|次序|先后|结构)|顺序偏好|先后偏好|explanationorder"),
    "pace": re.compile(r"(?:讲解|教学|学习|授课)(?:的)?(?:节奏|速度|语速)|节奏偏好|速度偏好|explanationpace"),
    "depth": re.compile(r"(?:讲解|教学|学习|推导|解释)(?:的)?(?:深度|详细程度|详略|粒度)|深度偏好|详略偏好|explanationdepth"),
}
_PREFERENCE_SEPARATORS = re.compile(r"[\s,.;:!?、。‘’“”'\"]+")
_CORE_METADATA_FIELDS = {
    "question_id", "session_id", "error_tag", "confidence_level", "self_note", "is_baseline",
    "accuracy", "attempt_count", "occurrence_count", "source_ref", "detail",
}


def _utc_naive(stamp: datetime) -> datetime:
    return stamp.astimezone(timezone.utc).replace(tzinfo=None) if stamp.tzinfo else stamp


def is_urgent_active(memory: LearnerMemory, as_of: datetime) -> bool:
    return (
        memory.status == "active"
        and memory.urgency == "urgent"
        and (memory.urgent_until is None or _utc_naive(memory.urgent_until) > _utc_naive(as_of))
    )


def effective_urgency(memory: LearnerMemory, as_of: datetime) -> str:
    return "urgent" if is_urgent_active(memory, as_of) else "normal"


def active_urgent_filter(as_of: datetime):
    """数据库计数使用与单条记忆相同的 TTL 边界。"""
    return (
        (LearnerMemory.status == "active")
        & (LearnerMemory.urgency == "urgent")
        & or_(LearnerMemory.urgent_until.is_(None), LearnerMemory.urgent_until > _utc_naive(as_of))
    )


def _normalized(value: str) -> str:
    return _PREFERENCE_SEPARATORS.sub("", unicodedata.normalize("NFKC", value).casefold())


def _preference_topic(memory: LearnerMemory) -> str | None:
    for text in (memory.title, memory.summary):
        normalized = _normalized(text)
        topics = [key for key, pattern in _PREFERENCE_TOPICS.items() if pattern.search(normalized)]
        if topics:
            return topics[0] if len(topics) == 1 else None
    return None


def _core_scope(memory: LearnerMemory):
    return select(LearnerMemory).where(
        LearnerMemory.user_id == memory.user_id,
        LearnerMemory.tier == "core",
        LearnerMemory.memory_kind == "legacy",
        LearnerMemory.subject_id == memory.subject_id,
        LearnerMemory.chapter_id == memory.chapter_id,
        LearnerMemory.knowledge_point_id == memory.knowledge_point_id,
    )


def add_or_reuse_memory(
    db: Session, memory: LearnerMemory, fields: set[str], *, match_title: bool = True,
) -> LearnerMemory:
    """同标题或等值的偏好复用原行，保留引用该行的观察与记录。"""
    if memory.tier != "core" or memory.status != "active":
        db.add(memory)
        db.flush()
        return memory
    title, value, topic = _normalized(memory.title), _normalized(memory.summary), _preference_topic(memory)
    connection = db.connection()
    if connection.dialect.name == "sqlite":
        # Reserve the writer before looking for peers, even if none exist yet.
        if connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql("UPDATE learner_memories SET id = id WHERE 0")
        else:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
    peers = list(db.scalars(_core_scope(memory).order_by(
        (LearnerMemory.status == "active").desc(), LearnerMemory.updated_at.desc(), LearnerMemory.id,
    )))
    existing = next((peer for peer in peers if _normalized(peer.title) == title), None) if match_title else None
    if existing is None and topic:
        existing = next((peer for peer in peers if _preference_topic(peer) == topic
                         and _normalized(peer.summary) == value), None)
    if existing is None:
        db.add(memory)
    else:
        for field in (fields & _CORE_METADATA_FIELDS) | {"summary", "status"}:
            setattr(existing, field, getattr(memory, field))
        existing.updated_at = now()
        memory = existing
    db.flush()
    supersede_conflicting_core_preferences(db, memory)
    return memory


def supersede_conflicting_core_preferences(db: Session, memory: LearnerMemory) -> None:
    if memory.tier != "core" or memory.status != "active" or memory.memory_kind != "legacy":
        return
    topic = _preference_topic(memory)
    if topic is None:
        return
    for peer in db.scalars(_core_scope(memory).where(
        LearnerMemory.status == "active", LearnerMemory.id != memory.id,
    )):
        if _preference_topic(peer) == topic:
            # 合并历史等值副本时也只保留当前写入的活动行。
            peer.status = "superseded"
    db.flush()


def direct_question_skills(db: Session, user_id: str, question_id: str) -> list[tuple[WisdomQuestionSkill, str]]:
    return [
        (link, subject_id)
        for link, subject_id in db.execute(select(WisdomQuestionSkill, WisdomSubskill.subject_id)
            .join(WisdomSubskill, WisdomSubskill.id == WisdomQuestionSkill.sub_skill_id)
            .where(WisdomQuestionSkill.question_id == question_id,
                   WisdomQuestionSkill.attribution == "direct", WisdomSubskill.user_id == user_id))
    ]


def is_formal_success(evidence: KnowledgeEvidence) -> bool:
    detail = getattr(evidence, "detail", None)
    return (
        evidence.source in {"quiz", "photo"} and evidence.correct is True and getattr(evidence, "independent", None) is True
        and not evidence.used_hint and not evidence.used_answer
        and (not isinstance(detail, dict) or detail.get("confidence_level") not in ("guessed", "eliminated"))
    )


def _active_failure_scope(user_id: str):
    return (
        LearnerMemory.user_id == user_id,
        LearnerMemory.memory_kind == "failure_mode",
        LearnerMemory.status == "active",
    )


def resolve_mastered_failure_memories(
    db: Session,
    user_id: str,
    *,
    evidence_at: datetime,
    knowledge_point_id: str | None = None,
    sub_skill_id: str | None = None,
) -> None:
    """调用方已确认正式掌握，发生在最近一次错因之后的证据才可解消。"""
    scopes = []
    if knowledge_point_id is not None:
        scopes.append(LearnerMemory.knowledge_point_id == knowledge_point_id)
    if sub_skill_id is not None:
        scopes.append(LearnerMemory.sub_skill_id == sub_skill_id)
    if not scopes:
        return
    stamp = _utc_naive(evidence_at)
    db.execute(update(LearnerMemory).where(
        *_active_failure_scope(user_id), or_(*scopes), LearnerMemory.updated_at < stamp,
    ).values(status="resolved", urgency="normal", urgent_until=None, updated_at=now()))


def resolve_solid_question_skills(db: Session, evidence: KnowledgeEvidence) -> None:
    if not evidence.question_id or not is_formal_success(evidence):
        return
    from ..wisdom.wisdom_scoring import determine_subskill_status
    from ..wisdom.wisdom_spine import collect_subskill_evidences

    for link, _ in direct_question_skills(db, evidence.user_id, evidence.question_id):
        skill_id = link.sub_skill_id
        failure_id = db.scalar(select(LearnerMemory.id).where(
            *_active_failure_scope(evidence.user_id),
            LearnerMemory.sub_skill_id == skill_id, LearnerMemory.updated_at < _utc_naive(evidence.created_at),
        ).limit(1))
        if failure_id and determine_subskill_status(collect_subskill_evidences(db, evidence.user_id, skill_id)) == "solid":
            resolve_mastered_failure_memories(db, evidence.user_id, sub_skill_id=skill_id, evidence_at=evidence.created_at)
