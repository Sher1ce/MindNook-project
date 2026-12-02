"""知域：S1-B 近似子技能完全连接聚类批处理与快照可逆撤销回放服务。"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..platform.auth_context import current_user_id
from ...models.memory_models import LearnerMemory
from ...models import Subject, now
from ...models.wisdom_models import (
    WisdomNodeSkill,
    WisdomQuestionSkill,
    WisdomSubskill,
    WisdomSubskillMerge,
)
from ...schemas.wisdom_schemas import (
    WisdomClusterRunOut,
    WisdomSubskillMergeOut,
    WisdomSubskillMergeRevertOut,
)
from ..teaching import exam_guard
from .wisdom_graph_algo import ClusterCandidate, propose_subskill_clusters

__all__ = [
    "run_subskill_clustering_batch",
    "revert_subskill_merge",
]


def _owned_subject(db: Session, subject_id: str, uid: str) -> Subject:
    row = db.get(Subject, subject_id)
    if row is None or row.user_id != uid:
        raise HTTPException(404, "未找到指定学科")
    return row


def _owned_merge(db: Session, merge_id: str, uid: str) -> WisdomSubskillMerge:
    row = db.get(WisdomSubskillMerge, merge_id)
    if row is None or row.user_id != uid:
        raise HTTPException(404, "未找到指定子技能合并记录")
    return row


def run_subskill_clustering_batch(
    db: Session,
    user_id: str | None,
    subject_id: str,
) -> WisdomClusterRunOut:
    """扫描同学科活跃 candidate 子技能并执行严格非传递完全连接聚类合并（保留完整撤销快照）。"""
    exam_guard.guard(db)
    uid = user_id or current_user_id()
    _owned_subject(db, subject_id, uid)

    rows = list(
        db.scalars(
            select(WisdomSubskill)
            .where(
                WisdomSubskill.user_id == uid,
                WisdomSubskill.subject_id == subject_id,
                WisdomSubskill.status == "candidate",
            )
            .order_by(WisdomSubskill.created_at.asc(), WisdomSubskill.id.asc())
        )
    )
    if not rows:
        return WisdomClusterRunOut(subject_id=subject_id, scanned_skills=0)

    by_id = {sk.id: sk for sk in rows}
    node_counts = dict(
        db.execute(
            select(WisdomNodeSkill.sub_skill_id, func.count(WisdomNodeSkill.node_id))
            .where(WisdomNodeSkill.sub_skill_id.in_(list(by_id.keys())))
            .group_by(WisdomNodeSkill.sub_skill_id)
        ).all()
    )
    q_counts = dict(
        db.execute(
            select(WisdomQuestionSkill.sub_skill_id, func.count(WisdomQuestionSkill.question_id))
            .where(WisdomQuestionSkill.sub_skill_id.in_(list(by_id.keys())))
            .group_by(WisdomQuestionSkill.sub_skill_id)
        ).all()
    )

    candidates = [
        ClusterCandidate(
            skill_id=sk.id,
            operation=sk.operation,
            object_desc=sk.object_desc or "",
            condition_desc=sk.condition_desc or "",
            observable_output=sk.observable_output or "",
            grading_contract_type=str((sk.grading_contract_json or {}).get("kind") or (sk.grading_contract_json or {}).get("type") or ""),
            title=sk.title or "",
            grading_contract=sk.grading_contract_json if isinstance(sk.grading_contract_json, dict) else None,
            support_count=1 + int(node_counts.get(sk.id, 0)) + int(q_counts.get(sk.id, 0)),
        )
        for sk in rows
    ]
    proposal = propose_subskill_clusters(candidates)
    merges_out: list[WisdomSubskillMergeOut] = []
    stamp = now()

    for group in proposal.auto_merge_groups:
        target = by_id.get(group.target_skill_id)
        if target is None or target.status == "archived":
            continue
        for src_id in group.member_skill_ids:
            if src_id == target.id:
                continue
            source = by_id.get(src_id)
            if source is None or source.status == "archived":
                continue

            src_node_links = list(
                db.scalars(select(WisdomNodeSkill).where(WisdomNodeSkill.sub_skill_id == source.id))
            )
            tgt_node_ids = set(
                db.scalars(select(WisdomNodeSkill.node_id).where(WisdomNodeSkill.sub_skill_id == target.id))
            )
            src_q_links = list(
                db.scalars(select(WisdomQuestionSkill).where(WisdomQuestionSkill.sub_skill_id == source.id))
            )
            tgt_q_ids = set(
                db.scalars(select(WisdomQuestionSkill.question_id).where(WisdomQuestionSkill.sub_skill_id == target.id))
            )
            src_memories = list(
                db.scalars(
                    select(LearnerMemory).where(
                        LearnerMemory.user_id == uid,
                        LearnerMemory.sub_skill_id == source.id,
                    )
                )
            )

            target_aliases_before = list(target.aliases_json or [])
            merged_aliases = list(
                dict.fromkeys(
                    [
                        *target_aliases_before,
                        *(source.aliases_json or []),
                        *([] if not source.title or source.title == target.title else [source.title]),
                    ]
                )
            )

            added_target_node_ids: list[str] = []
            node_links_snap: list[dict[str, Any]] = []
            for nl in src_node_links:
                node_links_snap.append({"node_id": nl.node_id, "importance": float(nl.importance or 0.7)})
                if nl.node_id not in tgt_node_ids:
                    db.add(WisdomNodeSkill(node_id=nl.node_id, sub_skill_id=target.id, importance=nl.importance))
                    tgt_node_ids.add(nl.node_id)
                    added_target_node_ids.append(nl.node_id)
                db.delete(nl)

            added_target_q_ids: list[str] = []
            q_links_snap: list[dict[str, Any]] = []
            for ql in src_q_links:
                q_links_snap.append({
                    "question_id": ql.question_id,
                    "node_id": ql.node_id,
                    "attribution": ql.attribution,
                })
                if ql.question_id not in tgt_q_ids:
                    db.add(
                        WisdomQuestionSkill(
                            question_id=ql.question_id,
                            sub_skill_id=target.id,
                            node_id=ql.node_id,
                            attribution=ql.attribution,
                        )
                    )
                    tgt_q_ids.add(ql.question_id)
                    added_target_q_ids.append(ql.question_id)
                db.delete(ql)

            moved_memory_ids: list[str] = []
            for mem in src_memories:
                conflict = None
                if mem.wisdom_node_id is not None and mem.memory_kind in ("wisdom_chapter", "failure_mode"):
                    conflict = db.scalar(
                        select(LearnerMemory.id).where(
                            LearnerMemory.user_id == uid,
                            LearnerMemory.wisdom_node_id == mem.wisdom_node_id,
                            LearnerMemory.sub_skill_id == target.id,
                            LearnerMemory.memory_kind.in_(("wisdom_chapter", "failure_mode")),
                        )
                    )
                if conflict is None:
                    mem.sub_skill_id = target.id
                    mem.updated_at = stamp
                    moved_memory_ids.append(mem.id)

            snapshot = {
                "source_status": source.status,
                "source_version": int(source.version or 1),
                "source_aliases": list(source.aliases_json or []),
                "target_aliases_before": target_aliases_before,
                "node_links": node_links_snap,
                "added_target_node_ids": added_target_node_ids,
                "question_links": q_links_snap,
                "added_target_question_ids": added_target_q_ids,
                "moved_memory_ids": moved_memory_ids,
            }

            source.status = "archived"
            source.version = int(source.version or 1) + 1
            source.updated_at = stamp
            target.aliases_json = merged_aliases
            target.version = int(target.version or 1) + 1
            target.updated_at = stamp

            merge_row = WisdomSubskillMerge(
                user_id=uid,
                subject_id=subject_id,
                source_skill_id=source.id,
                target_skill_id=target.id,
                similarity=round(float(group.min_pairwise_similarity), 4),
                contract_fingerprint=group.contract_fingerprint[:160],
                method="auto_batch",
                snapshot_json=snapshot,
                status="applied",
                created_at=stamp,
            )
            db.add(merge_row)
            db.flush()
            merges_out.append(WisdomSubskillMergeOut.model_validate(merge_row))

    alias_candidates = [
        {
            "skill_id_a": sug.skill_id_a,
            "skill_id_b": sug.skill_id_b,
            "similarity": round(float(sug.similarity), 4),
            "reason_code": sug.reason_code,
        }
        for sug in proposal.alias_suggestions
    ]
    return WisdomClusterRunOut(
        subject_id=subject_id,
        scanned_skills=len(rows),
        auto_merged_count=len(merges_out),
        alias_candidate_count=len(alias_candidates),
        merges=merges_out,
        alias_candidates=alias_candidates,
    )


def revert_subskill_merge(
    db: Session,
    user_id: str | None,
    merge_id: str,
) -> WisdomSubskillMergeRevertOut:
    """依据 snapshot_json 完整撤销一次子技能聚类合并，恢复源技能状态、别名与全部节点/题目/记忆绑定。"""
    exam_guard.guard(db)
    uid = user_id or current_user_id()
    merge = _owned_merge(db, merge_id, uid)
    if merge.status != "applied":
        raise HTTPException(409, "该子技能合并记录已撤销，无法重复操作")

    source = db.get(WisdomSubskill, merge.source_skill_id)
    target = db.get(WisdomSubskill, merge.target_skill_id)
    if source is None or target is None or source.user_id != uid or target.user_id != uid:
        raise HTTPException(404, "合并关联的源或目标子技能已不存在")

    snap = merge.snapshot_json if isinstance(merge.snapshot_json, dict) else {}
    stamp = now()

    claim = db.execute(
        update(WisdomSubskillMerge)
        .where(
            WisdomSubskillMerge.id == merge.id,
            WisdomSubskillMerge.user_id == uid,
            WisdomSubskillMerge.status == "applied",
        )
        .values(status="reverted", reverted_at=stamp)
    )
    if claim.rowcount != 1:
        raise HTTPException(409, "该子技能合并记录已撤销，无法重复操作")

    source.status = str(snap.get("source_status") or "candidate")
    source.aliases_json = list(snap.get("source_aliases") or [])
    source.version = int(source.version or 1) + 1
    source.updated_at = stamp

    target.aliases_json = list(snap.get("target_aliases_before") or [])
    target.version = int(target.version or 1) + 1
    target.updated_at = stamp

    for nid in snap.get("added_target_node_ids") or []:
        link = db.get(WisdomNodeSkill, (nid, target.id))
        if link is not None:
            db.delete(link)

    restored_node_links = 0
    for item in snap.get("node_links") or []:
        if isinstance(item, dict) and item.get("node_id"):
            nid = str(item["node_id"])
            if db.get(WisdomNodeSkill, (nid, source.id)) is None:
                db.add(WisdomNodeSkill(node_id=nid, sub_skill_id=source.id, importance=float(item.get("importance", 0.7))))
                restored_node_links += 1

    for qid in snap.get("added_target_question_ids") or []:
        qlink = db.get(WisdomQuestionSkill, (qid, target.id))
        if qlink is not None:
            db.delete(qlink)

    restored_question_links = 0
    for item in snap.get("question_links") or []:
        if isinstance(item, dict) and item.get("question_id"):
            qid = str(item["question_id"])
            if db.get(WisdomQuestionSkill, (qid, source.id)) is None:
                db.add(
                    WisdomQuestionSkill(
                        question_id=qid,
                        sub_skill_id=source.id,
                        node_id=item.get("node_id"),
                        attribution=str(item.get("attribution") or "direct"),
                    )
                )
                restored_question_links += 1

    for mem_id in snap.get("moved_memory_ids") or []:
        mem = db.get(LearnerMemory, mem_id)
        if mem is not None and mem.user_id == uid and mem.sub_skill_id == target.id:
            conflict = None
            if mem.wisdom_node_id is not None and mem.memory_kind in ("wisdom_chapter", "failure_mode"):
                conflict = db.scalar(
                    select(LearnerMemory.id).where(
                        LearnerMemory.user_id == uid,
                        LearnerMemory.wisdom_node_id == mem.wisdom_node_id,
                        LearnerMemory.sub_skill_id == source.id,
                        LearnerMemory.memory_kind.in_(("wisdom_chapter", "failure_mode")),
                        LearnerMemory.id != mem.id,
                    )
                )
            if conflict is None:
                mem.sub_skill_id = source.id
                mem.updated_at = stamp

    db.expire(merge)
    db.flush()
    return WisdomSubskillMergeRevertOut(
        merge_id=merge.id,
        source_skill_id=source.id,
        target_skill_id=target.id,
        status="reverted",
        restored_node_links=restored_node_links,
        restored_question_links=restored_question_links,
        reverted_at=stamp,
    )
