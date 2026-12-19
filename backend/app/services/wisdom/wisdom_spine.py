"""知域：S1 学科一级线性主干（反向先修拓扑排序、成环告警回退、冷启动种子子技能与智慧库全景组装）。"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import re
import unicodedata
from ...models import QuestionVariant
from ...models.wisdom_models import WisdomPolicyLog as Log
import heapq
import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..platform.auth_context import current_user_id
from ...models.memory_models import LearnerMemory
from ...models import (
    Chapter, Chunk, Document, KnowledgeEvidence, KnowledgePoint,
    KnowledgePointDocument, KnowledgePointQuestion, KnowledgePrerequisite,
    Question, Subject, now,
)
from ...models.wisdom_models import (
    DocumentProfile, WisdomMicroCheck, WisdomNode, WisdomNodeChapter,
    WisdomNodePoint, WisdomNodeSkill, WisdomProfileAnchor,
    WisdomQuestionSkill, WisdomSubskill,
)
from ..materials.document_profiles import list_document_profiles
from ..knowledge.memory_lifecycle import active_urgent_filter, effective_urgency, is_urgent_active
from .wisdom_scoring import (
    SubskillEvidence, compute_beta_posterior, compute_effective_importance,
    compute_queue_scores, compute_urgency_weight, determine_subskill_status,
    has_unresolved_direct_error_30d,
)
from .wisdom_subskills_logic import normalize_skill_text

__all__ = [
    "rebuild_subject_spine", "get_wisdom_overview", "collect_subskill_evidences",
    "has_verifiable_contract", "delete_wisdom_node", "batch_delete_wisdom_nodes", "prune_empty_wisdom_nodes",
]


def _owned_subject(db: Session, subject_id: str, user_id: str) -> Subject:
    row = db.get(Subject, subject_id)
    if row is None or row.user_id != user_id:
        raise HTTPException(404, "未找到指定学科")
    return row


def has_verifiable_contract(contract: dict[str, Any] | None) -> bool:
    if not isinstance(contract, dict) or not contract.get("frozen"):
        return False
    kind = contract.get("kind") or contract.get("type")
    if kind == "expr_equiv":
        return bool(contract.get("expected_expr") or contract.get("target"))
    if kind == "numeric_unit":
        return contract.get("expected_value") is not None
    if kind == "mcq_frozen":
        opts = contract.get("options") or []
        return len(opts) >= 4 and bool(contract.get("correct_option"))
    if kind == "material_exact":
        return bool(contract.get("accepted_terms") or contract.get("accepted_answers"))
    return False


def _default_seed_contract(title: str, text_blob: str) -> tuple[str, str, str, list[dict[str, Any]], dict[str, Any]]:
    """仅对具备明确数学/规则特征的专题生成冻结契约；提示语仅用引导式描述，绝不包含答案表达式。"""
    blob = f"{title} {text_blob}".lower()
    if any(k in blob for k in ("1^∞", "1^\\infty", "幂指", "变指数", "对数恒等", "(1+2x)")):
        err_sigs = [
            {"code": "drop_outer_factor", "signature": "drop_outer_factor", "description": "取对数后丢失外层指数因子", "expr": "ln(1+2*x)", "detail_safe": "请检查对数变形后外层指数因子是否完整保留。"},
            {"code": "missing_coeff_2", "signature": "missing_coeff_2", "description": "变形时遗漏真数内层一次项系数", "expr": "ln(1+x)/x", "detail_safe": "请检查对数真数内部的一次项系数是否遗漏。"},
        ]
        return (
            "执行变换", "1^∞ 型变指数幂极限", "对数恒等变形指数部分等价式", err_sigs,
            {
                "kind": "expr_equiv", "type": "expr_equiv", "frozen": True,
                "template_key": "1_inf_exp_log", "domain": "positive", "variables": ["x"],
                "expected_expr": "ln(1+2*x)/x", "target": "ln(1+2*x)/x",
                "public_prompt": "对于极限 lim_{x->0} (1+2x)^(1/x)，请写出利用对数恒等变形改写后的【指数部分】表达式（无需写底数 e）：",
                "hint": "请先回顾幂指函数对数恒等变形中底数与外层指数的乘积位置关系，注意不要遗漏外层指数因子。",
                "error_signatures": err_sigs,
            },
        )
    if any(k in blob for k in ("洛必达", "0/0", "无穷小", "导数", "微分", "极限")):
        err_sigs = [
            {"code": "forgot_power_coeff", "signature": "forgot_power_coeff", "description": "幂函数求导漏掉前置指数系数", "expr": "x", "detail_safe": "请检查幂函数求导时原指数是否作为前置系数保留。"},
        ]
        return (
            "执行变换", "基本初等函数导数与未定式化简", "一阶导数单步化简式", err_sigs,
            {
                "kind": "expr_equiv", "type": "expr_equiv", "frozen": True,
                "template_key": "power_deriv_step", "domain": "real", "variables": ["x"],
                "expected_expr": "2*x", "target": "2*x",
                "public_prompt": "请直接写出函数 x^2 对自变量 x 的一阶导数表达式：",
                "hint": "请回顾基本幂函数求导法则中幂指数与前置系数的变化规律。",
                "error_signatures": err_sigs,
            },
        )
    return (
        "识别条件", f"{title} 核心成立前提", "关键判定依据",
        [{"code": "ignore_prerequisite_condition", "signature": "ignore_prerequisite_condition", "description": f"应用「{title}」前未核验前提条件"}],
        {},
    )


def diagnosis_seed_variants(contract: dict) -> list[dict]:
    """Predefined alternate expressions for the two built-in diagnosis contracts."""
    key = contract.get("template_key")
    target = contract.get("target") or contract.get("expected_expr")
    if (key, target) == ("1_inf_exp_log", "ln(1+2*x)/x"):
        signature = "drop_outer_factor"
        variants = [
            ("scaled_exponent", "(1+3x)^(2/x)", "2*ln(1+3*x)/x", "ln(1+3*x)"),
            ("quadratic_base", "(1+x^2)^(1/x^2)", "ln(1+x^2)/x^2", "ln(1+x^2)"),
            ("reciprocal_base", "(1/(1+x))^(1/x)", "ln(1/(1+x))/x", "ln(1/(1+x))"),
            ("ratio_base", "((1+x)/(1+2x))^(1/x)", "ln((1+x)/(1+2*x))/x", "ln((1+x)/(1+2*x))"),
        ]
        prompt = "对于极限 lim_{{x->0}} {}，写出对数恒等变形后的指数部分。"
    elif (key, target) == ("power_deriv_step", "2*x"):
        signature = "forgot_power_coeff"
        variants = [
            ("power_sum", "x^3 + x", "3*x^2+1", "x^2+1"),
            ("shifted_power", "(x+1)^4", "4*(x+1)^3", "(x+1)^3"),
            ("quadratic_composition", "(x^2+1)^3", "6*x*(x^2+1)^2", "2*x*(x^2+1)^2"),
            ("power_product", "x^2*(x+1)", "2*x*(x+1)+x^2", "x*(x+1)+x^2"),
        ]
        prompt = "写出函数 {} 对 x 的一阶导数。"
    else:
        return []
    return [{
        **contract, "template_key": f"{key}:{family}", "target": answer, "expected_expr": answer,
        "public_prompt": prompt.format(expression), "error_signatures": [{"code": signature, "expr": error}],
    } for family, expression, answer, error in variants]


def rebuild_subject_spine(db: Session, user_id: str | None, subject_id: str) -> dict[str, Any]:
    """构建或刷新学科一级线性主干（反向先修拓扑序 + 成环回退 + 冷启动种子子技能与资料锚点）。"""
    uid = user_id or current_user_id()
    subject = _owned_subject(db, subject_id, uid)
    chapters = list(db.scalars(select(Chapter).where(Chapter.user_id == uid, Chapter.subject_id == subject.id).order_by(Chapter.order_index.asc(), Chapter.id.asc())))
    points = list(db.scalars(select(KnowledgePoint).where(KnowledgePoint.user_id == uid, KnowledgePoint.subject_id == subject.id).order_by(KnowledgePoint.importance.desc(), KnowledgePoint.created_at.asc(), KnowledgePoint.id.asc())))
    docs = list(db.scalars(select(Document).where(Document.user_id == uid, Document.subject_id == subject.id, Document.superseded_by.is_(None)).order_by(Document.created_at.asc(), Document.id.asc())))

    point_to_chapter: dict[str, str] = {}
    if points:
        point_ids = [p.id for p in points]
        for kp_id, chap_id in db.execute(select(KnowledgePointDocument.knowledge_point_id, Document.chapter_id).join(Document, Document.id == KnowledgePointDocument.document_id).where(KnowledgePointDocument.knowledge_point_id.in_(point_ids), Document.user_id == uid, Document.chapter_id.is_not(None))):
            point_to_chapter.setdefault(kp_id, chap_id)
        for kp_id, chap_id in db.execute(select(KnowledgePointQuestion.knowledge_point_id, Question.chapter_id).join(Question, Question.id == KnowledgePointQuestion.question_id).where(KnowledgePointQuestion.knowledge_point_id.in_(point_ids), Question.user_id == uid, Question.chapter_id.is_not(None))):
            point_to_chapter.setdefault(kp_id, chap_id)

    specs: list[dict[str, Any]] = []
    chap_by_id = {c.id: c for c in chapters}
    if chapters:
        pts_by_chap: dict[str, list[KnowledgePoint]] = defaultdict(list)
        unassigned: list[KnowledgePoint] = []
        for pt in points:
            cid = point_to_chapter.get(pt.id)
            (pts_by_chap[cid] if (cid and cid in chap_by_id) else unassigned).append(pt)
        for idx, chap in enumerate(chapters):
            specs.append({"node_key": f"chapter:{chap.id}", "title": chap.name, "base_order": (chap.order_index if chap.order_index is not None else idx), "chapter_ids": [chap.id], "points": pts_by_chap.get(chap.id, [])})
        for offset, pt in enumerate(unassigned[: max(0, 25 - len(specs))]):
            specs.append({"node_key": f"point:{pt.id}", "title": pt.name, "base_order": 1000 + offset, "chapter_ids": [], "points": [pt]})
    elif points:
        for idx, pt in enumerate(points[:25]):
            specs.append({"node_key": f"point:{pt.id}", "title": pt.name, "base_order": idx, "chapter_ids": [], "points": [pt]})
    elif docs:
        for idx, doc in enumerate(docs[:3]):
            specs.append({"node_key": f"doc:{doc.id}", "title": doc.title or f"{subject.name}专题 {idx + 1}", "base_order": idx, "chapter_ids": [doc.chapter_id] if doc.chapter_id else [], "points": []})
    else:
        specs.append({"node_key": f"subject:{subject.id}:core", "title": f"{subject.name}核心脉络", "base_order": 0, "chapter_ids": [], "points": []})

    specs = specs[:25]
    key_to_spec = {s["node_key"]: s for s in specs}
    point_to_node_key = {pt.id: s["node_key"] for s in specs for pt in s["points"]}

    adj: dict[str, set[str]] = {s["node_key"]: set() for s in specs}
    indegree: dict[str, int] = {s["node_key"]: 0 for s in specs}
    if point_to_node_key:
        for edge in db.scalars(select(KnowledgePrerequisite).where(KnowledgePrerequisite.user_id == uid, KnowledgePrerequisite.point_id.in_(list(point_to_node_key.keys())), KnowledgePrerequisite.prerequisite_id.in_(list(point_to_node_key.keys())))):
            src_key, dst_key = point_to_node_key.get(edge.prerequisite_id), point_to_node_key.get(edge.point_id)
            if src_key and dst_key and src_key != dst_key and dst_key not in adj[src_key]:
                adj[src_key].add(dst_key)
                indegree[dst_key] += 1

    heap = [(key_to_spec[k]["base_order"], k) for k, deg in indegree.items() if deg == 0]
    heapq.heapify(heap)
    ordered_keys: list[str] = []
    while heap:
        _, curr = heapq.heappop(heap)
        ordered_keys.append(curr)
        for nxt in sorted(adj[curr]):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                heapq.heappush(heap, (key_to_spec[nxt]["base_order"], nxt))

    cycle_warnings: list[str] = []
    if len(ordered_keys) < len(specs):
        remaining = [s["node_key"] for s in sorted(specs, key=lambda x: (x["base_order"], x["node_key"])) if s["node_key"] not in set(ordered_keys)]
        cycle_warnings.append(f"检测到先修依赖成环（{' -> '.join(key_to_spec[k]['title'] for k in remaining)}），已按章节序号安全回退线性排序。")
        ordered_keys.extend(remaining)

    existing_nodes = {n.node_key: n for n in db.scalars(select(WisdomNode).where(WisdomNode.user_id == uid, WisdomNode.subject_id == subject.id))}
    doc_text_sample = " ".join((d.title or "") + " " + (d.summary or "") for d in docs[:5])
    active_nodes: list[WisdomNode] = []

    for order_idx, nkey in enumerate(ordered_keys, start=1):
        spec = key_to_spec[nkey]
        pt_names = [p.name for p in spec["points"]]
        summary = "涵盖知识点：" + "、".join(pt_names[:6]) if pt_names else f"{spec['title']} 核心考点与典型题解脉络"
        node = existing_nodes.get(nkey)
        if node is None:
            node = WisdomNode(user_id=uid, subject_id=subject.id, node_key=nkey, title=spec["title"][:200], spine_order=order_idx, status="active", outline_json={"summary": summary, "point_names": pt_names[:10]})
            db.add(node)
        else:
            node.title, node.spine_order, node.status = spec["title"][:200], order_idx, "active"
            node.outline_json = {**(node.outline_json or {}), "summary": summary, "point_names": pt_names[:10]}
            node.updated_at = now()
        db.flush()
        active_nodes.append(node)

        db.query(WisdomNodeChapter).filter(WisdomNodeChapter.node_id == node.id).delete()
        for c_idx, cid in enumerate(spec["chapter_ids"]):
            db.add(WisdomNodeChapter(node_id=node.id, chapter_id=cid, is_primary=(c_idx == 0), order_index=c_idx))
        db.query(WisdomNodePoint).filter(WisdomNodePoint.node_id == node.id).delete()
        for p_idx, pt in enumerate(spec["points"]):
            db.add(WisdomNodePoint(node_id=node.id, point_id=pt.id, order_index=p_idx))

        op, cond, out_desc, err_sigs, contract = _default_seed_contract(node.title, " ".join(pt_names) + " " + doc_text_sample)
        canon_key = normalize_skill_text(f"{op}:{node.node_key}:{cond}")[:190] or f"seed:{node.id}"
        skill = db.scalar(select(WisdomSubskill).where(WisdomSubskill.user_id == uid, WisdomSubskill.subject_id == subject.id, WisdomSubskill.canonical_key == canon_key))
        if skill is None:
            skill = WisdomSubskill(user_id=uid, subject_id=subject.id, operation=op, canonical_key=canon_key, title=f"{node.title}·{out_desc[:40]}", object_desc=node.title, condition_desc=cond, observable_output=out_desc, error_signatures_json=err_sigs, aliases_json=pt_names[:4], grading_contract_json=contract, status="seeded", version=1)
            db.add(skill)
            db.flush()
        else:
            skill.grading_contract_json = contract
            skill.error_signatures_json = err_sigs
            db.flush()
        if db.scalar(select(WisdomNodeSkill).where(WisdomNodeSkill.node_id == node.id, WisdomNodeSkill.sub_skill_id == skill.id)) is None:
            db.add(WisdomNodeSkill(node_id=node.id, sub_skill_id=skill.id, importance=1.0))

    if active_nodes and docs:
        primary_node = active_nodes[0]
        for doc in docs:
            rev = int(doc.wisdom_source_revision or 0)
            chunk = db.scalar(select(Chunk).where(Chunk.document_id == doc.id, Chunk.user_id == uid).order_by(Chunk.ordinal.asc(), Chunk.id.asc()).limit(1))
            if chunk is None:
                continue
            target_node = next((n for n in active_nodes if any(c.chapter_id == doc.chapter_id for c in db.scalars(select(WisdomNodeChapter).where(WisdomNodeChapter.node_id == n.id)))), primary_node)
            locator = (chunk.locator or f"片段 {chunk.ordinal + 1}")[:200]
            if not db.scalar(select(WisdomProfileAnchor.id).where(WisdomProfileAnchor.document_id == doc.id, WisdomProfileAnchor.source_revision == rev, WisdomProfileAnchor.node_id == target_node.id, WisdomProfileAnchor.chunk_id == chunk.id, WisdomProfileAnchor.locator == locator, WisdomProfileAnchor.kind == "question")):
                db.add(WisdomProfileAnchor(document_id=doc.id, source_revision=rev, node_id=target_node.id, chunk_id=chunk.id, locator=locator, kind="question", question_key="Q1", text_hash=hashlib.sha256((chunk.text or "").encode("utf-8")).hexdigest()[:32]))

    db.flush()
    return {"subject_id": subject.id, "node_count": len(active_nodes), "cycle_warnings": cycle_warnings}


def _parse_check_meta(answer_payload: str | None) -> tuple[bool, bool]:
    if not answer_payload or not answer_payload.startswith("{"):
        return False, False
    try:
        parsed = json.loads(answer_payload)
        if isinstance(parsed, dict):
            return bool(parsed.get("used_hint")), bool(parsed.get("self_reported_guess"))
    except ValueError:
        pass
    return False, False


def collect_subskill_evidences(db: Session, user_id: str, sub_skill_id: str) -> list[SubskillEvidence]:
    """汇总单个子技能的微检验与正式题目独立 direct 证据列表（严格读取真实 is_guess/assisted 并按 dedupe_key 去重）。"""
    stamp = now()
    items: list[SubskillEvidence] = []
    checks = list(db.scalars(select(WisdomMicroCheck).where(WisdomMicroCheck.user_id == user_id, WisdomMicroCheck.direct_subskill_id == sub_skill_id, WisdomMicroCheck.status.in_(("submitted", "assisted"))).order_by(WisdomMicroCheck.created_at.asc())))
    for chk in checks:
        if chk.outcome in (None, "abstain"):
            continue
        contract = chk.private_grading_contract_json or {}
        ckind = contract.get("kind") or contract.get("type") or "expr_equiv"
        used_hint_meta, is_guess_meta = _parse_check_meta(chk.answer_payload)
        assisted = (chk.status == "assisted") or used_hint_meta
        obs_time = chk.submitted_at or chk.created_at or stamp
        items.append(SubskillEvidence(
            is_correct=(chk.outcome == "pass"),
            weight_q=0.0 if (assisted or is_guess_meta) else (0.25 if ckind == "mcq_frozen" else 0.50),
            age_days=max(0.0, (stamp - obs_time).total_seconds() / 86400.0),
            is_micro=True, is_direct=True, is_assisted=assisted, is_guess=is_guess_meta,
            family_id=chk.family_id or f"chk:{chk.check_id}",
            error_signature=chk.matched_signature if chk.outcome == "signature_error" else None,
            observed_at=obs_time, event_id=chk.check_id,
        ))

    direct_qids = list(db.scalars(select(WisdomQuestionSkill.question_id).where(WisdomQuestionSkill.sub_skill_id == sub_skill_id, WisdomQuestionSkill.attribution == "direct")))
    if direct_qids:
        seen_dedupe: set[str] = set()
        for ev in db.scalars(select(KnowledgeEvidence).where(
            KnowledgeEvidence.user_id == user_id, KnowledgeEvidence.question_id.in_(direct_qids),
            KnowledgeEvidence.source.in_(("quiz", "photo", "review")), KnowledgeEvidence.correct.is_not(None),
            KnowledgeEvidence.independent.is_(True),
        ).order_by(KnowledgeEvidence.created_at.asc())):
            if ev.source == "review" and not (ev.detail or {}).get("promotion_eligible"):
                continue
            dkey = ev.dedupe_key or ev.id
            if dkey in seen_dedupe:
                continue
            seen_dedupe.add(dkey)
            assisted = bool(ev.used_hint or ev.used_answer)
            is_guess = (ev.detail or {}).get("confidence_level") in ("guessed", "eliminated")
            items.append(SubskillEvidence(
                is_correct=bool(ev.correct), weight_q=0.0 if (assisted or is_guess) else 1.0,
                age_days=max(0.0, (stamp - (ev.created_at or stamp)).total_seconds() / 86400.0),
                is_micro=False, is_direct=True, is_assisted=assisted, is_guess=is_guess,
                family_id=(ev.detail or {}).get("family_id") or f"q:{ev.question_id}", error_signature=(ev.detail or {}).get("matched_signature"),
                observed_at=ev.created_at or stamp, event_id=dkey,
            ))
    return items


def get_wisdom_overview(db: Session, user_id: str | None = None, *, subject_id: str | None = None) -> dict[str, Any]:
    """返回智慧库全景：学科列表、一级线性主干节点、资料画像与急诊数。"""
    uid = user_id or current_user_id()
    all_subjects = list(db.scalars(select(Subject).where(Subject.user_id == uid).order_by(Subject.created_at.asc(), Subject.id.asc())))
    node_counts = dict(db.execute(select(WisdomNode.subject_id, func.count(WisdomNode.id)).where(WisdomNode.user_id == uid, WisdomNode.status == "active").group_by(WisdomNode.subject_id)).all())

    resolved_subject_id = subject_id
    if resolved_subject_id is not None:
        _owned_subject(db, resolved_subject_id, uid)
    elif all_subjects:
        resolved_subject_id = next((s.id for s in all_subjects if node_counts.get(s.id, 0) > 0), all_subjects[0].id)

    if resolved_subject_id and node_counts.get(resolved_subject_id, 0) == 0:
        rebuild_subject_spine(db, uid, resolved_subject_id)
        node_counts[resolved_subject_id] = int(db.scalar(select(func.count(WisdomNode.id)).where(WisdomNode.user_id == uid, WisdomNode.subject_id == resolved_subject_id, WisdomNode.status == "active")) or 0)

    subjects_out = [{"id": s.id, "name": s.name, "node_count": int(node_counts.get(s.id, 0))} for s in all_subjects]
    nodes_out: list[dict[str, Any]] = []
    stamp = now()
    if resolved_subject_id:
        nodes = list(db.scalars(select(WisdomNode).where(WisdomNode.user_id == uid, WisdomNode.subject_id == resolved_subject_id, WisdomNode.status == "active").order_by(WisdomNode.spine_order.asc(), WisdomNode.id.asc())))
        subj_memories = list(db.scalars(select(LearnerMemory).where(LearnerMemory.user_id == uid, LearnerMemory.subject_id == resolved_subject_id, LearnerMemory.status == "active").order_by(LearnerMemory.updated_at.desc())))
        for node in nodes:
            node_point_ids = set(db.scalars(select(WisdomNodePoint.point_id).where(WisdomNodePoint.node_id == node.id)))
            skill_links = list(db.execute(select(WisdomSubskill, WisdomNodeSkill.importance).join(WisdomNodeSkill, WisdomNodeSkill.sub_skill_id == WisdomSubskill.id).where(WisdomNodeSkill.node_id == node.id)).all())
            skill_ids = {sk.id for sk, _ in skill_links}
            node_mems = [m for m in subj_memories if m.wisdom_node_id == node.id or (m.sub_skill_id and m.sub_skill_id in skill_ids) or (m.knowledge_point_id and m.knowledge_point_id in node_point_ids)]

            subskills_out: list[dict[str, Any]] = []
            for sk, imp in skill_links:
                evs = collect_subskill_evidences(db, uid, sk.id)
                post, st, has_err = compute_beta_posterior(evs), determine_subskill_status(evs), has_unresolved_direct_error_30d(evs)
                sk_mems = [m for m in node_mems if m.sub_skill_id == sk.id or m.wisdom_node_id == node.id]
                urgent_mems = [m for m in sk_mems if is_urgent_active(m, stamp)]
                u_weight = compute_urgency_weight(max(0.0, (stamp - (urgent_mems[0].updated_at or stamp)).total_seconds() / 86400.0), is_expired=False) if urgent_mems else 0.0
                i_eff = compute_effective_importance(float(imp or 0.7), self_report_m=(1.0 if sk_mems else 0.0), urgency_u=u_weight)
                q_scores = compute_queue_scores(post, i_eff, has_unresolved_direct_error_30d=has_err)
                subskills_out.append({
                    "id": sk.id, "title": sk.title, "operation": sk.operation, "condition_desc": sk.condition_desc,
                    "status": st, "lifecycle_status": sk.status,
                    "repair_score": round(q_scores.repair_score, 4), "explore_score": round(q_scores.exploration_score, 4),
                    "error_signatures": [str(s.get("description") or s.get("code") or s.get("signature") or "") for s in (sk.error_signatures_json or []) if isinstance(s, dict)],
                })

            anchor_rows = list(db.execute(select(WisdomProfileAnchor, Document.title, DocumentProfile.stage).join(Document, Document.id == WisdomProfileAnchor.document_id).outerjoin(DocumentProfile, DocumentProfile.document_id == Document.id).where(WisdomProfileAnchor.node_id == node.id, WisdomProfileAnchor.source_revision == Document.wisdom_source_revision, Document.user_id == uid, Document.superseded_by.is_(None))).all())
            anchors_out = [{"id": anc.id, "document_id": anc.document_id, "document_title": d_title, "locator": anc.locator, "kind": anc.kind, "stage": d_stage or "unknown"} for anc, d_title, d_stage in anchor_rows]

            nodes_out.append({
                "id": node.id, "subject_id": node.subject_id, "node_key": node.node_key, "title": node.title,
                "spine_order": node.spine_order, "status": node.status,
                "summary": (node.outline_json or {}).get("summary") or node.title,
                "exam_anchor_count": len(anchors_out), "subskills": subskills_out,
                "memories": [{
                    "id": m.id, "title": m.title, "summary": m.summary, "tier": m.tier,
                    "memory_kind": m.memory_kind, "urgency": effective_urgency(m, stamp),
                    "urgent_until": m.urgent_until.isoformat() if m.urgent_until else None,
                    "status": m.status, "occurrence_count": int(m.occurrence_count or 1),
                } for m in node_mems],
                "anchors": anchors_out,
            })

    doc_profiles = list_document_profiles(db, uid, subject_id=resolved_subject_id)
    urgent_count = int(db.scalar(select(func.count(LearnerMemory.id)).where(
        LearnerMemory.user_id == uid, active_urgent_filter(stamp),
    )) or 0)
    links_out: list[dict[str, Any]] = []
    if resolved_subject_id:
        from ...models.wisdom_models import WisdomLink
        from ...schemas.wisdom_schemas import WisdomLinkOut

        link_rows = list(
            db.scalars(
                select(WisdomLink)
                .where(WisdomLink.user_id == uid, WisdomLink.subject_id == resolved_subject_id)
                .order_by(WisdomLink.confidence.desc(), WisdomLink.updated_at.desc())
            )
        )
        link_rows.sort(key=lambda r: (0 if r.status == "active" else (1 if r.status == "candidate" else 2), -float(r.confidence), r.id))
        links_out = [WisdomLinkOut.model_validate(r).model_dump(mode="json") for r in link_rows]
    return {
        "subject_id": resolved_subject_id, "subjects": subjects_out, "nodes": nodes_out,
        "document_profiles": doc_profiles, "urgent_count": urgent_count, "links": links_out,
    }


def _delete_node_rows(db: Session, user_id: str, node_ids: list[str]) -> int:
    if not node_ids:
        return 0
    from sqlalchemy import delete, update
    from ...models.wisdom_models import WisdomLink

    db.execute(update(LearnerMemory).where(LearnerMemory.user_id == user_id, LearnerMemory.wisdom_node_id.in_(node_ids)).values(wisdom_node_id=None))
    db.execute(delete(WisdomLink).where(WisdomLink.user_id == user_id, (WisdomLink.from_node_id.in_(node_ids)) | (WisdomLink.to_node_id.in_(node_ids))))
    db.execute(delete(WisdomNodeChapter).where(WisdomNodeChapter.node_id.in_(node_ids)))
    db.execute(delete(WisdomNodePoint).where(WisdomNodePoint.node_id.in_(node_ids)))
    db.execute(delete(WisdomNodeSkill).where(WisdomNodeSkill.node_id.in_(node_ids)))
    res = db.execute(delete(WisdomNode).where(WisdomNode.user_id == user_id, WisdomNode.id.in_(node_ids)))
    return int(res.rowcount or 0)


def delete_wisdom_node(db: Session, user_id: str, node_id: str) -> dict[str, Any]:
    node = db.get(WisdomNode, node_id)
    if node is None or node.user_id != user_id:
        raise HTTPException(404, "未找到指定脉络节点")
    deleted = _delete_node_rows(db, user_id, [node_id])
    return {"deleted": deleted > 0, "node_id": node_id}


def batch_delete_wisdom_nodes(db: Session, user_id: str, node_ids: list[str]) -> dict[str, Any]:
    unique_ids = list(dict.fromkeys(nid for nid in node_ids if nid))
    if not unique_ids:
        return {"deleted_count": 0}
    owned_ids = list(db.scalars(select(WisdomNode.id).where(WisdomNode.user_id == user_id, WisdomNode.id.in_(unique_ids))))
    deleted_count = _delete_node_rows(db, user_id, owned_ids)
    return {"deleted_count": deleted_count}


def prune_empty_wisdom_nodes(db: Session, user_id: str, subject_id: str) -> dict[str, Any]:
    _owned_subject(db, subject_id, user_id)
    overview = get_wisdom_overview(db, user_id, subject_id=subject_id)
    empty_ids = [
        item["id"] for item in overview["nodes"]
        if not item["memories"]
        and not item["anchors"]
        and all(sk.get("status", "unobserved") == "unobserved" for sk in item["subskills"])
    ]
    deleted_count = _delete_node_rows(db, user_id, empty_ids)
    remaining_count = max(0, len(overview["nodes"]) - deleted_count)
    return {"deleted_count": deleted_count, "remaining_count": remaining_count}


def bind(db, p, q):
    if not p.subject_id:
        return None
    match = select(WisdomSubskill).where(
        WisdomSubskill.user_id == p.user_id,
        WisdomSubskill.subject_id == p.subject_id,
        WisdomSubskill.status != "archived",
    )
    skill = db.scalar(
        match.join(WisdomQuestionSkill)
        .where(WisdomQuestionSkill.question_id == q.id, WisdomQuestionSkill.attribution == "direct")
        .order_by(WisdomSubskill.id)
    )
    if skill:
        return skill.id
    choices = list(
        db.scalars(
            match.join(WisdomNodeSkill)
            .join(WisdomNodePoint, WisdomNodePoint.node_id == WisdomNodeSkill.node_id)
            .where(WisdomNodePoint.point_id == p.id)
        ).unique()
    )
    key = "point:" + p.id
    skill = (
        choices[0]
        if len(choices) == 1
        else db.scalar(match.where(WisdomSubskill.canonical_key == key))
    )
    if not skill:
        if db.scalar(
            select(WisdomSubskill.id).where(
                WisdomSubskill.user_id == p.user_id,
                WisdomSubskill.subject_id == p.subject_id,
                WisdomSubskill.canonical_key == key,
            )
        ):
            return None
        skill = WisdomSubskill(
            user_id=p.user_id,
            subject_id=p.subject_id,
            canonical_key=key,
            operation="apply",
            title=p.name,
            status="candidate",
        )
        db.add(skill)
        db.flush()
    if not db.get(WisdomQuestionSkill, (q.id, skill.id)):
        db.add(WisdomQuestionSkill(question_id=q.id, sub_skill_id=skill.id, attribution="direct"))
        db.flush()
        return skill.id


def family(db, q):
    original = db.scalar(
        select(Question)
        .join(QuestionVariant, QuestionVariant.original_question_id == Question.id)
        .where(
            QuestionVariant.quiz_id == q.quiz_id,
            QuestionVariant.user_id == q.user_id,
            Question.user_id == q.user_id,
        )
    )
    stem = unicodedata.normalize("NFKC", (original or q).stem).casefold()
    template = re.sub(r"\d+(?:\.\d+)?", "@", re.sub(r"\s+", "", stem))
    return "stem:" + hashlib.sha256(template.encode()).hexdigest()[:32]


def enrich(db, p, q, source, independent, detail):
    skill = bind(db, p, q)
    fid = family(db, q)
    eligible = (
        independent is True
        and detail.get("confidence_level") not in ("guessed", "eliminated")
        and detail.get("self_reported_guess") not in (True, "guess")
    )
    if source == "review":
        prior = db.scalars(
            select(KnowledgeEvidence).where(
                KnowledgeEvidence.user_id == p.user_id,
                KnowledgeEvidence.knowledge_point_id == p.id,
                KnowledgeEvidence.question_id.is_not(None),
            )
        )
        from ..automation import active_retest
        eligible = eligible and (active_retest(db, p, q) is not None or not any(
            e.question_id == q.id or (e.detail or {}).get("family_id") == fid
            for e in prior
        ))
    return dict(
        detail, direct_subskill_id=skill, family_id=fid, promotion_eligible=eligible
    )


def log_action(db, session, route):
    if (
        route.wisdom_active
        and route.target_subskill_id
        and route.decision.action
        in ("SCAFFOLD_HINT", "DIRECT_EXPLAIN", "CONTRAST_DRILL")
    ):
        last = db.scalar(
            select(KnowledgeEvidence)
            .where(
                KnowledgeEvidence.user_id == session.user_id,
                KnowledgeEvidence.detail["direct_subskill_id"].as_string()
                == route.target_subskill_id,
            )
            .order_by(KnowledgeEvidence.created_at.desc())
        )
        db.add(
            Log(
                user_id=session.user_id,
                session_id=session.id,
                sub_skill_id=route.target_subskill_id,
                action=route.decision.action,
                family_id=(last.detail.get("family_id") if last else "") or "",
            )
        )


def followup(db, row):
    d = row.detail
    if (
        not d.get("direct_subskill_id")
        or not d.get("promotion_eligible")
        or row.correct is None
    ):
        return
    log = db.scalar(
        select(Log)
        .where(
            Log.user_id == row.user_id,
            Log.sub_skill_id == d["direct_subskill_id"],
            Log.family_id != d["family_id"],
            Log.created_at < row.created_at,
            Log.followup_outcome.is_(None),
            Log.action != "MICRO_VERIFY",
        )
        .order_by(Log.created_at.desc())
    )
    if log:
        log.followup_outcome = "pass" if row.correct else "fail"
        log.next_unprompted_new_family_pass = row.correct
