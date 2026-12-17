"""Scope-aware memory reconciliation and review urgency."""
from __future__ import annotations

import logging
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import now as clock_now
from ...models.memory_models import LearnerMemory

_WORDS = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]+")
_WEAK = re.compile(r"尚未掌握|未掌握|不会|容易混淆|薄弱|错因|\b(?:struggle|cannot|weakness)\b")
_RECOVERED = re.compile(r"已经掌握|已掌握|不再混淆|能独立完成|\b(?:mastered|can now)\b")
_TURN_WEAKNESS = re.compile(r"我(?:总是|还是|仍然|反复|经常|容易)\s*(?:不会|弄错|搞混|混淆|卡在|尚未掌握|未掌握)")
_TURN_PREFERENCE = re.compile(r"(?:我希望)?(?:以后|今后)(?:请|都|麻烦)?\s*(?:先|用|按|把|讲|解释|给)")
_LOGGER = logging.getLogger(__name__)
_SCOPE = ("user_id", "tier", "event_kind", "subject_id", "chapter_id", "knowledge_point_id",
          "sub_skill_id", "wisdom_node_id", "question_id", "session_id")


@dataclass(frozen=True)
class MemoryDecision:
    action: Literal["ADD", "UPDATE", "MERGE", "NOOP"]
    target_id: str | None = None
    duplicate_ids: tuple[str, ...] = ()
    contradiction: bool = False


def _normalize(text: str | None) -> str:
    return unicodedata.normalize("NFKC", text or "").casefold().strip()


def _tokens(text: str) -> set[str]:
    tokens = set()
    for part in _WORDS.findall(text):
        if part.isascii() or len(part) < 2:
            tokens.add(part)
        else:
            tokens.update(part[index:index + 2] for index in range(len(part) - 1))
    return tokens


def _overlap(left: set[str], right: set[str]) -> float:
    return len(left & right) / len(left | right) if left and right else 0.0


def _kind(memory: LearnerMemory) -> str:
    return memory.memory_kind or "legacy"


def is_weakness(memory: LearnerMemory) -> bool:
    if _kind(memory) == "failure_mode":
        return True
    text = _normalize(f"{memory.title or ''} {memory.summary or ''}")
    return bool(_WEAK.search(text) or (memory.error_tag and memory.error_tag != "other"
                and memory.tier in {"subject", "chapter"} and not memory.is_baseline))


def claims_recovery(memory: LearnerMemory) -> bool:
    summary = _normalize(memory.summary)
    return bool(_RECOVERED.search(summary) and not _WEAK.search(summary))


def decide_memory_action(candidate: LearnerMemory, existing_memories: list[LearnerMemory]) -> MemoryDecision:
    """Compare active peers in the same scope without using self-report as mastery evidence."""
    title, summary = _normalize(candidate.title), _normalize(candidate.summary)
    concepts = _tokens(title)
    details = _tokens(summary)
    matches = []
    for peer in existing_memories:
        if (peer.status != "active" or _kind(peer) != _kind(candidate)
                or any(getattr(peer, field) != getattr(candidate, field) for field in _SCOPE)):
            continue
        if candidate.error_tag and peer.error_tag and candidate.error_tag != peer.error_tag:
            continue
        peer_title, peer_summary = _normalize(peer.title), _normalize(peer.summary)
        exact = (title, summary) == (peer_title, peer_summary)
        same_title = bool(title and title == peer_title and title != f"{candidate.tier}记忆")
        title_overlap = _overlap(concepts, _tokens(peer_title))
        if exact or same_title or (title_overlap >= 0.5 and _overlap(details, _tokens(peer_summary)) >= 0.45):
            matches.append((peer, exact, same_title))
    if not matches:
        return MemoryDecision("ADD")
    peer, exact, same_title = max(matches, key=lambda match: (match[1], match[2]))
    duplicates = tuple(other.id for other, _, _ in matches if other is not peer)
    if is_weakness(peer) and claims_recovery(candidate):
        return MemoryDecision("NOOP", peer.id, contradiction=True)
    if claims_recovery(peer) and is_weakness(candidate):
        return MemoryDecision("UPDATE", peer.id, duplicates, contradiction=True)
    if duplicates or (not exact and not same_title) or (
        same_title and is_weakness(peer) and is_weakness(candidate) and not exact
    ):
        return MemoryDecision("MERGE", peer.id, duplicates)
    if exact:
        return MemoryDecision("NOOP", peer.id)
    return MemoryDecision("UPDATE", peer.id)


def _utc(stamp: datetime) -> datetime:
    return stamp.astimezone(timezone.utc) if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def compute_decay_urgency(memory: LearnerMemory, now: datetime) -> float:
    """Exponential forgetting weighted by importance, observed repetitions and review recency."""
    if memory.status != "active" or memory.is_baseline or not is_weakness(memory):
        return 0.0
    detail = memory.detail or {}
    importance = detail.get("importance")
    reviews = detail.get("review_count")
    reviews = max(0, min(12, reviews)) if type(reviews) is int else 0
    occurrences = max(1, min(5, memory.occurrence_count or 1))
    weight = max(1, min(5, importance)) if type(importance) is int else occurrences
    reviewed_at = detail.get("last_reviewed_at")
    anchor = memory.created_at or memory.updated_at or now
    if isinstance(reviewed_at, str):
        try:
            anchor = max(_utc(anchor), _utc(datetime.fromisoformat(reviewed_at)))
        except ValueError:
            pass
    age_days = max(0.0, (_utc(now) - _utc(anchor)).total_seconds() / 86400)
    half_life = (3 + 2 * reviews) / (1 + 0.25 * (occurrences - 1))
    return weight * -math.expm1(-math.log(2) * age_days / half_life)


def select_wakeup_memories(
    db: Session, user_id: str, limit: int = 5, *, subject_id: str | None = None,
) -> list[LearnerMemory]:
    if limit <= 0:
        return []
    now = clock_now()
    query = select(LearnerMemory).where(
        LearnerMemory.user_id == user_id, LearnerMemory.status == "active",
        LearnerMemory.is_baseline.is_(False),
    )
    if subject_id:
        query = query.where(LearnerMemory.subject_id.is_(None) | (LearnerMemory.subject_id == subject_id))
    rows = db.scalars(query.order_by(LearnerMemory.id))
    ranked = sorted(((compute_decay_urgency(row, now), row) for row in rows),
                    key=lambda item: item[0], reverse=True)
    return [row for score, row in ranked if score >= 0.5][:limit]


def consolidate_turn_memory(factory, user_id: str, question: str, subject_id: str | None = None) -> None:
    """Reconcile one explicit learner statement in an isolated, best-effort transaction."""
    try:
        from .memory_bank import MemoryCreateIn, create_memory
        from ..teaching import exam_mode

        statement = question.strip()
        if not 6 <= len(statement) <= 180 or re.search(r'[\r\n`"“”]', statement):
            return
        if weakness := _TURN_WEAKNESS.match(statement):
            topic = re.split(r"[，。；！？,;!?]", statement[weakness.end():], maxsplit=1)[0].strip()
            if not topic:
                return
            title, error_tag = f"学习薄弱点 {topic[:45]}", "concept"
        elif _TURN_PREFERENCE.match(statement) and re.search(r"例题|举例|讲解|推导|解释|公式|练习", statement):
            title, error_tag = "讲解顺序偏好" if "先" in statement else "讲解偏好", None
        else:
            return
        with factory.begin() as db:
            exam_mode.lock(db)
            if exam_mode.active_for(db) is None:
                create_memory(db, MemoryCreateIn(
                    tier="subject" if error_tag and subject_id else "core",
                    subject_id=subject_id if error_tag else None, title=title, summary=statement,
                    error_tag=error_tag, source_ref="chat_memory",
                ), user_id, reconcile_observation=True)
    except Exception:
        _LOGGER.debug("对话学情记忆整理失败", exc_info=True)


def importance_score(access_frequency, time_decay, signal_strength, dedup_penalty):
    """Frequency is a count. Other factors range from zero to one, decay means retention."""
    def unit(value):
        return max(0.0, min(1.0, value))

    return unit(0.3 * unit(access_frequency / 5) + 0.3 * unit(time_decay)
                + 0.4 * unit(signal_strength) - 0.25 * unit(dedup_penalty))


def fold_old_events(db, uid, now):
    rows = db.scalars(select(LearnerMemory).where(
        LearnerMemory.user_id == uid, LearnerMemory.tier == "event", LearnerMemory.status == "active",
        LearnerMemory.memory_kind == "legacy", LearnerMemory.urgency == "normal",
        LearnerMemory.is_baseline.is_(False), LearnerMemory.event_kind.in_(["questioning", "self_eval"]),
    ).order_by(LearnerMemory.updated_at.desc(), LearnerMemory.id))
    seen = set()
    count = 0
    for row in rows:
        key = (row.subject_id, row.chapter_id, row.knowledge_point_id, _normalize(row.summary))
        duplicate = key in seen
        seen.add(key)
        days = (_utc(now)-_utc(row.updated_at)).days
        if days < 90 or row.error_tag or is_weakness(row) or row.question_id or row.source_ref:
            continue
        detail = row.detail or {}
        frequency = detail.get("access_frequency", row.occurrence_count)
        signal = detail.get("importance", 1)
        if type(frequency) is not int or type(signal) not in (float, int):
            continue
        if importance_score(frequency, 2**(-days/30), signal/5, duplicate) < 0.2:
            row.status = "superseded"
            count += 1
    return count


def periodic_fold(db, uid, stamp):
    """Run on the first assistant turn of each day, in the same transaction."""
    from ...models import ChatMessage

    start = stamp.replace(hour=0, minute=0, second=0, microsecond=0)
    previous = db.scalar(select(ChatMessage.id).where(
        ChatMessage.user_id == uid, ChatMessage.role == "assistant",
        ChatMessage.created_at >= start, ChatMessage.created_at < stamp,
    ).limit(1))
    if previous is None:
        fold_old_events(db, uid, stamp)
