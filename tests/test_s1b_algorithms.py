"""S1-B 智慧库纯算法引擎全面单元测试（0 LLM、0 DB、纯确定性）。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math

from backend.app.services.wisdom.wisdom_graph_algo import (
    ClusterCandidate,
    CrossNodePair,
    DiagnosisEvent,
    DiagnosisSnapshot,
    GraphEdge,
    PolicyOutcomeRecord,
    advance_diagnosis_state,
    estimate_shared_weakness_confidence,
    propagate_one_hop,
    propose_subskill_clusters,
    rank_pedagogical_actions,
    reopen_diagnosis_snapshot,
)


# ---------------------------------------------------------------------------
# 1. Cross-chapter shared_weakness directional controlled estimator
# ---------------------------------------------------------------------------


def test_shared_weakness_astra_example_and_propagation_gain():
    base = datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)
    # Astra benchmark: A-error group 5/6 B-error -> Beta(6, 2); A-pass group 1/6 B-error -> Beta(2, 6)
    pairs = [
        CrossNodePair(f"ea{i}", f"eb{i}", True, i < 5, base + timedelta(days=i))
        for i in range(6)
    ] + [
        CrossNodePair(f"pa{i}", f"pb{i}", False, i < 1, base + timedelta(days=i))
        for i in range(6)
    ]
    est = estimate_shared_weakness_confidence(pairs, now_utc=base + timedelta(days=10))
    assert math.isclose(est.confidence, 0.943, abs_tol=0.005)
    assert est.eligible_active is True
    assert est.recommended_status == "active"
    assert (est.error_group_n, est.error_group_hits) == (6, 5)
    assert (est.pass_group_n, est.pass_group_hits) == (6, 1)
    assert est.distinct_days >= 3

    # Feed c_{A->B} into 1-hop propagation -> G(B) = 0.15 * c ≈ 0.141
    prop = propagate_one_hop(
        seed_scores={"A": 0.70, "B": 0.40},
        direct_support_nodes={"A"},
        edges=[GraphEdge("A", "B", "shared_weakness", confidence=est.confidence, status="active")],
        recent_error_nodes={"A"},
    )
    assert math.isclose(prop.boosts["B"], 0.15 * est.confidence, abs_tol=1e-6)
    assert math.isclose(prop.boosts["B"], 0.141, abs_tol=0.002)
    assert math.isclose(prop.final_scores["B"], 0.40 + prop.boosts["B"], abs_tol=1e-6)
    assert prop.mutates_node_status is False


def test_shared_weakness_filters_window_intervention_dedup_and_thresholds():
    now = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
    # All on 2 days only (< 3 distinct days) + intervened + out-of-window + duplicate attempt IDs
    pairs = [
        CrossNodePair("a1", "b1", True, True, now - timedelta(days=1)),
        CrossNodePair("a1", "b99", True, True, now - timedelta(days=1)),  # dup attempt_id_a dropped
        CrossNodePair("a99", "b1", True, True, now - timedelta(days=1)),  # dup attempt_id_b dropped
        CrossNodePair("a2", "b2", True, True, now - timedelta(days=100)),  # > 90d dropped
        CrossNodePair("a3", "b3", True, True, now - timedelta(days=2), intervened_between=True),  # intervened dropped
        CrossNodePair("a4", "b4", True, True, now - timedelta(days=2)),
        CrossNodePair("a5", "b5", True, True, now - timedelta(days=2)),
        CrossNodePair("a6", "b6", True, True, now - timedelta(days=2)),
        CrossNodePair("a7", "b7", True, True, now - timedelta(days=1)),
        CrossNodePair("a8", "b8", True, False, now - timedelta(days=1)),
    ] + [
        CrossNodePair(f"p{i}", f"q{i}", False, False, now - timedelta(days=1 + (i % 2)))
        for i in range(6)
    ]
    est_2days = estimate_shared_weakness_confidence(pairs, now_utc=now)
    assert est_2days.error_group_n == 6 and est_2days.pass_group_n == 6
    assert est_2days.distinct_days == 2
    assert est_2days.eligible_active is False
    assert est_2days.recommended_status == "candidate"

    # Insufficient samples (< 6 in pass group) falls back to candidate even with high confidence
    small = [CrossNodePair(f"e{i}", f"eb{i}", True, True, now - timedelta(days=i)) for i in range(6)] + [
        CrossNodePair(f"p{i}", f"pb{i}", False, False, now - timedelta(days=i)) for i in range(5)
    ]
    est_small = estimate_shared_weakness_confidence(small, now_utc=now)
    assert est_small.eligible_active is False
    assert est_small.recommended_status == "candidate"


# ---------------------------------------------------------------------------
# 2. Strictly bounded 1-hop graph propagation (cycle-safe, edge semantics)
# ---------------------------------------------------------------------------


def test_propagate_one_hop_strong_cycle_no_two_hop_and_caps():
    # Dense cycle A <-> B <-> C <-> D <-> A plus extra neighbors E, F
    edges = [
        GraphEdge("A", "B", "shared_weakness", confidence=0.95, status="active"),
        GraphEdge("A", "C", "shared_weakness", confidence=0.92, status="active"),
        GraphEdge("A", "E", "shared_weakness", confidence=0.80, status="active"),
        GraphEdge("B", "D", "shared_weakness", confidence=0.99, status="active"),  # 2-hop from A -> MUST NOT trigger!
        GraphEdge("C", "D", "prerequisite", confidence=1.0, status="active", trigger=1.0),
        GraphEdge("D", "A", "shared_weakness", confidence=0.99, status="active"),
        GraphEdge("A", "A", "shared_weakness", confidence=1.0, status="active"),  # self-loop ignored
        GraphEdge("A", "F", "shared_weakness", confidence=0.95, status="candidate"),  # candidate -> 0 gain
        GraphEdge("A", "G", "contrast", confidence=0.95, status="active"),  # contrast -> pairing hint only
        GraphEdge("A", "H", "exam_combo", confidence=0.95, status="active"),  # exam_combo -> pairing hint only
    ]
    res = propagate_one_hop(
        seed_scores={"A": 0.90, "B": 0.20, "C": 0.15, "D": 0.10},
        direct_support_nodes={"A"},  # Only A is direct support seed
        edges=edges,
        recent_error_nodes={"A", "B", "C"},
        max_seeds=2,
        max_edges_per_seed=2,
        max_added_nodes=2,
        max_boost=0.15,
    )
    assert res.seed_nodes == ("A",)
    assert len(res.added_nodes) <= 2
    assert set(res.added_nodes) == {"B", "C"}
    assert "D" not in res.boosts  # strictly 1-hop: B->D never expanded!
    assert "E" not in res.boosts  # max_edges_per_seed=2 capped E
    assert "F" not in res.boosts  # candidate edge gives 0.0 gain
    assert len(res.candidate_suggestions) == 1 and res.candidate_suggestions[0].to_node_id == "F"
    assert {e.to_node_id for e in res.pairing_hints} == {"G", "H"}
    assert all(v <= 0.15 + 1e-12 for v in res.boosts.values())
    assert all(0.0 <= v <= 1.0 for v in res.final_scores.values())
    assert res.mutates_node_status is False


def test_propagate_shared_weakness_requires_recent_error_and_prereq_capped():
    edges = [
        GraphEdge("A", "B", "shared_weakness", confidence=0.95, status="active"),
        GraphEdge("A", "C", "prerequisite", confidence=1.0, status="active", trigger=1.0),  # 0.16 capped to 0.15
    ]
    res = propagate_one_hop(
        seed_scores={"A": 0.95, "C": 0.92},
        direct_support_nodes={"A"},
        edges=edges,
        recent_error_nodes=set(),  # A has no recent error -> shared_weakness gives 0
    )
    assert "B" not in res.boosts
    assert math.isclose(res.boosts["C"], 0.15, abs_tol=1e-9)
    assert math.isclose(res.final_scores["C"], 1.0, abs_tol=1e-9)  # final score capped at 1.0


# ---------------------------------------------------------------------------
# 3. Five-state diagnostic state machine
# ---------------------------------------------------------------------------


def test_diagnosis_full_five_state_path_and_hint_blocks_closure():
    s0 = DiagnosisSnapshot(phase="probe", version=1, hypotheses=("drop_inv_x", "wrong_chain", "other"))

    # Probe: 1st independent hit on drop_inv_x -> verify
    t1 = advance_diagnosis_state(
        s0, DiagnosisEvent(outcome="signature_error", matched_signature="drop_inv_x", family_id="fam1", check_id="c1")
    )
    assert t1.snapshot.phase == "verify"
    assert t1.snapshot.probe_count == 1
    assert t1.snapshot.candidate_signature == "drop_inv_x"

    # Verify: same family does NOT lock root cause
    t_same = advance_diagnosis_state(
        t1.snapshot, DiagnosisEvent(outcome="signature_error", matched_signature="drop_inv_x", family_id="fam1", check_id="c1b")
    )
    assert t_same.snapshot.phase == "verify"
    assert t_same.reason_code == "verify_requires_new_family"

    # Verify: different family reproduces drop_inv_x -> root_cause_lock -> micro_drill
    t2 = advance_diagnosis_state(
        t1.snapshot, DiagnosisEvent(outcome="signature_error", matched_signature="drop_inv_x", family_id="fam2", check_id="c2")
    )
    assert t2.snapshot.phase == "micro_drill"
    assert t2.snapshot.locked_root_cause == "drop_inv_x"
    assert t2.passed_phases == ("root_cause_lock", "micro_drill")

    # MicroDrill: pass with hint / answer / guess MUST NEVER advance to closure!
    for kw in ({"used_hint": True}, {"used_answer": True}, {"is_guess": True}):
        t_block = advance_diagnosis_state(
            t2.snapshot, DiagnosisEvent(outcome="pass", family_id="fam3", check_id="c3h", **kw)
        )
        assert t_block.snapshot.phase == "micro_drill"
        assert t_block.snapshot.closure_status is None
        assert t_block.reason_code == "micro_drill_assisted_blocked"

    # MicroDrill: unprompted pass on fresh family -> closure(passed_on_spot) + delayed retest
    t3 = advance_diagnosis_state(
        t2.snapshot, DiagnosisEvent(outcome="pass", family_id="fam3", check_id="c3")
    )
    assert t3.snapshot.phase == "closure"
    assert t3.snapshot.closure_status == "passed_on_spot"
    assert t3.schedule_delayed_retest is True

    # Reopen on independent counterexample -> back to probe preserving history trail
    t_reopen = reopen_diagnosis_snapshot(
        t3.snapshot, DiagnosisEvent(outcome="signature_error", matched_signature="drop_inv_x", family_id="fam4", check_id="c4")
    )
    assert t_reopen.snapshot.phase == "probe"
    assert t_reopen.snapshot.reopen_count == 1
    assert t_reopen.snapshot.locked_root_cause is None
    assert len(t_reopen.snapshot.evidence_trail) == len(t3.snapshot.evidence_trail) + 1

    # Assisted counterexample cannot reopen
    t_no_reopen = reopen_diagnosis_snapshot(
        t3.snapshot, DiagnosisEvent(outcome="signature_error", matched_signature="drop_inv_x", family_id="fam4", used_hint=True)
    )
    assert t_no_reopen.snapshot.phase == "closure"


def test_diagnosis_two_probe_cap_skip_and_drill_delayed_retest():
    # 2 abstains in probe -> capped at 2 probes -> closure(open_hypothesis)
    s0 = DiagnosisSnapshot(phase="probe", hypotheses=("h1", "h2"))
    t1 = advance_diagnosis_state(s0, DiagnosisEvent(outcome="abstain", family_id="f1"))
    assert t1.snapshot.phase == "probe" and t1.snapshot.probe_count == 1
    t2 = advance_diagnosis_state(t1.snapshot, DiagnosisEvent(outcome="abstain", family_id="f2"))
    assert t2.snapshot.phase == "closure" and t2.snapshot.closure_status == "open_hypothesis"

    # Explicit skip -> closure(skipped)
    t_skip = advance_diagnosis_state(s0, DiagnosisEvent(kind="skip"))
    assert t_skip.snapshot.phase == "closure" and t_skip.snapshot.closure_status == "skipped"

    # MicroDrill failing > 1 effective drill -> closure(delayed_retest_scheduled)
    s_drill = DiagnosisSnapshot(phase="micro_drill", probe_count=2, locked_root_cause="h1", probe_families=("f1", "f2"))
    d1 = advance_diagnosis_state(s_drill, DiagnosisEvent(outcome="other_wrong", family_id="f3"))
    assert d1.snapshot.phase == "micro_drill" and d1.snapshot.drill_count == 1
    d2 = advance_diagnosis_state(d1.snapshot, DiagnosisEvent(outcome="signature_error", matched_signature="h1", family_id="f4"))
    assert d2.snapshot.phase == "closure"
    assert d2.snapshot.closure_status == "delayed_retest_scheduled"
    assert d2.schedule_delayed_retest is True


# ---------------------------------------------------------------------------
# 4. Pedagogical action post-test shrinkage ranking
# ---------------------------------------------------------------------------


def test_rank_pedagogical_actions_threshold_tiebreak_and_preference():
    actions = ["DIRECT_EXPLAIN", "SCAFFOLD_HINT", "CONTRAST_DRILL"]

    # < 5 samples: must preserve original order even if SCAFFOLD_HINT has 4/4 passes
    few_logs = (
        [PolicyOutcomeRecord("DIRECT_EXPLAIN", "other_wrong") for _ in range(4)]
        + [PolicyOutcomeRecord("SCAFFOLD_HINT", "pass") for _ in range(4)]
        + [PolicyOutcomeRecord("SCAFFOLD_HINT", "pass", skipped=True)]  # skipped ignored
        + [PolicyOutcomeRecord("SCAFFOLD_HINT", None)]  # None ignored
    )
    r_few = rank_pedagogical_actions(actions, few_logs)
    assert [x.action for x in r_few] == actions
    assert all(not x.eligible_for_tiebreak for x in r_few)

    # >= 5 comparable samples on both DIRECT_EXPLAIN (1/5 -> 3/9) and SCAFFOLD_HINT (5/5 -> 7/9) -> reorders!
    enough_logs = (
        [PolicyOutcomeRecord("DIRECT_EXPLAIN", "pass")]
        + [PolicyOutcomeRecord("DIRECT_EXPLAIN", "other_wrong") for _ in range(4)]
        + [PolicyOutcomeRecord("SCAFFOLD_HINT", "pass") for _ in range(5)]
    )
    r_enough = rank_pedagogical_actions(actions, enough_logs)
    assert [x.action for x in r_enough] == ["SCAFFOLD_HINT", "DIRECT_EXPLAIN", "CONTRAST_DRILL"]
    assert math.isclose(r_enough[0].shrunk_rate, 7.0 / 9.0, abs_tol=1e-9)
    assert math.isclose(r_enough[1].shrunk_rate, 3.0 / 9.0, abs_tol=1e-9)

    # Explicit preference immediately takes rank 0 regardless of sample count
    r_pref = rank_pedagogical_actions(actions, enough_logs, explicit_preference="CONTRAST_DRILL")
    assert r_pref[0].action == "CONTRAST_DRILL" and r_pref[0].pinned_by_preference is True


# ---------------------------------------------------------------------------
# 5. Complete-linkage non-transitive subskill clustering
# ---------------------------------------------------------------------------


def test_propose_subskill_clusters_complete_linkage_no_transitive_chain():
    c_real = {"kind": "expr_equiv", "domain": "real", "variables": ["x"]}
    c_pos = {"kind": "expr_equiv", "domain": "positive", "variables": ["x"]}

    # True non-transitive chain: A~B (>=0.88) and B~C (>=0.88), but A!~C (<0.88)
    cand_a = ClusterCandidate("sA", "transform", "w1 w2 w3 w4 w5", "c1 c2 c3 c4", "r1 r2 r3 r4", "expr_equiv", grading_contract=c_real, support_count=5)
    cand_b = ClusterCandidate("sB", "transform", "w1 w2 w3 w4 w5 w6", "c1 c2 c3 c4", "r1 r2 r3 r4", "expr_equiv", grading_contract=c_real, support_count=3)
    cand_c = ClusterCandidate("sC", "transform", "w2 w3 w4 w5 w6", "c1 c2 c3 c4", "r1 r2 r3 r4", "expr_equiv", grading_contract=c_real, support_count=2)
    # Identical text to sA but different contract domain (positive vs real) -> must NOT auto-merge
    cand_diff_dom = ClusterCandidate("sD", "transform", "w1 w2 w3 w4 w5", "c1 c2 c3 c4", "r1 r2 r3 r4", "expr_equiv", grading_contract=c_pos, support_count=1)

    proposal = propose_subskill_clusters([cand_a, cand_b, cand_c, cand_diff_dom])
    # At most 2 of {sA, sB, sC} can merge; sA and sC can NEVER end up in the same auto-merge group!
    assert len(proposal.auto_merge_groups) == 1
    grp = proposal.auto_merge_groups[0]
    assert len(grp.member_skill_ids) == 2
    assert not ({"sA", "sC"} <= set(grp.member_skill_ids))
    assert grp.min_pairwise_similarity >= 0.88
    assert "sD" not in grp.member_skill_ids
    # Different-domain sD appears in alias suggestions with contract_fingerprint_mismatch
    assert any(
        {a.skill_id_a, a.skill_id_b} == {"sA", "sD"} and a.reason_code == "contract_fingerprint_mismatch"
        for a in proposal.alias_suggestions
    )
    # Blocked pair (sA, sC) appears in alias suggestions in [0.70, 0.88)
    assert any({a.skill_id_a, a.skill_id_b} == {"sA", "sC"} for a in proposal.alias_suggestions)
