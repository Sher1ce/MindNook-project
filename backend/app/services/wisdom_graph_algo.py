"""S1-B 智慧库纯算法引擎（零 DB/外部依赖）。

跨章节 shared_weakness 方向性对照估计、1-hop 严格有界图传播、
5 态诊断状态机纯转移、教法后测收缩排序与非传递完全连接聚类提案。
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import math
from typing import AbstractSet, Any, Literal, Mapping, Sequence

from .wisdom_scoring import beta_cdf
from .wisdom_subskills_logic import (
    ALIAS_CANDIDATE_THRESHOLD, AUTO_MERGE_THRESHOLD, SubskillDescriptor,
    grading_contract_fingerprint, has_condition_conflict, weighted_subskill_similarity,
)

EdgeKind = Literal["prerequisite", "shared_weakness", "contrast", "exam_combo"]
EdgeStatus = Literal["candidate", "active", "archived"]
DiagnosisPhase = Literal["probe", "verify", "root_cause_lock", "micro_drill", "closure"]
DiagnosisClosureStatus = Literal["pending_verify", "passed_on_spot", "delayed_retest_scheduled", "open_hypothesis", "skipped"]
DiagnosisEventKind = Literal["attempt", "skip", "exit", "no_probe", "timeout"]
AttemptOutcome = Literal["pass", "signature_error", "other_wrong", "abstain"]


# 1. Cross-chapter shared_weakness directional controlled estimator
@dataclass(frozen=True)
class CrossNodePair:
    attempt_id_a: str
    attempt_id_b: str
    a_had_error: bool
    b_had_same_error: bool
    observed_at: datetime
    intervened_between: bool = False


@dataclass(frozen=True)
class SharedWeaknessEstimate:
    confidence: float
    eligible_active: bool
    recommended_status: Literal["active", "candidate"]
    error_group_n: int
    error_group_hits: int
    pass_group_n: int
    pass_group_hits: int
    distinct_days: int
    error_group_days: int
    pass_group_days: int


def _to_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc) if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _beta_diff_prob(a1: float, b1: float, a0: float, b0: float, delta: float, steps: int = 200) -> float:
    """Compute Pr(R1 - R0 > delta) for R1~Beta(a1,b1), R0~Beta(a0,b0) via composite Simpson."""
    if delta >= 1.0:
        return 0.0
    if delta <= -1.0:
        return 1.0
    n = steps if steps % 2 == 0 else steps + 1
    lo, hi = max(0.0, delta), 1.0
    h = (hi - lo) / n
    log_norm = math.lgamma(a1 + b1) - math.lgamma(a1) - math.lgamma(b1)

    def _f(x: float) -> float:
        if x <= lo or x <= 0.0:
            return 0.0
        if x >= 1.0:
            return (a1 if b1 == 1.0 else 0.0) * beta_cdf(1.0 - delta, a0, b0)
        pdf = math.exp(log_norm + (a1 - 1.0) * math.log(x) + (b1 - 1.0) * math.log(1.0 - x))
        return pdf * beta_cdf(x - delta, a0, b0)

    total = _f(lo) + _f(hi) + sum((4.0 if i % 2 else 2.0) * _f(lo + i * h) for i in range(1, n))
    return max(0.0, min(1.0, total * h / 3.0))


def estimate_shared_weakness_confidence(
    pairs: Sequence[CrossNodePair], *, window_days: int = 90, delta: float = 0.15,
    min_group_samples: int = 6, min_distinct_days: int = 3, activation_threshold: float = 0.90,
    now_utc: datetime | None = None,
) -> SharedWeaknessEstimate:
    """Directional controlled Beta estimator for c_{A->B} = Pr(r1 - r0 > delta)."""
    if not pairs:
        return SharedWeaknessEstimate(0.0, False, "candidate", 0, 0, 0, 0, 0, 0, 0)
    ref_now = _to_utc(now_utc) if now_utc is not None else max(_to_utc(p.observed_at) for p in pairs)
    max_age_sec = float(window_days) * 86400.0
    used_a, used_b, all_days, err_days, pass_days = set(), set(), set(), set(), set()
    e1 = n1 = e0 = n0 = 0
    for p in sorted(pairs, key=lambda it: (_to_utc(it.observed_at), it.attempt_id_a, it.attempt_id_b)):
        if p.intervened_between or not p.attempt_id_a or not p.attempt_id_b:
            continue
        ts = _to_utc(p.observed_at)
        age = (ref_now - ts).total_seconds()
        if age > max_age_sec or age < -60.0 or p.attempt_id_a in used_a or p.attempt_id_b in used_b:
            continue
        used_a.add(p.attempt_id_a)
        used_b.add(p.attempt_id_b)
        day = (ts.year, ts.month, ts.day)
        all_days.add(day)
        if p.a_had_error:
            n1, e1 = n1 + 1, e1 + int(bool(p.b_had_same_error))
            err_days.add(day)
        else:
            n0, e0 = n0 + 1, e0 + int(bool(p.b_had_same_error))
            pass_days.add(day)
    conf = _beta_diff_prob(1.0 + e1, 1.0 + (n1 - e1), 1.0 + e0, 1.0 + (n0 - e0), delta)
    elig = n1 >= min_group_samples and n0 >= min_group_samples and len(all_days) >= min_distinct_days and conf >= activation_threshold
    return SharedWeaknessEstimate(conf, elig, "active" if elig else "candidate", n1, e1, n0, e0, len(all_days), len(err_days), len(pass_days))


# 2. Strictly bounded 1-hop graph propagation (cycle-safe, no status mutation)
@dataclass(frozen=True)
class GraphEdge:
    from_node_id: str
    to_node_id: str
    kind: EdgeKind
    confidence: float = 0.0
    status: EdgeStatus = "candidate"
    trigger: float = 1.0
    sub_skill_id: str | None = None


@dataclass(frozen=True)
class PropagationResult:
    final_scores: dict[str, float]
    boosts: dict[str, float]
    seed_nodes: tuple[str, ...]
    added_nodes: tuple[str, ...]
    candidate_suggestions: tuple[GraphEdge, ...]
    pairing_hints: tuple[GraphEdge, ...]
    mutates_node_status: bool = False


def propagate_one_hop(
    seed_scores: Mapping[str, float], direct_support_nodes: AbstractSet[str],
    edges: Sequence[GraphEdge], recent_error_nodes: AbstractSet[str], *,
    max_seeds: int = 2, max_edges_per_seed: int = 2, max_added_nodes: int = 2, max_boost: float = 0.15,
) -> PropagationResult:
    """Strictly 1-hop bounded priority propagation; never recurses, never mutates node status."""
    elig = sorted(((nid, float(sc)) for nid, sc in seed_scores.items() if nid in direct_support_nodes), key=lambda p: (-p[1], p[0]))
    selected_seeds = tuple(nid for nid, _ in elig[: max(0, max_seeds)])
    seed_set, cand_sugg, pair_hints, raw_boosts = set(selected_seeds), [], [], {}
    for seed_id in selected_seeds:
        pos_edges: list[tuple[float, GraphEdge]] = []
        for edge in edges:
            if edge.from_node_id != seed_id or edge.to_node_id == seed_id or edge.status == "archived":
                continue
            if edge.status == "candidate":
                cand_sugg.append(edge)
                continue
            if edge.status != "active":
                continue
            if edge.kind in ("contrast", "exam_combo"):
                pair_hints.append(edge)
                continue
            conf = max(0.0, min(1.0, float(edge.confidence)))
            contrib = ((0.15 * conf) if seed_id in recent_error_nodes else 0.0) if edge.kind == "shared_weakness" else (
                0.16 * conf * max(0.0, min(1.0, float(edge.trigger))) if edge.kind == "prerequisite" else 0.0
            )
            if contrib > 0.0:
                pos_edges.append((contrib, edge))
        pos_edges.sort(key=lambda p: (-p[0], p[1].to_node_id, p[1].kind))
        for contrib, edge in pos_edges[: max(0, max_edges_per_seed)]:
            raw_boosts[edge.to_node_id] = max(raw_boosts.get(edge.to_node_id, 0.0), min(max_boost, contrib))
    non_seeds = sorted(((nid, b) for nid, b in raw_boosts.items() if nid not in seed_set), key=lambda p: (-p[1], p[0]))
    kept_added = tuple(nid for nid, _ in non_seeds[: max(0, max_added_nodes)])
    kept_set = set(kept_added)
    boosts = {nid: min(max_boost, b) for nid, b in raw_boosts.items() if nid in seed_set or nid in kept_set}
    final_scores = {nid: min(1.0, max(0.0, float(sc))) for nid, sc in seed_scores.items()}
    for nid, b in boosts.items():
        final_scores[nid] = min(1.0, max(0.0, final_scores.get(nid, 0.0) + b))
    return PropagationResult(final_scores, boosts, selected_seeds, kept_added, tuple(cand_sugg), tuple(pair_hints), False)


# 3. Five-state diagnostic state machine (pure transitions)
@dataclass(frozen=True)
class DiagnosisSnapshot:
    phase: DiagnosisPhase = "probe"
    version: int = 1
    probe_count: int = 0
    drill_count: int = 0
    hypotheses: tuple[str, ...] = ()
    candidate_signature: str | None = None
    probe_families: tuple[str, ...] = ()
    locked_root_cause: str | None = None
    closure_status: DiagnosisClosureStatus | None = None
    evidence_trail: tuple[dict[str, Any], ...] = ()
    reopen_count: int = 0


@dataclass(frozen=True)
class DiagnosisEvent:
    kind: DiagnosisEventKind = "attempt"
    outcome: AttemptOutcome | None = None
    matched_signature: str | None = None
    family_id: str = ""
    used_hint: bool = False
    used_answer: bool = False
    is_guess: bool = False
    ruled_out_hypotheses: tuple[str, ...] = ()
    check_id: str = ""


@dataclass(frozen=True)
class DiagnosisTransition:
    snapshot: DiagnosisSnapshot
    next_action: str
    reason_code: str
    schedule_delayed_retest: bool = False
    passed_phases: tuple[DiagnosisPhase, ...] = ()


def _next_snap(state: DiagnosisSnapshot, event: DiagnosisEvent, note: str, **changes: Any) -> DiagnosisSnapshot:
    entry = {
        "from_phase": state.phase, "kind": event.kind, "outcome": event.outcome,
        "signature": event.matched_signature, "family_id": event.family_id,
        "assisted": bool(event.used_hint or event.used_answer or event.is_guess),
        "check_id": event.check_id, "note": note,
    }
    return replace(state, version=state.version + 1, evidence_trail=(*state.evidence_trail, entry), **changes)


def _with_fam(families: tuple[str, ...], fam: str) -> tuple[str, ...]:
    return families if (not fam or fam in families) else (*families, fam)


def advance_diagnosis_state(state: DiagnosisSnapshot, event: DiagnosisEvent) -> DiagnosisTransition:
    """Pure 5-state transition engine: probe -> verify -> root_cause_lock -> micro_drill -> closure."""
    assisted = bool(event.used_hint or event.used_answer or event.is_guess)
    if event.kind in ("skip", "exit"):
        return DiagnosisTransition(_next_snap(state, event, "skipped", phase="closure", closure_status="skipped"), "DIRECT_EXPLAIN", "user_skipped_or_exited", False, ("closure",))
    if event.kind == "no_probe":
        return DiagnosisTransition(_next_snap(state, event, "no_probe", phase="closure", closure_status="open_hypothesis"), "DIRECT_EXPLAIN", "no_discriminative_probe", False, ("closure",))
    if event.kind == "timeout":
        return DiagnosisTransition(_next_snap(state, event, "timeout", phase="closure", closure_status="pending_verify"), "DIRECT_EXPLAIN", "diagnosis_expired", False, ("closure",))
    if state.phase == "closure":
        return DiagnosisTransition(state, "DIRECT_EXPLAIN", "already_closed")
    if state.phase == "root_cause_lock":
        return DiagnosisTransition(_next_snap(state, event, "enter_drill", phase="micro_drill"), "MICRO_VERIFY", "enter_micro_drill", False, ("micro_drill",))

    if state.phase == "probe":
        if assisted:
            return DiagnosisTransition(_next_snap(state, event, "probe_assisted"), "DIAGNOSE_STEP", "probe_assisted_retry")
        n_probes, fams = state.probe_count + 1, _with_fam(state.probe_families, event.family_id)
        if event.outcome == "signature_error" and event.matched_signature:
            narrowed = tuple(h for h in state.hypotheses if h == event.matched_signature) or (event.matched_signature,)
            if n_probes >= 2:
                return DiagnosisTransition(_next_snap(state, event, "probe_cap", phase="closure", probe_count=n_probes, hypotheses=narrowed, candidate_signature=event.matched_signature, probe_families=fams, closure_status="open_hypothesis"), "DIRECT_EXPLAIN", "probe_budget_exhausted", False, ("closure",))
            return DiagnosisTransition(_next_snap(state, event, "probe_sig_hit", phase="verify", probe_count=n_probes, hypotheses=narrowed, candidate_signature=event.matched_signature, probe_families=fams), "DIAGNOSE_STEP", "first_signature_hit_verify", False, ("verify",))
        if event.outcome == "pass":
            ruled = set(event.ruled_out_hypotheses)
            rem = tuple(h for h in state.hypotheses if h.lower() != "other" and h not in ruled) if ruled else ()
            if not rem:
                return DiagnosisTransition(_next_snap(state, event, "probe_pass_close", phase="closure", probe_count=n_probes, hypotheses=(), candidate_signature=None, probe_families=fams, closure_status="passed_on_spot"), "DIRECT_EXPLAIN", "all_hypotheses_ruled_out", True, ("closure",))
            if n_probes >= 2:
                return DiagnosisTransition(_next_snap(state, event, "probe_cap", phase="closure", probe_count=n_probes, hypotheses=rem, probe_families=fams, closure_status="open_hypothesis"), "DIRECT_EXPLAIN", "probe_budget_exhausted", False, ("closure",))
            return DiagnosisTransition(_next_snap(state, event, "probe_narrowed", probe_count=n_probes, hypotheses=rem, probe_families=fams), "DIAGNOSE_STEP", "hypothesis_narrowed_by_pass")
        if n_probes >= 2:
            return DiagnosisTransition(_next_snap(state, event, "probe_inconclusive", phase="closure", probe_count=n_probes, probe_families=fams, closure_status="open_hypothesis"), "DIRECT_EXPLAIN", "probe_budget_exhausted", False, ("closure",))
        return DiagnosisTransition(_next_snap(state, event, "probe_retry", probe_count=n_probes, probe_families=fams), "DIAGNOSE_STEP", "probe_abstained" if event.outcome == "abstain" else "probe_unmatched_wrong")

    if state.phase == "verify":
        if assisted:
            return DiagnosisTransition(_next_snap(state, event, "verify_assisted"), "DIAGNOSE_STEP", "verify_assisted_retry")
        if event.outcome == "signature_error" and state.candidate_signature and event.matched_signature == state.candidate_signature:
            if not event.family_id or event.family_id in state.probe_families:
                return DiagnosisTransition(_next_snap(state, event, "same_family"), "DIAGNOSE_STEP", "verify_requires_new_family")
            snap = _next_snap(state, event, "root_cause_locked", phase="micro_drill", probe_count=state.probe_count + 1, hypotheses=(state.candidate_signature,), probe_families=_with_fam(state.probe_families, event.family_id), locked_root_cause=state.candidate_signature)
            return DiagnosisTransition(snap, "MICRO_VERIFY", "root_cause_locked_to_drill", False, ("root_cause_lock", "micro_drill"))
        snap = _next_snap(state, event, "verify_inconclusive", phase="closure", probe_count=state.probe_count + 1, probe_families=_with_fam(state.probe_families, event.family_id), locked_root_cause=None, closure_status="open_hypothesis")
        return DiagnosisTransition(snap, "DIRECT_EXPLAIN", "verify_inconclusive_open_hypothesis", False, ("closure",))

    # state.phase == "micro_drill"
    if assisted:
        return DiagnosisTransition(_next_snap(state, event, "drill_assisted_blocked"), "SCAFFOLD_HINT", "micro_drill_assisted_blocked")
    if event.outcome == "abstain":
        return DiagnosisTransition(_next_snap(state, event, "drill_abstain"), "MICRO_VERIFY", "micro_drill_abstained")
    if event.outcome == "pass":
        if event.family_id and event.family_id in state.probe_families:
            return DiagnosisTransition(_next_snap(state, event, "drill_same_family"), "MICRO_VERIFY", "micro_drill_requires_new_family")
        snap = _next_snap(state, event, "drill_passed", phase="closure", drill_count=state.drill_count + 1, probe_families=_with_fam(state.probe_families, event.family_id), closure_status="passed_on_spot")
        return DiagnosisTransition(snap, "DIRECT_EXPLAIN", "micro_drill_passed_on_spot", True, ("closure",))
    n_drills = state.drill_count + 1
    fams = _with_fam(state.probe_families, event.family_id)
    if n_drills > 1:
        return DiagnosisTransition(_next_snap(state, event, "drill_exhausted", phase="closure", drill_count=n_drills, probe_families=fams, closure_status="delayed_retest_scheduled"), "DIRECT_EXPLAIN", "micro_drill_delayed_retest", True, ("closure",))
    return DiagnosisTransition(_next_snap(state, event, "drill_failed_retry", drill_count=n_drills, probe_families=fams), "SCAFFOLD_HINT", "micro_drill_retry_new_family")


def reopen_diagnosis_snapshot(
    state: DiagnosisSnapshot, event: DiagnosisEvent, *, new_hypotheses: Sequence[str] = ()
) -> DiagnosisTransition:
    """Safely reopen a closed diagnosis on an independent counterexample, preserving history."""
    if state.phase != "closure" or event.used_hint or event.used_answer or event.is_guess or event.outcome not in ("signature_error", "other_wrong"):
        return DiagnosisTransition(state, "DIRECT_EXPLAIN", "reopen_rejected_not_counterexample")
    hyps = tuple(dict.fromkeys(new_hypotheses)) or ((event.matched_signature,) if event.matched_signature else state.hypotheses)
    snap = _next_snap(
        state, event, "reopened_by_counterexample", phase="probe", probe_count=0, drill_count=0,
        hypotheses=hyps, candidate_signature=None, probe_families=_with_fam((), event.family_id),
        locked_root_cause=None, closure_status=None, reopen_count=state.reopen_count + 1,
    )
    return DiagnosisTransition(snap, "DIAGNOSE_STEP", "reopened_by_counterexample", False, ("probe",))


# 4. Pedagogical policy shrinkage ranking
@dataclass(frozen=True)
class PolicyOutcomeRecord:
    action: str
    followup_outcome: AttemptOutcome | None = None
    passed: bool | None = None
    skipped: bool = False
    assisted: bool = False


@dataclass(frozen=True)
class ActionRankResult:
    action: str
    successes: int
    trials: int
    shrunk_rate: float
    eligible_for_tiebreak: bool
    pinned_by_preference: bool = False


def rank_pedagogical_actions(
    candidate_actions: Sequence[str], logs: Sequence[PolicyOutcomeRecord], *,
    explicit_preference: str | None = None, min_comparable_samples: int = 5,
) -> list[ActionRankResult]:
    """Rank actions by (s+2)/(n+4) only when comparable actions each have >= min samples."""
    ordered = list(dict.fromkeys(a for a in candidate_actions if a))
    counts: dict[str, list[int]] = {a: [0, 0] for a in ordered}
    for rec in logs:
        if rec.action not in counts or rec.skipped:
            continue
        if rec.passed is None and (rec.followup_outcome is None or rec.followup_outcome == "abstain"):
            continue
        counts[rec.action][1] += 1
        counts[rec.action][0] += int(bool(rec.passed) if rec.passed is not None else (rec.followup_outcome == "pass"))
    base = [
        ActionRankResult(a, counts[a][0], counts[a][1], (counts[a][0] + 2.0) / (counts[a][1] + 4.0), counts[a][1] >= min_comparable_samples, explicit_preference == a)
        for a in ordered
    ]
    elig_slots = [idx for idx, it in enumerate(base) if it.eligible_for_tiebreak]
    if len(elig_slots) >= 2:
        for slot, item in zip(elig_slots, sorted((base[i] for i in elig_slots), key=lambda it: (-it.shrunk_rate, ordered.index(it.action)))):
            base[slot] = item
    if explicit_preference and explicit_preference in counts:
        return [it for it in base if it.action == explicit_preference] + [it for it in base if it.action != explicit_preference]
    return base


# 5. Strictly non-transitive complete-linkage subskill clustering
@dataclass(frozen=True)
class ClusterCandidate:
    skill_id: str
    operation: str
    object_desc: str = ""
    condition_desc: str = ""
    observable_output: str = ""
    grading_contract_type: str = ""
    title: str = ""
    grading_contract: Mapping[str, Any] | None = None
    support_count: int = 1

    def to_descriptor(self) -> SubskillDescriptor:
        return SubskillDescriptor(self.skill_id, self.operation, self.object_desc, self.condition_desc, self.observable_output, self.grading_contract_type, self.title, self.grading_contract)


@dataclass(frozen=True)
class AutoMergeGroup:
    target_skill_id: str
    member_skill_ids: tuple[str, ...]
    min_pairwise_similarity: float
    contract_fingerprint: str


@dataclass(frozen=True)
class AliasSuggestion:
    skill_id_a: str
    skill_id_b: str
    similarity: float
    reason_code: str


@dataclass(frozen=True)
class ClusterBatchProposal:
    auto_merge_groups: tuple[AutoMergeGroup, ...]
    alias_suggestions: tuple[AliasSuggestion, ...]
    unclustered_skill_ids: tuple[str, ...]


def _cand_fp(c: ClusterCandidate) -> str:
    if c.grading_contract is not None:
        return grading_contract_fingerprint(c.grading_contract)
    return grading_contract_fingerprint({"kind": c.grading_contract_type}) if c.grading_contract_type else ""


def propose_subskill_clusters(
    candidates: Sequence[ClusterCandidate],
    *,
    auto_merge_threshold: float = AUTO_MERGE_THRESHOLD,
    alias_threshold: float = ALIAS_CANDIDATE_THRESHOLD,
) -> ClusterBatchProposal:
    """Complete-linkage batch clusterer: every member pair in an auto-merge group must satisfy s >= 0.88."""
    by_op: dict[str, list[ClusterCandidate]] = {}
    for cand in candidates:
        by_op.setdefault(cand.operation, []).append(cand)
    groups: list[AutoMergeGroup] = []
    aliases: list[AliasSuggestion] = []
    unclustered: list[str] = []

    for op in sorted(by_op):
        items = sorted(by_op[op], key=lambda c: c.skill_id)
        descs = {c.skill_id: c.to_descriptor() for c in items}
        fps = {c.skill_id: _cand_fp(c) for c in items}
        by_id = {c.skill_id: c for c in items}
        sims: dict[tuple[str, str], float] = {}
        conflicts: set[tuple[str, str]] = set()
        for i, ci in enumerate(items):
            for cj in items[i + 1 :]:
                pair = (ci.skill_id, cj.skill_id)
                if has_condition_conflict(ci.condition_desc, cj.condition_desc):
                    conflicts.add(pair)
                else:
                    sims[pair] = weighted_subskill_similarity(descs[ci.skill_id], descs[cj.skill_id])

        def _pk(a: str, b: str) -> tuple[str, str]:
            return (a, b) if a < b else (b, a)

        def _can_link(c1: list[str], c2: list[str]) -> float | None:
            fp0 = fps[c1[0]]
            if not fp0 or any(fps[x] != fp0 for x in c2):
                return None
            min_s = 1.0
            for u in c1:
                for v in c2:
                    pk = _pk(u, v)
                    if pk in conflicts or sims.get(pk, 0.0) < auto_merge_threshold:
                        return None
                    min_s = min(min_s, sims[pk])
            return min_s

        clusters: list[list[str]] = [[c.skill_id] for c in items]
        while True:
            best: tuple[float, int, int] | None = None
            for i in range(len(clusters)):
                for j in range(i + 1, len(clusters)):
                    ms = _can_link(clusters[i], clusters[j])
                    if ms is not None and (best is None or ms > best[0]):
                        best = (ms, i, j)
            if best is None:
                break
            clusters[best[1]] = sorted(clusters[best[1]] + clusters[best[2]])
            clusters.pop(best[2])

        cluster_of: dict[str, int] = {}
        for idx, cl in enumerate(clusters):
            for sid in cl:
                cluster_of[sid] = idx
            if len(cl) >= 2:
                target = sorted(cl, key=lambda sid: (-by_id[sid].support_count, sid))[0]
                members = (target, *[sid for sid in cl if sid != target])
                min_s = min(sims[_pk(u, v)] for ai, u in enumerate(cl) for v in cl[ai + 1 :])
                groups.append(AutoMergeGroup(target, members, min_s, fps[target]))
            else:
                unclustered.append(cl[0])

        for (u, v), s in sorted(sims.items()):
            if cluster_of[u] == cluster_of[v]:
                continue
            if alias_threshold <= s < auto_merge_threshold:
                aliases.append(AliasSuggestion(u, v, s, "similarity_in_alias_band"))
            elif s >= auto_merge_threshold:
                aliases.append(AliasSuggestion(u, v, s, "contract_fingerprint_mismatch" if (not fps[u] or fps[u] != fps[v]) else "blocked_transitive_merge"))

    return ClusterBatchProposal(tuple(groups), tuple(aliases), tuple(sorted(unclustered)))
