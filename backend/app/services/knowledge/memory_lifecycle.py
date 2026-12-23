"""知域：核心偏好替代、急诊有效期与正式证据解消。"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from ...models.memory_models import LearnerMemory
from ...models import KnowledgeEvidence, Subject, now
from ...models.wisdom_models import WisdomQuestionSkill, WisdomSubskill
from .evidence_policy import base_promotion_eligible
from .memory_self_manage import claims_recovery, decide_memory_action, is_weakness, select_wakeup_memories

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


def _reserve_writer(db: Session) -> None:
    connection = db.connection()
    if connection.dialect.name == "sqlite":
        # Reserve the writer before looking for peers, even if none exist yet.
        if connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql("UPDATE learner_memories SET id = id WHERE 0")
        else:
            connection.exec_driver_sql("BEGIN IMMEDIATE")


def _reconcile_memory(db: Session, memory: LearnerMemory, fields: set[str]) -> LearnerMemory:
    peers = list(db.scalars(select(LearnerMemory).where(
        LearnerMemory.user_id == memory.user_id, LearnerMemory.tier == memory.tier,
        LearnerMemory.status == "active", LearnerMemory.memory_kind == (memory.memory_kind or "legacy"),
        LearnerMemory.subject_id == memory.subject_id, LearnerMemory.chapter_id == memory.chapter_id,
        LearnerMemory.knowledge_point_id == memory.knowledge_point_id,
    ).order_by(LearnerMemory.updated_at.desc(), LearnerMemory.id)))
    decision = decide_memory_action(memory, peers)
    if decision.action == "ADD":
        db.add(memory)
        db.flush()
        return memory
    by_id = {peer.id: peer for peer in peers}
    target = by_id[decision.target_id]
    if decision.action == "NOOP":
        return target
    old_summary = target.summary
    for field in (fields & _CORE_METADATA_FIELDS) - {"detail", "occurrence_count"}:
        setattr(target, field, getattr(memory, field))
    target.detail = {**(target.detail or {}), **(memory.detail or {})}
    target.summary = memory.summary
    target.updated_at = now()
    if decision.action == "MERGE":
        variants = (memory.summary, old_summary, *(by_id[key].summary for key in decision.duplicate_ids))
        target.summary = "\n".join(dict.fromkeys(line for summary in variants for line in summary.splitlines()))[:2000]
        target.occurrence_count = max(target.occurrence_count or 1, memory.occurrence_count or 1,
                                      *(by_id[key].occurrence_count or 1 for key in decision.duplicate_ids))
        for key in decision.duplicate_ids:
            by_id[key].status = "superseded"
    db.flush()
    return target


def add_or_reuse_memory(
    db: Session, memory: LearnerMemory, fields: set[str], *, match_title: bool = True,
    reconcile_observation: bool = False,
) -> LearnerMemory:
    """保留稳定的偏好和弱项记忆行，避免重复观察失去引用。"""
    topic = _preference_topic(memory)
    if (memory.status == "active" and memory.tier != "event" and not memory.is_baseline
            and (reconcile_observation or (topic is None and (is_weakness(memory) or claims_recovery(memory))))):
        _reserve_writer(db)
        memory = _reconcile_memory(db, memory, fields)
        if topic:
            supersede_conflicting_core_preferences(db, memory)
        return memory
    if memory.tier != "core" or memory.status != "active":
        db.add(memory)
        db.flush()
        return memory
    title, value = _normalized(memory.title), _normalized(memory.summary)
    _reserve_writer(db)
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


def _terms(text):
    words = re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]+", unicodedata.normalize("NFKC", text).casefold())
    return {part for word in words for part in (
        [word] if word.isascii() or len(word) <= 2 else [word[i:i+2] for i in range(len(word)-1)]
    )}


def recall_relevant_memories(db, user_id, query, subject_id=None, limit=8):
    if limit <= 0:
        return []
    terms, stamp = _terms(query[:4000]), now()
    stmt = select(LearnerMemory).where(
        LearnerMemory.user_id == user_id, LearnerMemory.status == "active",
        LearnerMemory.is_baseline.is_(False),
        or_(LearnerMemory.tier.in_(("core", "subject", "chapter")), LearnerMemory.memory_kind == "failure_mode"),
    )
    if subject_id:
        stmt = stmt.where(or_(LearnerMemory.subject_id.is_(None), LearnerMemory.subject_id == subject_id))
    subject_terms = {key: _terms(name) for key, name in db.execute(
        select(Subject.id, Subject.name).where(Subject.user_id == user_id)
    )}
    ranked = []
    for row in db.scalars(stmt):
        tags = f"{row.error_tag or ''} {(row.detail or {}).get('tags', '')}"
        hits = (6 * len(terms & _terms(tags)) + 4 * len(terms & _terms(row.title))
                + 2 * len(terms & _terms(row.summary + ' ' + (row.self_note or ''))))
        same = bool(subject_id and subject_id == row.subject_id)
        urgent = is_urgent_active(row, stamp)
        hits += 3 * len(terms & subject_terms.get(row.subject_id, set()))
        if not (hits or same or urgent or row.tier == "core"):
            continue
        age = max(0, (stamp - _utc_naive(row.updated_at)).days)
        score = hits + 3 * same + 2 * urgent + 1 / (1 + age / 14)
        ranked.append((score, row.updated_at, row.id, row))
    return [item[-1] for item in sorted(ranked, reverse=True)[:limit]]


def wakeup_candidates(db: Session, user_id: str, subject_id: str | None, query=None) -> list[LearnerMemory]:
    if query is not None:
        return recall_relevant_memories(db, user_id, query, subject_id)
    weaknesses = select_wakeup_memories(db, user_id, limit=4, subject_id=subject_id)
    preferences = []
    query = select(LearnerMemory).where(
        LearnerMemory.user_id == user_id, LearnerMemory.status == "active", LearnerMemory.tier == "core",
        LearnerMemory.memory_kind == "legacy", LearnerMemory.is_baseline.is_(False),
    )
    if subject_id:
        query = query.where(LearnerMemory.subject_id.is_(None) | (LearnerMemory.subject_id == subject_id))
    for row in db.scalars(query.order_by(LearnerMemory.updated_at.desc(), LearnerMemory.id)):
        if (_preference_topic(row) or re.search(r"偏好|preference", row.title, re.I)) and not is_weakness(row):
            preferences.append(row)
            if len(preferences) == 4:
                break
    return [*weaknesses[:3], *preferences[:1], *weaknesses[3:], *preferences[1:]][:4]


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
    if not base_promotion_eligible(
        getattr(evidence, "independent", None),
        used_hint=bool(evidence.used_hint),
        used_answer=bool(evidence.used_answer),
        detail=detail,
    ):
        return False
    if evidence.correct is not True:
        return False
    if evidence.source in {"quiz", "photo"}:
        return not isinstance(detail, dict) or detail.get("promotion_eligible", True) is True
    if evidence.source == "review":
        return isinstance(detail, dict) and detail.get("promotion_eligible") is True
    return False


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
    if knowledge_point_id is not None:
        rows = db.scalars(select(LearnerMemory).where(
            LearnerMemory.user_id == user_id, LearnerMemory.knowledge_point_id == knowledge_point_id,
            LearnerMemory.memory_kind == "legacy", LearnerMemory.tier != "event",
            LearnerMemory.status == "active", LearnerMemory.is_baseline.is_(False), LearnerMemory.updated_at < stamp,
        ))
        for memory in rows:
            if is_weakness(memory):
                memory.status, memory.urgency, memory.urgent_until = "resolved", "normal", None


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
