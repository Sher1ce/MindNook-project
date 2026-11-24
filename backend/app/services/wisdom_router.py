"""shared：S1-A/B WisdomRouter 四步 0-LLM 确定性路由、1-hop 图传播、5 态诊断摘要、教法排序与 8 KiB 简报装配。"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field, replace
import math
import re
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..memory_models import LearnerMemory
from ..models import ChatMessage, Course, CourseLesson, Document, KnowledgePoint, Question, Subject
from ..wisdom_models import (
    DocumentProfile, WisdomMicroCheck, WisdomNode, WisdomNodePoint,
    WisdomNodeSkill, WisdomPolicyLog, WisdomProfileAnchor, WisdomSubskill,
)
from . import exam_mode
from .retrieval import Hit, retrieve
from .wisdom_diagnosis import get_active_diagnosis, to_diagnosis_summary
from .wisdom_graph_algo import PolicyOutcomeRecord, propagate_one_hop, rank_pedagogical_actions
from .wisdom_links import get_active_graph_edges
from .wisdom_policy import (
    ACTION_SPECS, PolicyDecision, SerializedBrief, StudentIntent,
    render_degraded_reply, select_pedagogical_action, serialize_tutor_brief,
)
from .wisdom_scoring import (
    DiagnosticTriggerResult, compute_beta_posterior, compute_effective_importance,
    compute_queue_scores, determine_subskill_status, has_unresolved_direct_error_30d,
    score_diagnostic_trigger,
)
from .wisdom_spine import (
    collect_subskill_evidences, has_verifiable_contract, rebuild_subject_spine,
)

__all__ = ["ScopeKind", "WisdomRouteResult", "detect_requested_stage", "detect_student_intent", "route_wisdom"]

ScopeKind = Literal["unrestricted", "restricted", "empty"]

_MIDTERM_QUERY_RE = re.compile(r"(半期|期中|中段考试|中段|midterm)", re.IGNORECASE)
_FINAL_QUERY_RE = re.compile(r"(期末|终考|总复习|final)", re.IGNORECASE)
_HINT_INTENT_RE = re.compile(r"(给个提示|给我个提示|给我提示|求提示|提示一下|给点提示|给个线索|给点线索)")
_SKIP_INTENT_RE = re.compile(
    r"(跳过诊断|跳过微检验|不用测|别测我|(?<![别不莫勿])(?<!不要)(?<!先别)(?<!不用)(?:直接讲|直接给我讲|直接解释))"
)
_PLAN_INTENT_RE = re.compile(r"(备考规划|复习计划|冲刺计划|备考清单|怎么规划复习|复习安排)")


@dataclass
class WisdomRouteResult:
    wisdom_active: bool
    scope_kind: ScopeKind
    stage: str
    subject_id: str | None
    matched_document_ids: list[str]
    selected_node_ids: list[str]
    target_node_id: str | None
    target_subskill_id: str | None
    target_point_id: str | None
    target_topic: str
    hits: list[Hit]
    trigger: DiagnosticTriggerResult
    decision: PolicyDecision
    brief: SerializedBrief
    degraded: bool = False
    degraded_reason: str | None = None
    degraded_reply: str = ""
    node_scores: list[dict[str, Any]] = field(default_factory=list)
    doc_scores: list[dict[str, Any]] = field(default_factory=list)
    diagnosis: dict[str, Any] | None = None
    propagated_node_ids: list[str] = field(default_factory=list)
    propagation_boosts: dict[str, float] = field(default_factory=dict)


def detect_requested_stage(question: str) -> str | None:
    cleaned = (question or "").strip()
    if _MIDTERM_QUERY_RE.search(cleaned):
        return "midterm"
    if _FINAL_QUERY_RE.search(cleaned):
        return "final"
    return None


def detect_student_intent(question: str) -> StudentIntent:
    cleaned = (question or "").strip()
    if _HINT_INTENT_RE.search(cleaned):
        return "ask_hint"
    if _SKIP_INTENT_RE.search(cleaned):
        return "direct_explain"
    if _PLAN_INTENT_RE.search(cleaned):
        return "exam_plan"
    return "auto"


def _topic_similarity(query: str, title: str, aliases: list[str] | tuple[str, ...] = ()) -> float:
    q = (query or "").strip().lower()
    if not q:
        return 0.5
    candidates = [title.lower()] + [str(a).lower() for a in aliases if a]
    for cand in candidates:
        if cand and (cand in q or any(tok in q for tok in re.findall(r"[\u4e00-\u9fff]{2,}|[a-z0-9^_]+", cand))):
            return 1.0
    q_tokens = set(re.findall(r"[\u4e00-\u9fff]{2}|[a-z0-9]+", q))
    c_tokens = set(re.findall(r"[\u4e00-\u9fff]{2}|[a-z0-9]+", " ".join(candidates)))
    if not q_tokens or not c_tokens:
        return 0.5
    overlap = len(q_tokens & c_tokens) / max(1, min(len(q_tokens), len(c_tokens)))
    return max(0.3, min(1.0, overlap)) if overlap > 0 else 0.5


def _resolve_subject_id(
    db: Session, uid: str, question: str, subject_id: str | None,
    pinned_doc_ids: list[str], requested_stage: str | None,
) -> tuple[str | None, bool]:
    if subject_id:
        return subject_id, True
    if pinned_doc_ids:
        doc_subj = db.scalar(
            select(Document.subject_id).where(
                Document.user_id == uid, Document.id.in_(pinned_doc_ids), Document.subject_id.is_not(None),
            ).limit(1)
        )
        if doc_subj:
            return doc_subj, False
    subjects = list(db.scalars(select(Subject).where(Subject.user_id == uid)))
    q_low = (question or "").lower()
    for s in subjects:
        s_name = (s.name or "").lower()
        if s_name and (s_name in q_low or ("高数" in q_low and "数学" in s_name) or ("线代" in q_low and "代数" in s_name)):
            return s.id, True
    if requested_stage is not None:
        stage_subj = db.scalar(
            select(Document.subject_id)
            .join(DocumentProfile, DocumentProfile.document_id == Document.id)
            .where(
                DocumentProfile.user_id == uid, DocumentProfile.stage == requested_stage,
                DocumentProfile.profile_status == "ready", Document.subject_id.is_not(None),
            )
            .order_by(DocumentProfile.updated_at.desc()).limit(1)
        )
        if stage_subj:
            return stage_subj, False
    prof_subj = db.scalar(
        select(Document.subject_id).join(DocumentProfile, DocumentProfile.document_id == Document.id)
        .where(DocumentProfile.user_id == uid, Document.subject_id.is_not(None))
        .order_by(DocumentProfile.updated_at.desc()).limit(1)
    )
    if prof_subj:
        return prof_subj, False
    node_subj = db.scalar(
        select(WisdomNode.subject_id).where(WisdomNode.user_id == uid, WisdomNode.status == "active")
        .order_by(WisdomNode.updated_at.desc()).limit(1)
    )
    return node_subj, False


def _apply_policy_tiebreak(
    db: Session, uid: str, skill_id: str | None, decision: PolicyDecision,
) -> PolicyDecision:
    """在相近适用教法间使用后测收缩通过率打破平局（仅当可比样本 >= 5 且不越过硬锁/诊断动作）。"""
    if not skill_id or decision.action not in ("DIRECT_EXPLAIN", "SCAFFOLD_HINT", "CONTRAST_DRILL"):
        return decision
    logs = list(
        db.scalars(
            select(WisdomPolicyLog).where(
                WisdomPolicyLog.user_id == uid,
                WisdomPolicyLog.sub_skill_id == skill_id,
                WisdomPolicyLog.followup_outcome.is_not(None),
            )
        )
    )
    if len(logs) < 10:
        return decision
    records = [
        PolicyOutcomeRecord(
            action=r.action,
            followup_outcome=r.followup_outcome,  # type: ignore[arg-type]
            passed=r.next_unprompted_new_family_pass,
            assisted=bool(r.assisted),
        )
        for r in logs
    ]
    cands = [decision.action, *(a for a in ("SCAFFOLD_HINT", "DIRECT_EXPLAIN", "CONTRAST_DRILL") if a != decision.action)]
    ranked = rank_pedagogical_actions(cands, records, min_comparable_samples=5)
    top = ranked[0]
    if top.eligible_for_tiebreak and top.action != decision.action and top.action in ACTION_SPECS:
        slots, max_chars = ACTION_SPECS[top.action]  # type: ignore[index]
        return replace(
            decision,
            action=top.action,  # type: ignore[arg-type]
            allowed_slots=slots,
            max_chars=max_chars,
            reason_code=f"{decision.reason_code}:policy_tiebreak",
            mark_assisted=(decision.mark_assisted or top.action == "SCAFFOLD_HINT"),
        )
    return decision


def _related_workspace_links(db: Session, uid: str, subject_id: str | None, topic: str) -> str:
    """为智慧库简报装配站内关联课时与自测线索，供模型主动推荐联动入口。"""
    parts: list[str] = []
    lesson_stmt = (
        select(CourseLesson.id, CourseLesson.title, Course.title)
        .join(Course, Course.id == CourseLesson.course_id)
        .where(Course.user_id == uid, CourseLesson.user_id == uid)
    )
    if subject_id:
        lesson_stmt = lesson_stmt.where(Course.subject_id == subject_id)
    lessons = db.execute(lesson_stmt.order_by(CourseLesson.order_index.asc()).limit(12)).all()
    if lessons:
        tokens = [t for t in re.split(r"[\s,，。、：:]+", topic or "") if len(t) >= 2]
        matched = [row for row in lessons if any(t in (row[1] or "") for t in tokens)] or lessons[:2]
        parts.append("关联课时: " + "; ".join(f"《{row[1]}》(lesson_id={row[0]})" for row in matched[:2]))
    q_count = int(db.scalar(select(func.count()).select_from(Question).where(Question.user_id == uid)) or 0)
    if q_count > 0:
        parts.append(f"站内巩固自测题库共{q_count}题(kind=practice, tab=quiz/review)")
    return " | ".join(parts)


def route_wisdom(
    db: Session,
    user_id: str | None,
    question: str,
    *,
    session_id: str | None = None,
    explicit_doc_ids: list[str] | None = None,
    session_doc_ids: list[str] | None = None,
    subject_id: str | None = None,
    page_context: str = "",
    explicit_stuck: bool = False,
    has_active_check: bool = False,
    is_assessment_locked: bool = False,
    allow_answer_reveal: bool = False,
) -> WisdomRouteResult:
    """执行 WisdomRouter 四步确定性路由、1-hop 有界传播与 8 KiB 简报序列化（0 次 LLM）。"""
    uid = user_id or get_settings().default_user_id
    is_assessment_locked = is_assessment_locked or exam_mode.active_for(db) is not None
    requested_stage = detect_requested_stage(question)
    student_intent = detect_student_intent(question)

    profile_count = int(db.scalar(select(func.count(DocumentProfile.document_id)).where(DocumentProfile.user_id == uid)) or 0)
    node_count = int(db.scalar(select(func.count(WisdomNode.id)).where(WisdomNode.user_id == uid, WisdomNode.status == "active")) or 0)
    active_memories = select(LearnerMemory).where(LearnerMemory.user_id == uid, LearnerMemory.status == "active")
    memory_count = db.scalar(select(func.count()).select_from(active_memories.subquery())) or 0
    active_check = (
        db.scalar(
            select(WisdomMicroCheck)
            .where(WisdomMicroCheck.user_id == uid, WisdomMicroCheck.session_id == session_id, WisdomMicroCheck.status.in_(("issued", "assisted")))
            .order_by(WisdomMicroCheck.created_at.desc()).limit(1)
        )
        if session_id else None
    )
    active_diag = get_active_diagnosis(db, uid, session_id) if session_id else None
    diagnosis_round = (
        int(db.scalar(select(func.count(WisdomMicroCheck.check_id)).where(WisdomMicroCheck.user_id == uid, WisdomMicroCheck.session_id == session_id)) or 0)
        if session_id else 0
    )
    if active_diag is not None:
        diagnosis_round = max(diagnosis_round, int(active_diag.probe_count))

    has_check = has_active_check or (active_check is not None)
    trigger = score_diagnostic_trigger(question, explicit_stuck=explicit_stuck, has_recent_miss=False, has_explicit_scope=bool(requested_stage or subject_id))
    wisdom_active = bool(
        requested_stage is not None or subject_id is not None or profile_count > 0 or node_count > 0
        or memory_count or explicit_stuck or has_check or active_diag is not None or trigger.decision == "enter"
        or is_assessment_locked or student_intent == "ask_hint"
    )

    # 1. 许可范围解析与三态交集裁剪 (unrestricted | restricted | empty)
    explicit_non_empty = [d for d in (explicit_doc_ids or []) if d]
    session_non_empty = [d for d in (session_doc_ids or []) if d]
    resolved_subject_id, is_explicit_subject = _resolve_subject_id(
        db, uid, question, subject_id, explicit_non_empty or session_non_empty, requested_stage
    )
    if wisdom_active and resolved_subject_id:
        subj_node_cnt = int(
            db.scalar(select(func.count(WisdomNode.id)).where(WisdomNode.user_id == uid, WisdomNode.subject_id == resolved_subject_id, WisdomNode.status == "active")) or 0
        )
        if subj_node_cnt == 0:
            rebuild_subject_spine(db, uid, resolved_subject_id)

    doc_stmt = select(Document).where(Document.user_id == uid, Document.status == "ready", Document.superseded_by.is_(None))
    degraded, degraded_reason, is_restricted = False, None, False

    if is_explicit_subject and resolved_subject_id:
        candidate_docs = list(db.scalars(doc_stmt.where(Document.subject_id == resolved_subject_id)))
        if subject_id is not None:
            is_restricted = True
        if not candidate_docs and subject_id is not None:
            degraded, degraded_reason = True, "当前指定学科下未找到就绪资料，已阻断跨学科回退。"
    elif resolved_subject_id:
        subj_docs = list(db.scalars(doc_stmt.where(Document.subject_id == resolved_subject_id)))
        candidate_docs = subj_docs if subj_docs else list(db.scalars(doc_stmt))
    else:
        candidate_docs = list(db.scalars(doc_stmt))

    candidate_map = {d.id: d for d in candidate_docs}
    profiles_by_doc = {p.document_id: p for p in db.scalars(select(DocumentProfile).where(DocumentProfile.user_id == uid))}
    allowed_ids = set(candidate_map.keys())

    if explicit_non_empty:
        allowed_ids &= set(explicit_non_empty)
        is_restricted = True
    if session_non_empty:
        allowed_ids &= set(session_non_empty)
        is_restricted = True
    if is_restricted and not allowed_ids and not degraded:
        degraded, degraded_reason = True, "当前指定资料范围与会话/学科范围交集为空，已阻断越界回退。"

    if requested_stage is not None:
        stage_ids = {
            doc_id for doc_id, prof in profiles_by_doc.items()
            if doc_id in candidate_map and prof.stage == requested_stage
            and prof.profile_status == "ready"
            and int(prof.source_revision or 0) == int(candidate_map[doc_id].wisdom_source_revision or 0)
        }
        allowed_ids &= stage_ids
        is_restricted = True
        if not allowed_ids:
            stage_label = "半期/期中" if requested_stage == "midterm" else "期末"
            degraded = True
            degraded_reason = f"当前范围内未找到标注为「{stage_label}」阶段的就绪资料，已阻断全库回退；请先为目标资料添加阶段备注。"

    scope_kind: ScopeKind = "empty" if (is_restricted and not allowed_ids) else ("restricted" if is_restricted else "unrestricted")

    # 2. 主干节点初选打分 + 1-hop 有界图传播（绝不修改节点能力状态）+ 真实资料覆盖打分
    node_stmt = select(WisdomNode).where(WisdomNode.user_id == uid, WisdomNode.status == "active")
    if resolved_subject_id:
        node_stmt = node_stmt.where(WisdomNode.subject_id == resolved_subject_id)
    nodes = list(db.scalars(node_stmt.order_by(WisdomNode.spine_order.asc())))
    node_id_list = [n.id for n in nodes]

    # 预拉取当前允许范围内的有效锚点（按 question_key 去重，修复 P2-2）
    node_q_keys: dict[str, set[tuple[str, str]]] = defaultdict(set)
    doc_anchor_nodes: dict[str, set[str]] = defaultdict(set)
    doc_anchor_counts: dict[str, int] = defaultdict(int)
    chunk_q_key: dict[str, str] = {}
    if node_id_list and (not is_restricted or allowed_ids):
        anc_stmt = (
            select(WisdomProfileAnchor.node_id, WisdomProfileAnchor.document_id, WisdomProfileAnchor.chunk_id, WisdomProfileAnchor.question_key, WisdomProfileAnchor.locator)
            .join(Document, Document.id == WisdomProfileAnchor.document_id)
            .where(
                WisdomProfileAnchor.node_id.in_(node_id_list),
                WisdomProfileAnchor.source_revision == Document.wisdom_source_revision,
                Document.user_id == uid,
                Document.superseded_by.is_(None),
            )
        )
        if is_restricted:
            anc_stmt = anc_stmt.where(WisdomProfileAnchor.document_id.in_(allowed_ids))
        for nid, did, cid, qkey, loc in db.execute(anc_stmt).all():
            key_token = (qkey or loc or cid)[:120]
            node_q_keys[nid].add((did, key_token))
            doc_anchor_nodes[did].add(nid)
            doc_anchor_counts[did] += 1
            if qkey:
                chunk_q_key[cid] = f"{did}:{qkey}"

    node_meta: dict[str, tuple[WisdomNode, WisdomSubskill | None, str, float, float, bool]] = {}
    base_scores: dict[str, float] = {}
    direct_support: set[str] = set()
    recent_err_nodes: set[str] = set()
    for node in nodes:
        pt_names = (node.outline_json or {}).get("point_names") or []
        t_match = _topic_similarity(question, node.title, pt_names)
        q_cnt = len(node_q_keys.get(node.id, set()))
        exam_str = min(1.0, math.log(1.0 + q_cnt) / math.log(6.0))
        skill = db.scalar(select(WisdomSubskill).join(WisdomNodeSkill, WisdomNodeSkill.sub_skill_id == WisdomSubskill.id).where(WisdomNodeSkill.node_id == node.id).limit(1))
        sk_status, weak_prio, has_err = "unobserved", 0.5, False
        if skill is not None:
            evs = collect_subskill_evidences(db, uid, skill.id)
            post, sk_status, has_err = compute_beta_posterior(evs), determine_subskill_status(evs), has_unresolved_direct_error_30d(evs)
            q_sc = compute_queue_scores(post, compute_effective_importance(1.0), has_unresolved_direct_error_30d=has_err)
            weak_prio = max(q_sc.repair_score, q_sc.exploration_score)
        goal_match = 1.0 if requested_stage else 0.5
        sc = 0.30 * t_match + 0.25 * exam_str + 0.35 * weak_prio + 0.10 * goal_match
        base_scores[node.id] = sc
        node_meta[node.id] = (node, skill, sk_status, weak_prio, t_match, has_err)
        if t_match > 0.5 or q_cnt > 0 or has_err:
            direct_support.add(node.id)
        if has_err:
            recent_err_nodes.add(node.id)

    if not direct_support and base_scores:
        direct_support = {nid for nid, _ in sorted(base_scores.items(), key=lambda p: (-p[1], p[0]))[:2]}

    propagated_node_ids: list[str] = []
    propagation_boosts: dict[str, float] = {}
    final_node_scores = dict(base_scores)
    if scope_kind != "empty" and resolved_subject_id and nodes:
        edges = get_active_graph_edges(db, uid, resolved_subject_id)
        if edges:
            prop = propagate_one_hop(
                base_scores, direct_support, edges, recent_err_nodes,
                max_seeds=2, max_edges_per_seed=2, max_added_nodes=2, max_boost=0.15,
            )
            final_node_scores = prop.final_scores
            propagated_node_ids = list(prop.added_nodes)
            propagation_boosts = {nid: round(b, 4) for nid, b in prop.boosts.items()}

    scored_nodes = sorted(
        [(final_node_scores.get(n.id, base_scores[n.id]), *node_meta[n.id][:4]) for n in nodes],
        key=lambda item: (-item[0], item[1].spine_order),
    )
    top_nodes = scored_nodes[:4] if scope_kind != "empty" else []
    selected_node_ids = [item[1].id for item in top_nodes]
    selected_node_set = set(selected_node_ids)
    target_node = top_nodes[0][1] if top_nodes else None
    target_skill = top_nodes[0][2] if top_nodes else None
    target_sk_status = top_nodes[0][3] if top_nodes else "unobserved"
    target_point_id = (
        db.scalar(select(WisdomNodePoint.point_id).where(WisdomNodePoint.node_id == target_node.id).order_by(WisdomNodePoint.order_index.asc()).limit(1))
        if target_node else None
    )
    if target_point_id is None and resolved_subject_id and scope_kind != "empty":
        target_point_id = db.scalar(select(KnowledgePoint.id).where(KnowledgePoint.user_id == uid, KnowledgePoint.subject_id == resolved_subject_id).order_by(KnowledgePoint.importance.desc()).limit(1))

    scored_docs: list[tuple[float, str]] = []
    for doc_id in sorted(allowed_ids):
        doc, prof = candidate_map[doc_id], profiles_by_doc.get(doc_id)
        stage_cred = (1.0 if prof.intent_source in ("user_note", "chat_note", "manual") else 0.8) if (prof and requested_stage and prof.stage == requested_stage) else (0.7 if (prof and prof.stage != "unknown") else 0.4)
        node_cov = (len(doc_anchor_nodes.get(doc_id, set()) & selected_node_set) / max(1, len(selected_node_set))) if selected_node_set else 0.0
        anc_comp = min(1.0, doc_anchor_counts.get(doc_id, 0) / 3.0) if doc_anchor_counts.get(doc_id, 0) > 0 else (0.3 if prof else 0.1)
        d_score = 0.45 * stage_cred + 0.25 * node_cov + 0.20 * _topic_similarity(question, doc.title or "") + 0.10 * anc_comp
        scored_docs.append((d_score, doc_id))

    scored_docs.sort(key=lambda pair: (-pair[0], pair[1]))
    matched_document_ids = [doc_id for _, doc_id in scored_docs[:6]]
    doc_score_map = {doc_id: sc for sc, doc_id in scored_docs[:6]}

    reveal_ok = bool(allow_answer_reveal) and not is_assessment_locked
    safe_only = is_assessment_locked or has_check or active_diag is not None or student_intent == "ask_hint" or not reveal_ok
    has_probe = bool(scope_kind != "empty" and target_skill is not None and has_verifiable_contract(target_skill.grading_contract_json))
    decision = select_pedagogical_action(
        exam_locked=is_assessment_locked, reveal_allowed=not safe_only,
        student_intent=student_intent, diagnostic_trigger="normal" if scope_kind == "empty" else trigger.decision,
        diagnosis_round=diagnosis_round, diagnosis_active=(has_check or active_diag is not None),
        has_valid_probe=has_probe, has_pending_micro_submission=False,
        has_exam_scope_or_deadline=bool(requested_stage and scope_kind != "empty"),
        subskill_status=target_sk_status,  # type: ignore[arg-type]
        degraded=degraded,
    )
    if scope_kind != "empty" and target_skill is not None:
        decision = _apply_policy_tiebreak(db, uid, target_skill.id, decision)
    safe_only = safe_only or decision.action != "DIRECT_EXPLAIN"
    final_hits: list[Hit] = []
    if scope_kind == "empty":
        final_hits = retrieve(db, question, [], user_id=uid, strict_document_scope=True, safe_chunks_only=safe_only)
    else:
        queries = [question]
        if target_node and target_node.title not in queries:
            queries.append(target_node.title)
        if target_skill and target_skill.condition_desc and target_skill.condition_desc not in queries:
            queries.append(target_skill.condition_desc)

        rrf_scores: dict[str, float] = {}
        hit_by_chunk: dict[str, Hit] = {}
        scope_ids = matched_document_ids if scope_kind == "restricted" else (matched_document_ids or None)
        for q_text in queries[:3]:
            q_hits = retrieve(
                db, q_text, scope_ids, k=8, user_id=uid,
                subject_id=resolved_subject_id if not scope_ids else None,
                strict_document_scope=(scope_kind == "restricted"), safe_chunks_only=safe_only,
            )
            for rank, h in enumerate(q_hits, start=1):
                rrf_scores[h.chunk.id] = rrf_scores.get(h.chunk.id, 0.0) + 1.0 / (60.0 + rank)
                hit_by_chunk.setdefault(h.chunk.id, h)

        max_rrf = max(rrf_scores.values(), default=1.0) or 1.0
        base_chunk_scores = {
            cid: 0.55 * (rrf_raw / max_rrf) + 0.25 * doc_score_map.get(hit_by_chunk[cid].chunk.document_id, 0.5) + 0.20 * (1.0 if target_node else 0.5)
            for cid, rrf_raw in rrf_scores.items()
        }
        remaining = list(base_chunk_scores.keys())
        per_doc_count: dict[str, int] = {}
        seen_families: set[str] = set()
        while remaining and len(final_hits) < 6:
            best_cid, best_eff = None, -1e9
            for cid in remaining:
                h = hit_by_chunk[cid]
                did = h.chunk.document_id
                if per_doc_count.get(did, 0) >= 2:
                    continue
                fam_key = chunk_q_key.get(cid) or f"doc:{did}"
                penalty = 0.15 if (fam_key in seen_families or per_doc_count.get(did, 0) > 0) else 0.0
                eff = base_chunk_scores[cid] - penalty
                if best_cid is None or eff > best_eff or (eff == best_eff and (h.chunk.ordinal, h.chunk.id) < (hit_by_chunk[best_cid].chunk.ordinal, hit_by_chunk[best_cid].chunk.id)):
                    best_cid, best_eff = cid, eff
            if best_cid is None:
                break
            remaining.remove(best_cid)
            chosen = hit_by_chunk[best_cid]
            did = chosen.chunk.document_id
            per_doc_count[did] = per_doc_count.get(did, 0) + 1
            seen_families.add(chunk_q_key.get(best_cid) or f"doc:{did}")
            final_hits.append(Hit(chosen.chunk, chosen.document_title, round(max(0.0, best_eff), 4)))

    subject_title = (db.get(Subject, resolved_subject_id).name if (resolved_subject_id and db.get(Subject, resolved_subject_id)) else "")
    learner_summary: list[dict[str, Any]] = [
        {"subskill_id": skill.id, "label": skill.title[:80], "status": sk_status, "target_action": decision.action, "priority_queue": "repair" if sk_status in ("blind_spot", "fragile") else "exploration"}
        for _, _, skill, sk_status, _ in top_nodes if skill is not None
    ]
    learner_preferences = []
    recent_memories = active_memories.order_by(LearnerMemory.updated_at.desc(), LearnerMemory.id)
    if not is_assessment_locked:
        learner_preferences = [
            {"title": memory.title[:60], "summary": memory.summary[:120]}
            for memory in db.scalars(recent_memories.where(LearnerMemory.tier == "core").limit(4))
        ]
    if not safe_only:
        learning_memories = recent_memories.where(
            LearnerMemory.tier != "core",
            LearnerMemory.memory_kind.in_(("legacy", "wisdom_chapter", "failure_mode")),
        )
        if resolved_subject_id:
            learning_memories = learning_memories.where(
                LearnerMemory.subject_id.is_(None) | (LearnerMemory.subject_id == resolved_subject_id)
            )
        for memory in db.scalars(learning_memories.limit(min(4, max(0, 6 - len(learner_summary))))):
            learner_summary.append({
                "subskill_id": memory.sub_skill_id or memory.id, "label": memory.title[:60], "note": memory.summary[:120],
                "status": "fragile" if memory.urgency == "urgent" else "unobserved",
                "target_action": decision.action, "priority_queue": "repair" if memory.urgency == "urgent" else "exploration",
            })

    citation_items = [
        {"handle": f"[{idx}]", "doc_title": h.document_title, "locator": h.chunk.locator or f"片段 {h.chunk.ordinal + 1}", "score": round(float(h.score or 0.5), 4), "snippet": (h.chunk.text or "")[:360], "is_general": False}
        for idx, h in enumerate(final_hits, start=1)
    ]
    history_rows = (
        list(reversed(list(db.scalars(select(ChatMessage).where(ChatMessage.session_id == session_id, ChatMessage.user_id == uid).order_by(ChatMessage.created_at.desc()).limit(6)))))
        if session_id else []
    )
    history_items = [{"role": msg.role, "summary": f"turn_{idx}_chars_{len(msg.content or '')}"} for idx, msg in enumerate(history_rows, start=1)]

    topic_label = target_node.title if target_node else (subject_title or "当前知识点")
    related_links = _related_workspace_links(db, uid, resolved_subject_id, topic_label)
    brief = serialize_tutor_brief(
        route_and_action={
            "action": decision.action, "reason_code": decision.reason_code,
            "allowed_slots": list(decision.allowed_slots), "max_chars": decision.max_chars,
            "scope_mode": scope_kind, "allow_answer_reveal": decision.allow_answer_reveal,
            "stage": requested_stage or "general", "subject_title": subject_title,
        },
        learner_summary=learner_summary, learner_preferences=learner_preferences, citations=citation_items, history=history_items,
        page_projection={
            "page_type": "chat",
            "focus_title": (target_node.title if target_node else (subject_title or "当前专题")),
            "active_check_id": active_check.check_id if active_check else (active_diag.active_check_id if active_diag else None),
            "public_prompt": (active_check.public_prompt[:240] if active_check else ""),
            "is_exam_mode": is_assessment_locked,
            "related_links": related_links,
        },
    )
    base_degraded_reply = render_degraded_reply(
        decision, topic=topic_label, feedback=degraded_reason or "",
        citations=[c["handle"] for c in citation_items[:3]],
    )
    degraded_reply = (
        f"{degraded_reason} {base_degraded_reply}".strip()
        if (degraded_reason and degraded_reason not in base_degraded_reply) else base_degraded_reply
    )

    return WisdomRouteResult(
        wisdom_active=wisdom_active, scope_kind=scope_kind, stage=requested_stage or "general",
        subject_id=resolved_subject_id, matched_document_ids=matched_document_ids,
        selected_node_ids=selected_node_ids,
        target_node_id=target_node.id if target_node else None,
        target_subskill_id=target_skill.id if target_skill else None,
        target_point_id=target_point_id, target_topic=topic_label,
        hits=final_hits, trigger=trigger, decision=decision, brief=brief,
        degraded=degraded, degraded_reason=degraded_reason, degraded_reply=degraded_reply,
        node_scores=[{"node_id": n.id, "title": n.title, "score": round(sc, 4)} for sc, n, _, _, _ in top_nodes],
        doc_scores=[{"document_id": did, "score": round(sc, 4)} for sc, did in scored_docs[:6]],
        diagnosis=to_diagnosis_summary(active_diag),
        propagated_node_ids=propagated_node_ids,
        propagation_boosts=propagation_boosts,
    )
