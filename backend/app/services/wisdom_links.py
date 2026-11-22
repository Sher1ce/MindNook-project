"""知域：S1-B 跨专题有向关联边（prerequisite / exam_combo / shared_weakness）构建、评估与图边查询。"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Document, KnowledgeEvidence, KnowledgePrerequisite, Subject, now
from ..wisdom_models import (
    WisdomLink,
    WisdomMicroCheck,
    WisdomNode,
    WisdomNodePoint,
    WisdomNodeSkill,
    WisdomPolicyLog,
    WisdomProfileAnchor,
    WisdomQuestionSkill,
    WisdomSubskill,
)
from ..wisdom_schemas import WisdomLinkOut, WisdomLinksRecomputeOut
from .wisdom_graph_algo import (
    CrossNodePair,
    GraphEdge,
    estimate_shared_weakness_confidence,
)
from .wisdom_spine import rebuild_subject_spine

__all__ = [
    "list_wisdom_links",
    "recompute_subject_links",
    "get_active_graph_edges",
]


@dataclass(frozen=True)
class _NodeAttempt:
    attempt_id: str
    node_id: str
    is_correct: bool
    signature: str | None
    observed_at: datetime


def _owned_subject(db: Session, subject_id: str, uid: str) -> Subject:
    row = db.get(Subject, subject_id)
    if row is None or row.user_id != uid:
        raise HTTPException(404, "未找到指定学科")
    return row


def _upsert_link(
    db: Session,
    uid: str,
    subject_id: str,
    *,
    from_node_id: str,
    to_node_id: str,
    kind: str,
    sub_skill_id: str | None,
    confidence: float,
    sample_stats: dict[str, Any],
    provenance: dict[str, Any],
    status: str,
) -> tuple[WisdomLink | None, bool]:
    if not from_node_id or not to_node_id or from_node_id == to_node_id:
        return None, False
    stmt = select(WisdomLink).where(
        WisdomLink.user_id == uid,
        WisdomLink.from_node_id == from_node_id,
        WisdomLink.to_node_id == to_node_id,
        WisdomLink.kind == kind,
        WisdomLink.sub_skill_id.is_(None) if sub_skill_id is None else WisdomLink.sub_skill_id == sub_skill_id,
    )
    existing = db.scalar(stmt)
    clamped = round(max(0.0, min(1.0, float(confidence))), 4)
    stamp = now()
    if existing is None:
        row = WisdomLink(
            user_id=uid,
            subject_id=subject_id,
            from_node_id=from_node_id,
            to_node_id=to_node_id,
            kind=kind,
            sub_skill_id=sub_skill_id,
            confidence=clamped,
            sample_stats_json=dict(sample_stats),
            provenance_json=dict(provenance),
            status=status,
            created_at=stamp,
            updated_at=stamp,
        )
        db.add(row)
        db.flush()
        return row, True
    existing.subject_id = subject_id
    existing.confidence = clamped
    existing.sample_stats_json = dict(sample_stats)
    existing.provenance_json = dict(provenance)
    existing.status = status
    existing.updated_at = stamp
    db.flush()
    return existing, False


def list_wisdom_links(
    db: Session,
    user_id: str | None = None,
    *,
    subject_id: str | None = None,
    node_id: str | None = None,
    status: str | None = None,
) -> list[WisdomLinkOut]:
    """查询用户智慧库关联边；node_id 匹配入边或出边。"""
    uid = user_id or get_settings().default_user_id
    if subject_id is not None:
        _owned_subject(db, subject_id, uid)
    stmt = select(WisdomLink).where(WisdomLink.user_id == uid)
    if subject_id is not None:
        stmt = stmt.where(WisdomLink.subject_id == subject_id)
    if node_id is not None:
        stmt = stmt.where(or_(WisdomLink.from_node_id == node_id, WisdomLink.to_node_id == node_id))
    if status is not None:
        stmt = stmt.where(WisdomLink.status == status)
    rows = list(db.scalars(stmt.order_by(WisdomLink.confidence.desc(), WisdomLink.updated_at.desc())))
    rows.sort(key=lambda r: (0 if r.status == "active" else (1 if r.status == "candidate" else 2), -float(r.confidence), r.id))
    return [WisdomLinkOut.model_validate(r) for r in rows]


def _is_assisted_or_guess_payload(payload: str | None) -> bool:
    if not payload or not payload.startswith("{"):
        return False
    try:
        parsed = json.loads(payload)
        if isinstance(parsed, dict):
            return bool(parsed.get("used_hint")) or bool(parsed.get("self_reported_guess"))
    except ValueError:
        pass
    return False


def _collect_node_attempts_for_skill(
    db: Session,
    uid: str,
    skill_id: str,
    node_ids: set[str],
    point_to_node: dict[str, str],
    since: datetime,
) -> dict[str, list[_NodeAttempt]]:
    by_node: dict[str, list[_NodeAttempt]] = defaultdict(list)

    q_links = list(
        db.execute(
            select(WisdomQuestionSkill.question_id, WisdomQuestionSkill.node_id)
            .where(
                WisdomQuestionSkill.sub_skill_id == skill_id,
                WisdomQuestionSkill.attribution == "direct",
            )
        ).all()
    )
    q_to_node = {qid: nid for qid, nid in q_links if nid in node_ids}
    if q_to_node:
        ev_rows = list(
            db.scalars(
                select(KnowledgeEvidence)
                .where(
                    KnowledgeEvidence.user_id == uid,
                    KnowledgeEvidence.question_id.in_(list(q_to_node.keys())),
                    KnowledgeEvidence.source.in_(("quiz", "photo")),
                    KnowledgeEvidence.independent.is_(True),
                    KnowledgeEvidence.correct.is_not(None),
                    KnowledgeEvidence.created_at >= since,
                )
                .order_by(KnowledgeEvidence.created_at.asc(), KnowledgeEvidence.id.asc())
            )
        )
        seen_keys: set[str] = set()
        for ev in ev_rows:
            if ev.used_hint or ev.used_answer:
                continue
            dkey = ev.dedupe_key or ev.id
            if dkey in seen_keys:
                continue
            seen_keys.add(dkey)
            nid = q_to_node.get(ev.question_id or "")
            if nid:
                sig = (ev.detail or {}).get("matched_signature") if isinstance(ev.detail, dict) else None
                by_node[nid].append(_NodeAttempt(f"ev:{ev.id}", nid, bool(ev.correct), sig, ev.created_at))

    chk_rows = list(
        db.scalars(
            select(WisdomMicroCheck)
            .where(
                WisdomMicroCheck.user_id == uid,
                WisdomMicroCheck.direct_subskill_id == skill_id,
                WisdomMicroCheck.status == "submitted",
                WisdomMicroCheck.outcome.in_(("pass", "signature_error", "other_wrong")),
                WisdomMicroCheck.created_at >= since,
            )
            .order_by(WisdomMicroCheck.created_at.asc(), WisdomMicroCheck.check_id.asc())
        )
    )
    for chk in chk_rows:
        if _is_assisted_or_guess_payload(chk.answer_payload):
            continue
        nid = point_to_node.get(chk.knowledge_point_id or "")
        if nid and nid in node_ids:
            ts = chk.submitted_at or chk.created_at
            by_node[nid].append(_NodeAttempt(f"mc:{chk.check_id}", nid, chk.outcome == "pass", chk.matched_signature, ts))

    for nid in by_node:
        by_node[nid].sort(key=lambda a: (a.observed_at, a.attempt_id))
    return by_node


def _pair_cross_node_attempts(
    attempts_a: list[_NodeAttempt],
    attempts_b: list[_NodeAttempt],
    interventions: list[datetime],
) -> list[CrossNodePair]:
    pairs: list[CrossNodePair] = []
    used_b: set[int] = set()
    for att_a in attempts_a:
        matched_idx: int | None = None
        for idx, att_b in enumerate(attempts_b):
            if idx in used_b:
                continue
            if att_b.observed_at >= att_a.observed_at:
                matched_idx = idx
                break
        if matched_idx is None:
            continue
        used_b.add(matched_idx)
        att_b = attempts_b[matched_idx]
        intervened = any(att_a.observed_at < ts < att_b.observed_at for ts in interventions)
        a_err = not att_a.is_correct
        b_err = (not att_b.is_correct) and (
            not att_a.signature or not att_b.signature or att_a.signature == att_b.signature
        )
        pairs.append(
            CrossNodePair(
                attempt_id_a=att_a.attempt_id,
                attempt_id_b=att_b.attempt_id,
                a_had_error=a_err,
                b_had_same_error=b_err,
                observed_at=att_b.observed_at,
                intervened_between=intervened,
            )
        )
    return pairs


def recompute_subject_links(
    db: Session,
    user_id: str | None,
    subject_id: str,
) -> WisdomLinksRecomputeOut:
    """重算学科全部关联边：prerequisite / exam_combo / shared_weakness（90 天对照估计）。"""
    uid = user_id or get_settings().default_user_id
    _owned_subject(db, subject_id, uid)
    nodes = list(
        db.scalars(
            select(WisdomNode)
            .where(WisdomNode.user_id == uid, WisdomNode.subject_id == subject_id, WisdomNode.status == "active")
            .order_by(WisdomNode.spine_order.asc(), WisdomNode.id.asc())
        )
    )
    if not nodes:
        rebuild_subject_spine(db, uid, subject_id)
        nodes = list(
            db.scalars(
                select(WisdomNode)
                .where(WisdomNode.user_id == uid, WisdomNode.subject_id == subject_id, WisdomNode.status == "active")
                .order_by(WisdomNode.spine_order.asc(), WisdomNode.id.asc())
            )
        )
    node_ids = {n.id for n in nodes}
    created_count = updated_count = evaluated_pairs = 0
    if len(node_ids) < 2:
        links = list_wisdom_links(db, uid, subject_id=subject_id)
        return WisdomLinksRecomputeOut(subject_id=subject_id, links=links)

    # 1. prerequisite 边（先修 -> 后继）
    point_to_node: dict[str, str] = {}
    for nid, pid in db.execute(
        select(WisdomNodePoint.node_id, WisdomNodePoint.point_id).where(WisdomNodePoint.node_id.in_(node_ids))
    ).all():
        point_to_node.setdefault(pid, nid)

    if point_to_node:
        prereqs = list(
            db.scalars(
                select(KnowledgePrerequisite).where(
                    KnowledgePrerequisite.user_id == uid,
                    KnowledgePrerequisite.point_id.in_(list(point_to_node.keys())),
                    KnowledgePrerequisite.prerequisite_id.in_(list(point_to_node.keys())),
                )
            )
        )
        seen_prereq: set[tuple[str, str]] = set()
        for edge in prereqs:
            src_node = point_to_node.get(edge.prerequisite_id)
            dst_node = point_to_node.get(edge.point_id)
            if not src_node or not dst_node or src_node == dst_node or (src_node, dst_node) in seen_prereq:
                continue
            seen_prereq.add((src_node, dst_node))
            row, is_new = _upsert_link(
                db, uid, subject_id,
                from_node_id=src_node, to_node_id=dst_node,
                kind="prerequisite", sub_skill_id=None,
                confidence=0.85,
                sample_stats={"source_edges": 1},
                provenance={"source": "knowledge_prerequisites"},
                status="active",
            )
            if row is not None:
                created_count += int(is_new)
                updated_count += int(not is_new)

    # 2. exam_combo 边（同资料考情锚点共现，规范端序 min(a,b) -> max(a,b)）
    anchor_rows = list(
        db.execute(
            select(WisdomProfileAnchor.document_id, WisdomProfileAnchor.node_id)
            .join(Document, Document.id == WisdomProfileAnchor.document_id)
            .where(
                WisdomProfileAnchor.node_id.in_(node_ids),
                WisdomProfileAnchor.source_revision == Document.wisdom_source_revision,
                Document.user_id == uid,
                Document.superseded_by.is_(None),
            )
        ).all()
    )
    doc_nodes: dict[str, set[str]] = defaultdict(set)
    for doc_id, nid in anchor_rows:
        doc_nodes[doc_id].add(nid)
    total_docs = len(doc_nodes)
    pair_docs: dict[tuple[str, str], int] = defaultdict(int)
    for nset in doc_nodes.values():
        ordered = sorted(nset)
        for i, a in enumerate(ordered):
            for b in ordered[i + 1 :]:
                pair_docs[(a, b)] += 1
    for (a, b), cnt in sorted(pair_docs.items()):
        conf = cnt / max(1, total_docs)
        row, is_new = _upsert_link(
            db, uid, subject_id,
            from_node_id=a, to_node_id=b,
            kind="exam_combo", sub_skill_id=None,
            confidence=conf,
            sample_stats={"co_documents": cnt, "total_documents": total_docs},
            provenance={"source": "exam_anchor_cooccurrence"},
            status="active" if cnt >= 2 else "candidate",
        )
        if row is not None:
            created_count += int(is_new)
            updated_count += int(not is_new)

    # 3. shared_weakness 边（共享子技能 + 90 天非干预方向性对照 Beta 估计）
    stamp = now()
    since = stamp - timedelta(days=90)
    skill_nodes: dict[str, list[str]] = defaultdict(list)
    for nid, sid in db.execute(
        select(WisdomNodeSkill.node_id, WisdomNodeSkill.sub_skill_id)
        .join(WisdomSubskill, WisdomSubskill.id == WisdomNodeSkill.sub_skill_id)
        .where(
            WisdomNodeSkill.node_id.in_(node_ids),
            WisdomSubskill.user_id == uid,
            WisdomSubskill.status != "archived",
        )
    ).all():
        if nid not in skill_nodes[sid]:
            skill_nodes[sid].append(nid)

    evaluated_sw_keys: set[tuple[str, str, str | None]] = set()
    for sid, linked_nodes in skill_nodes.items():
        if len(linked_nodes) < 2:
            continue
        attempts_by_node = _collect_node_attempts_for_skill(db, uid, sid, set(linked_nodes), point_to_node, since)
        interventions = list(
            db.scalars(
                select(WisdomPolicyLog.created_at).where(
                    WisdomPolicyLog.user_id == uid,
                    WisdomPolicyLog.sub_skill_id == sid,
                    WisdomPolicyLog.created_at >= since,
                    or_(
                        WisdomPolicyLog.assisted.is_(True),
                        WisdomPolicyLog.action.in_(("DIRECT_EXPLAIN", "SCAFFOLD_HINT")),
                    ),
                )
            )
        )
        ordered_nodes = sorted(linked_nodes)
        for src in ordered_nodes:
            for dst in ordered_nodes:
                if src == dst:
                    continue
                pairs = _pair_cross_node_attempts(attempts_by_node.get(src, []), attempts_by_node.get(dst, []), interventions)
                if not pairs:
                    continue
                evaluated_sw_keys.add((src, dst, sid))
                evaluated_pairs += 1
                est = estimate_shared_weakness_confidence(pairs, now_utc=stamp)
                row, is_new = _upsert_link(
                    db, uid, subject_id,
                    from_node_id=src, to_node_id=dst,
                    kind="shared_weakness", sub_skill_id=sid,
                    confidence=est.confidence,
                    sample_stats={
                        "error_group_n": est.error_group_n,
                        "error_group_hits": est.error_group_hits,
                        "pass_group_n": est.pass_group_n,
                        "pass_group_hits": est.pass_group_hits,
                        "distinct_days": est.distinct_days,
                        "eligible_active": est.eligible_active,
                    },
                    provenance={"source": "shared_subskill_controlled_beta", "sub_skill_id": sid},
                    status=est.recommended_status,
                )
                if row is not None:
                    created_count += int(is_new)
                    updated_count += int(not is_new)

    # 近 90 天内无任何有效配对的陈旧 active shared_weakness 边必须降级回 candidate 并清零统计
    stale_active_sw = list(
        db.scalars(
            select(WisdomLink).where(
                WisdomLink.user_id == uid,
                WisdomLink.subject_id == subject_id,
                WisdomLink.kind == "shared_weakness",
                WisdomLink.status == "active",
            )
        )
    )
    for stale_link in stale_active_sw:
        key = (stale_link.from_node_id, stale_link.to_node_id, stale_link.sub_skill_id)
        if key not in evaluated_sw_keys:
            stale_link.status = "candidate"
            stale_link.confidence = 0.0
            stale_link.sample_stats_json = {
                "error_group_n": 0,
                "error_group_hits": 0,
                "pass_group_n": 0,
                "pass_group_hits": 0,
                "distinct_days": 0,
                "eligible_active": False,
            }
            stale_link.updated_at = stamp
            updated_count += 1

    db.flush()
    all_links = list_wisdom_links(db, uid, subject_id=subject_id)
    return WisdomLinksRecomputeOut(
        subject_id=subject_id,
        evaluated_pairs=evaluated_pairs,
        created_count=created_count,
        updated_count=updated_count,
        active_count=sum(1 for ln in all_links if ln.status == "active"),
        candidate_count=sum(1 for ln in all_links if ln.status == "candidate"),
        archived_count=sum(1 for ln in all_links if ln.status == "archived"),
        links=all_links,
    )


def get_active_graph_edges(db: Session, user_id: str | None, subject_id: str | None) -> list[GraphEdge]:
    """为 WisdomRouter 提供非归档图边列表（供 1-hop 有界传播使用）。"""
    if not subject_id:
        return []
    uid = user_id or get_settings().default_user_id
    rows = list(
        db.scalars(
            select(WisdomLink).where(
                WisdomLink.user_id == uid,
                WisdomLink.subject_id == subject_id,
                WisdomLink.status.in_(("active", "candidate")),
            )
        )
    )
    return [
        GraphEdge(
            from_node_id=r.from_node_id,
            to_node_id=r.to_node_id,
            kind=r.kind,  # type: ignore[arg-type]
            confidence=float(r.confidence or 0.0),
            status=r.status,  # type: ignore[arg-type]
            trigger=1.0,
            sub_skill_id=r.sub_skill_id,
        )
        for r in rows
    ]
