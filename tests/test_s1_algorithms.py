"""S1-A 智慧库核心算法引擎全面单元测试（0 LLM，纯确定性）。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
import pytest

from backend.app.services.wisdom.wisdom_grader import grade_micro_check
from backend.app.services.wisdom.wisdom_policy import (
    MAX_BRIEF_BYTES, MAX_BRIEF_TOKENS, render_degraded_reply, select_pedagogical_action, serialize_tutor_brief,
)
from backend.app.services.wisdom.wisdom_scoring import (
    ProbeCandidate, QueueCandidate, SubskillEvidence, beta_cdf, compute_beta_posterior,
    compute_effective_importance, compute_queue_scores, compute_urgency_weight, determine_subskill_status,
    discriminative_pair_ratio, filter_eligible_evidences, has_unresolved_direct_error_30d,
    posterior_from_alpha_beta, retention_half_life_days, schedule_dual_queue,
    score_diagnostic_trigger, select_best_probe,
)
from backend.app.services.wisdom.wisdom_subskills_logic import (
    PromotionSource, ReplaySample, SubskillDescriptor, check_promotion_eligibility,
    evaluate_merge_decision, grading_contract_fingerprint, has_condition_conflict,
    normalize_skill_text, recall_top_k_candidates, token_jaccard, weighted_subskill_similarity,
)


# ---------------------------------------------------------------------------
# 1. wisdom_scoring: Beta CDF, numerical spec table, micro-check cap, status
# ---------------------------------------------------------------------------


def test_beta_cdf_accuracy_and_bounds():
    assert beta_cdf(0.0, 2.0, 3.0) == 0.0
    assert beta_cdf(1.0, 2.0, 3.0) == 1.0
    # Beta(1, 1) is Uniform(0, 1)
    assert math.isclose(beta_cdf(0.60, 1.0, 1.0), 0.60, rel_tol=1e-10)
    # Beta(1, 2): CDF(x) = 1 - (1 - x)^2 => CDF(0.60) = 0.84
    assert math.isclose(beta_cdf(0.60, 1.0, 2.0), 0.84, rel_tol=1e-10)
    # Beta(2, 1): CDF(x) = x^2 => CDF(0.60) = 0.36
    assert math.isclose(beta_cdf(0.60, 2.0, 1.0), 0.36, rel_tol=1e-10)
    # Symmetry: I_x(a, b) = 1 - I_{1-x}(b, a)
    assert math.isclose(beta_cdf(0.73, 4.2, 2.7), 1.0 - beta_cdf(0.27, 2.7, 4.2), rel_tol=1e-10)
    with pytest.raises(ValueError):
        beta_cdf(0.5, 0.0, 1.0)


def test_spec_numerical_table_validation():
    # Case 1: Never tested, Beta(1, 1), I_eff = 1 -> X = 1.000, not in repair queue
    p1 = compute_beta_posterior([])
    assert (p1.alpha, p1.beta) == (1.0, 1.0)
    q1 = compute_queue_scores(p1, 1.0, has_unresolved_direct_error_30d=False)
    assert q1.repair_eligible is False
    assert q1.repair_score == 0.0
    assert math.isclose(q1.exploration_score, 1.000, abs_tol=1e-6)

    # Case 2: 1 independent error of weight 1 today -> Beta(1, 2) -> D ≈ 0.840, X ≈ 0.667
    p2 = compute_beta_posterior([SubskillEvidence(is_correct=False, weight_q=1.0, age_days=0.0)])
    assert math.isclose(p2.alpha, 1.0, abs_tol=1e-9)
    assert math.isclose(p2.beta, 2.0, abs_tol=1e-9)
    q2 = compute_queue_scores(p2, 1.0, has_unresolved_direct_error_30d=True)
    assert q2.repair_eligible is True
    assert math.isclose(q2.repair_score, 0.840, abs_tol=1e-3)
    assert math.isclose(q2.exploration_score, 2.0 / 3.0, abs_tol=1e-3)

    # Case 3: p = 0.70, N = 3.219 (a+b = 5.219, a = 3.6533, b = 1.5657) -> D ≈ 0.281, X ≈ 0.405
    n_eff = 3.219
    a3 = (n_eff + 2.0) * 0.70
    b3 = (n_eff + 2.0) * 0.30
    p3 = posterior_from_alpha_beta(a3, b3)
    q3 = compute_queue_scores(p3, 1.0, has_unresolved_direct_error_30d=True)
    assert math.isclose(q3.repair_score, 0.281, abs_tol=2e-3)
    assert math.isclose(q3.exploration_score, 0.405, abs_tol=2e-3)


def test_decay_micro_weight_cap_and_effective_importance():
    # 45-day half-life check
    p_half = compute_beta_posterior([SubskillEvidence(is_correct=True, weight_q=1.0, age_days=45.0)])
    assert math.isclose(p_half.alpha, 1.5, abs_tol=1e-9)

    # Micro-check total decayed weight capped proportionally at 2.0
    # 6 micro checks of weight 0.5 each (4 correct, 2 wrong) -> raw sum 3.0 -> scaled to 2.0 (pos 4/3, neg 2/3)
    evidences = [
        SubskillEvidence(is_correct=(i < 4), weight_q=0.5, age_days=0.0, is_micro=True, family_id=f"f{i}")
        for i in range(6)
    ]
    p_cap = compute_beta_posterior(evidences, enforce_daily_micro_cap=False)
    assert p_cap.micro_weight_capped is True
    assert math.isclose(p_cap.effective_weight, 2.0, abs_tol=1e-9)
    assert math.isclose(p_cap.alpha, 1.0 + 4.0 / 3.0, abs_tol=1e-9)
    assert math.isclose(p_cap.beta, 1.0 + 2.0 / 3.0, abs_tol=1e-9)

    # Same UTC day accepts at most 2 distinct families of micro-checks
    day = datetime(2026, 11, 20, 8, 0, tzinfo=timezone.utc)
    daily_ev = [
        SubskillEvidence(True, 0.5, 0.0, is_micro=True, family_id="f1", observed_at=day),
        SubskillEvidence(True, 0.5, 0.0, is_micro=True, family_id="f1", observed_at=day + timedelta(minutes=5)),
        SubskillEvidence(True, 0.5, 0.0, is_micro=True, family_id="f2", observed_at=day + timedelta(minutes=10)),
        SubskillEvidence(True, 0.5, 0.0, is_micro=True, family_id="f3", observed_at=day + timedelta(minutes=15)),
    ]
    p_daily = compute_beta_posterior(daily_ev, enforce_daily_micro_cap=True)
    assert math.isclose(p_daily.effective_weight, 1.0, abs_tol=1e-9)

    # Effective importance I_eff = I * (1 + 0.1*M + 0.2*U) & retention half-life H = 7 * 2^min(3, k)
    u_fresh = compute_urgency_weight(0.0)
    assert u_fresh == 1.0
    assert compute_urgency_weight(1.0, is_expired=True) == 0.0
    assert math.isclose(compute_effective_importance(1.0, self_report_m=1.0, urgency_u=1.0), 1.3, abs_tol=1e-9)
    assert [retention_half_life_days(k) for k in range(5)] == [7.0, 14.0, 28.0, 56.0, 56.0]


def test_subskill_status_priority_and_micro_never_solid():
    t0 = datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)
    # 1. unobserved when only assisted/guess/zero-weight
    assert determine_subskill_status([
        SubskillEvidence(is_correct=True, weight_q=1.0, is_assisted=True, family_id="f1", observed_at=t0),
        SubskillEvidence(is_correct=True, weight_q=0.5, is_guess=True, family_id="f2", observed_at=t0),
    ]) == "unobserved"

    # 2. Single error -> fragile (not blind_spot!)
    ev_single_err = [
        SubskillEvidence(is_correct=False, weight_q=1.0, family_id="f1", error_signature="drop_inv_x", observed_at=t0),
    ]
    assert determine_subskill_status(ev_single_err) == "fragile"

    # 3. 2 errors on distinct families with same signature -> blind_spot
    ev_blind = ev_single_err + [
        SubskillEvidence(is_correct=False, weight_q=0.5, is_micro=True, family_id="f2", error_signature="drop_inv_x", observed_at=t0 + timedelta(hours=1)),
    ]
    assert determine_subskill_status(ev_blind) == "blind_spot"

    # 4. Subsequent independent pass on fresh family -> exits blind_spot to local_pass
    ev_local = ev_blind + [
        SubskillEvidence(is_correct=True, weight_q=0.5, is_micro=True, family_id="f3", observed_at=t0 + timedelta(hours=2)),
    ]
    assert determine_subskill_status(ev_local) == "local_pass"
    # Passing on a family whose solution was already shown stays fragile (not local_pass)
    assert determine_subskill_status(ev_local, solution_shown_families={"f3"}) == "fragile"

    # 5. Micro-checks alone NEVER grant solid, even across >= 24h and multiple families!
    ev_many_micro = [
        SubskillEvidence(is_correct=True, weight_q=0.5, is_micro=True, family_id=f"mf{i}", observed_at=t0 + timedelta(days=i * 2))
        for i in range(5)
    ]
    assert determine_subskill_status(ev_many_micro) == "local_pass"

    # 6. Formal passes same day (< 24h) do NOT grant solid
    ev_same_day = [
        SubskillEvidence(is_correct=True, weight_q=1.0, family_id="f1", observed_at=t0),
        SubskillEvidence(is_correct=True, weight_q=1.0, family_id="f2", observed_at=t0 + timedelta(hours=12)),
    ]
    assert determine_subskill_status(ev_same_day) == "local_pass"

    # 7. >= 2 formal passes across distinct families separated by >= 24h -> solid
    ev_solid = [
        SubskillEvidence(is_correct=True, weight_q=1.0, family_id="f1", observed_at=t0),
        SubskillEvidence(is_correct=True, weight_q=1.0, family_id="f2", observed_at=t0 + timedelta(hours=25)),
    ]
    assert determine_subskill_status(ev_solid) == "solid"
    assert has_unresolved_direct_error_30d(ev_solid) is False

    # 8. Unverified new error after solid demotes out of solid
    ev_regressed = ev_solid + [
        SubskillEvidence(is_correct=False, weight_q=1.0, family_id="f3", age_days=1.0, observed_at=t0 + timedelta(days=3)),
    ]
    assert determine_subskill_status(ev_regressed) == "fragile"
    assert has_unresolved_direct_error_30d(ev_regressed) is True


def test_dual_queue_scheduler_4_to_1_cooldown_and_backfill():
    repairs = [QueueCandidate(f"r{i}", 0.9 - 0.05 * i, "repair") for i in range(5)]
    explores = [
        QueueCandidate("e_cool", 0.99, "exploration", hours_since_last_explored=12.0),  # blocked by 24h cooldown
        QueueCandidate("e1", 0.95, "exploration", hours_since_last_explored=30.0),
        QueueCandidate("e2", 0.80, "exploration", hours_since_last_explored=None),
    ]
    picked = schedule_dual_queue(repairs, explores, limit=5)
    assert [c.skill_id for c in picked] == ["r0", "r1", "r2", "r3", "e1"]

    # Empty repair queue backfills from exploration
    backfilled = schedule_dual_queue([], explores, limit=3)
    assert [c.skill_id for c in backfilled] == ["e1", "e2"]


def test_discriminative_pair_ratio_and_probe_selection():
    hyps = ["h1", "h2", "h3", "other"]
    # All 3 pairwise disjoint -> J = 3/3 = 1.0 ('other' excluded from denominator)
    j_full = discriminative_pair_ratio(hyps, {"h1": {"s1"}, "h2": {"s2"}, "h3": {"s3"}, "other": {"s1"}})
    assert math.isclose(j_full, 1.0)
    # Unknown signature for h3 -> pairs (h1,h3) and (h2,h3) contribute 0 -> J = 1/3
    j_partial = discriminative_pair_ratio(hyps, {"h1": {"s1"}, "h2": {"s2"}, "h3": None})
    assert math.isclose(j_partial, 1.0 / 3.0)

    # Tie-break by shorter estimated_seconds
    best = select_best_probe(
        hyps,
        [
            ProbeCandidate("p_slow", {"h1": {"a"}, "h2": {"b"}, "h3": {"c"}}, estimated_seconds=90),
            ProbeCandidate("p_fast", {"h1": {"a"}, "h2": {"b"}, "h3": {"c"}}, estimated_seconds=35),
        ],
    )
    assert best is not None and best[0].probe_id == "p_fast" and math.isclose(best[1], 1.0)


def test_diagnostic_trigger_scoring_and_exclusions():
    # Enter: repeated struggle + first-person confusion + explicit scope
    r_enter = score_diagnostic_trigger("洛必达法则我学过几次了还是觉得一知半解，老是做不对")
    assert r_enter.decision == "enter"
    assert r_enter.score >= 4

    # Enter: explicit stuck button
    r_btn = score_diagnostic_trigger("这道题帮我看下", explicit_stuck=True)
    assert r_btn.decision == "enter"

    # Exclusions: pure definition, first-time exposure, third-person report, explicit refusal
    assert score_diagnostic_trigger("洛必达法则的定义是什么？").decision == "normal"
    assert "pure_definition_query" in score_diagnostic_trigger("洛必达法则是什么").excluded_by
    assert score_diagnostic_trigger("我第一次学洛必达法则，不太懂怎么用").decision == "normal"
    assert score_diagnostic_trigger("我同学学了好几次洛必达还是不会").decision == "normal"
    assert score_diagnostic_trigger("我还是不会，但不用诊断直接讲就行", explicit_stuck=True).decision == "normal"


# ---------------------------------------------------------------------------
# 2. wisdom_subskills_logic: normalization, recall, non-transitive merge, promo
# ---------------------------------------------------------------------------


def test_normalize_preserves_math_semantics():
    assert normalize_skill_text("−x²") == "-var1^2"
    assert normalize_skill_text("-t^2") == "-var1^2"
    assert normalize_skill_text("x>0") == normalize_skill_text("t > 0")
    assert normalize_skill_text("-x") != normalize_skill_text("x")
    assert "m/s^2" in normalize_skill_text("加速度单位 m/s²")
    assert "不" in normalize_skill_text("不连续函数")
    assert "任意" in normalize_skill_text("∀x>0 成立")
    # Unknown/blank fields never match
    assert token_jaccard("", "1^∞") == 0.0
    assert token_jaccard("", "") == 0.0


def test_char_bigram_recall_and_non_transitive_merge():
    s_a = SubskillDescriptor(
        "A", "transform",
        object_desc="变指数幂函数 f(x)^g(x)",
        condition_desc="1^∞ 极限条件 x>0",
        observable_output="对数等价变形 exp(g(x)ln f(x))",
        grading_contract_type="expr_equiv",
    )
    s_b = SubskillDescriptor(
        "B", "transform",
        object_desc="变指数幂函数 f(t)^g(t)",
        condition_desc="1^∞ 极限条件 t>0",
        observable_output="对数等价变形 exp(g(t)ln f(t))",
        grading_contract_type="expr_equiv",
    )
    # Identical up to bound variable renaming -> s = 1.0 -> auto_merge
    dec_same = evaluate_merge_decision(s_b, [s_a])
    assert dec_same.action == "auto_merge"
    assert dec_same.min_similarity >= 0.88

    # Condition conflict (x<0 vs x>0) blocks merge immediately
    s_conflict = SubskillDescriptor(
        "C_bad", "transform",
        object_desc="变指数幂函数 f(x)^g(x)",
        condition_desc="1^∞ 极限条件 x<0",
        observable_output="对数等价变形 exp(g(x)ln f(x))",
        grading_contract_type="expr_equiv",
    )
    assert has_condition_conflict(s_a.condition_desc, s_conflict.condition_desc) is True
    assert evaluate_merge_decision(s_conflict, [s_a]).action == "keep_separate"

    # Strict non-transitive merge: A~B (>=0.88) and B~C (>=0.88), but A!~C (<0.88) -> must NOT auto_merge!
    t_a = SubskillDescriptor("nA", "op", "w1 w2 w3 w4 w5", "c1 c2 c3 c4", "r1 r2 r3 r4", "expr_equiv")
    t_b = SubskillDescriptor("nB", "op", "w1 w2 w3 w4 w5 w6", "c1 c2 c3 c4", "r1 r2 r3 r4", "expr_equiv")
    t_c = SubskillDescriptor("nC", "op", "w2 w3 w4 w5 w6", "c1 c2 c3 c4", "r1 r2 r3 r4", "expr_equiv")
    assert weighted_subskill_similarity(t_a, t_b) >= 0.88
    assert weighted_subskill_similarity(t_b, t_c) >= 0.88
    assert weighted_subskill_similarity(t_a, t_c) < 0.88
    dec_chain = evaluate_merge_decision(t_c, [t_a, t_b])
    assert dec_chain.action == "alias_candidate"
    # And when A!~C (<0.70), keep_separate with blocked_transitive_merge
    far_a = SubskillDescriptor("farA", "op", "p1 p2 p3", "q1 q2", "r1 r2", "expr_equiv")
    near_b = SubskillDescriptor("nearB", "op", "k1 k2 k3", "m1 m2", "n1 n2", "expr_equiv")
    inc_c = SubskillDescriptor("incC", "op", "k1 k2 k3", "m1 m2", "n1 n2", "expr_equiv")
    dec_nt = evaluate_merge_decision(inc_c, [far_a, near_b])
    assert dec_nt.action == "keep_separate"
    assert dec_nt.reason_code == "blocked_transitive_merge"

    # Char-bigram Top-5 recall returns at most 5 ordered by similarity
    pool = [SubskillDescriptor(f"k{i}", "transform", f"测试对象{i}", "1^∞", "变形", "expr_equiv") for i in range(8)]
    pool.append(s_a)
    recalled = recall_top_k_candidates("变指数幂函数 1^∞ 对数等价变形", pool, k=5)
    assert len(recalled) <= 5
    assert recalled[0][0].skill_id == "A"


def test_promotion_eligibility_gates_and_rate_limits():
    contract = {"type": "expr_equiv", "frozen": True, "target": "ln(1+2x)/x", "variables": ["x"],
                "error_signatures": [{"signature": "drop_inv_x", "expr": "ln(1+2x)"}]}
    sources = [
        PromotionSource("s1", origin_key="q1", family_id="fam1"),
        PromotionSource("s2", origin_key="q1", family_id="fam1"),  # duplicate origin_key -> deduped!
        PromotionSource("s3", origin_key="q2", family_id="fam1"),
        PromotionSource("s4", origin_key="q3", family_id="fam2"),
    ]
    replays = [
        ReplaySample("positive", "ln(1+2x)/x", "pass"),
        ReplaySample("typical_error", "ln(1+2x)", ("signature_error", "other_wrong")),
        ReplaySample("valid_alternative", "(1/x)*ln(1+2x)", "pass"),
    ]
    ok = check_promotion_eligibility(
        sources,
        contract,
        replays,
        active_candidates_in_node=12,
        promoted_in_last_7d=1,
        grader_fn=lambda c, ans: grade_micro_check(c, ans).outcome,
    )
    assert ok.eligible is True
    assert ok.unique_source_count == 3
    assert ok.unique_family_count == 2

    # Weekly limit >= 2 or node capacity > 12 or 30d inactive blocks promotion
    rate_limited = check_promotion_eligibility(
        sources, contract, replays, active_candidates_in_node=13, promoted_in_last_7d=2,
        days_since_last_support=31.0, grader_fn=lambda c, ans: grade_micro_check(c, ans).outcome,
    )
    assert rate_limited.eligible is False
    assert rate_limited.should_archive is True
    assert "weekly_promotion_rate_limited" in rate_limited.reasons
    assert "node_candidate_capacity_exceeded" in rate_limited.reasons


# ---------------------------------------------------------------------------
# 3. wisdom_grader: 4 contract types, alternative solutions, safety & abstain
# ---------------------------------------------------------------------------


def test_grader_expr_equiv_alternatives_signatures_and_safety():
    contract = {
        "type": "expr_equiv",
        "target": "ln(1+2x)/x",
        "variables": ["x"],
        "error_signatures": [{"signature": "missing_inv_x", "expr": "ln(1+2x)"}],
    }
    # Canonical & algebraically equivalent alternative forms all pass
    assert grade_micro_check(contract, "ln(1+2x)/x").outcome == "pass"
    assert grade_micro_check(contract, "(1/x)*ln(1+2x)").outcome == "pass"
    assert grade_micro_check(contract, r"\frac{\ln(1+2x)}{x}").outcome == "pass"
    assert grade_micro_check(contract, "ln(2x + 1) * x^(-1)").outcome == "pass"
    # Multi-variable implicit multiplication & exp/sqrt equivalence
    assert grade_micro_check({"type": "expr_equiv", "target": "2*x*y", "variables": ["x", "y"]}, "2xy").outcome == "pass"
    assert grade_micro_check({"type": "expr_equiv", "target": "exp(2x)", "variables": ["x"]}, "e^(2x)").outcome == "pass"
    assert grade_micro_check({"type": "expr_equiv", "target": "sqrt(x+1)", "variables": ["x"]}, r"\sqrt{x+1}").outcome == "pass"

    # Specific error signature matched
    err = grade_micro_check(contract, "ln(1+2x)")
    assert err.outcome == "signature_error"
    assert err.matched_signature == "missing_inv_x"

    # Wrong expression
    assert grade_micro_check(contract, "2x/(1+x)").outcome == "other_wrong"

    # Empty, natural prose, or malicious code injection safely abstain (never eval!)
    assert grade_micro_check(contract, "   ").outcome == "abstain"
    assert grade_micro_check(contract, "我觉得先取对数").outcome == "abstain"
    assert grade_micro_check(contract, "__import__('os').system('echo pwn')").outcome == "abstain"
    assert grade_micro_check(contract, "2**(10**9)").outcome == "abstain"


def test_grader_numeric_unit_mcq_and_material_exact():
    num_contract = {
        "type": "numeric_unit",
        "expected_value": 10.0,
        "expected_unit": "m/s",
        "error_signatures": [
            {"signature": "wrong_sign", "value": -10.0, "unit": "m/s"},
            {"signature": "missing_unit", "missing_unit": True},
        ],
    }
    assert grade_micro_check(num_contract, "10 m/s").outcome == "pass"
    assert grade_micro_check(num_contract, "36 km/h").outcome == "pass"
    assert grade_micro_check({"type": "numeric_unit", "expected_value": 0.5, "expected_unit": "m"}, "1/2 m").outcome == "pass"
    assert grade_micro_check(num_contract, "10 kg").outcome == "other_wrong"
    assert grade_micro_check(num_contract, "-10 m/s").matched_signature == "wrong_sign"
    assert grade_micro_check(num_contract, "10").matched_signature == "missing_unit"
    assert grade_micro_check(num_contract, "10 blorg").outcome == "abstain"

    mcq_contract = {
        "kind": "mcq_frozen",
        "options": [
            {"key": "A", "text": "0/0"},
            {"key": "B", "text": "1^∞"},
            {"key": "C", "text": "∞-∞"},
            {"key": "D", "text": "0*∞"},
        ],
        "correct_key": "B",
        "distractor_signatures": {"A": "misread_indeterminate_form"},
    }
    assert grade_micro_check(mcq_contract, "B").outcome == "pass"
    assert grade_micro_check(mcq_contract, " b ").outcome == "pass"
    assert grade_micro_check(mcq_contract, "A").matched_signature == "misread_indeterminate_form"
    # [P1-8] Strict key matching: prose / prefix / ambiguous text must abstain
    assert grade_micro_check(mcq_contract, "选 B").outcome == "abstain"
    assert grade_micro_check(mcq_contract, "A或B").outcome == "abstain"
    assert grade_micro_check(mcq_contract, "1^∞").outcome == "abstain"
    # Fewer than 4 options, duplicate keys, or invalid correct_key must abstain
    assert grade_micro_check({"kind": "mcq_frozen", "options": ["a", "b", "c"], "correct_key": "A"}, "A").outcome == "abstain"
    assert grade_micro_check({"kind": "mcq_frozen", "options": [{"key": "A", "text": "1"}, {"key": "A", "text": "2"}, {"key": "C", "text": "3"}, {"key": "D", "text": "4"}], "correct_key": "A"}, "A").outcome == "abstain"
    assert grade_micro_check({"kind": "mcq_frozen", "options": [{"key": "A", "text": "1"}, {"key": "B", "text": "2"}, {"key": "C", "text": "3"}, {"key": "D", "text": "4"}], "correct_key": "Z"}, "A").outcome == "abstain"

    mat_contract = {
        "type": "material_exact",
        "accepted_answers": ["拉格朗日中值定理", "Lagrange中值定理"],
        "error_signatures": [{"signature": "confuse_rolle", "answers": ["罗尔定理"]}],
        "ambiguous_answers": ["中值定理"],
    }
    assert grade_micro_check(mat_contract, "lagrange中值定理。").outcome == "pass"
    assert grade_micro_check(mat_contract, "罗尔定理").matched_signature == "confuse_rolle"
    assert grade_micro_check(mat_contract, "中值定理").outcome == "abstain"


# ---------------------------------------------------------------------------
# 4. wisdom_policy: 6 actions determinism, degraded template, 8 KiB sanitizer
# ---------------------------------------------------------------------------


def test_policy_six_actions_and_exam_lock_priority():
    # 1. MICRO_VERIFY on submission
    d1 = select_pedagogical_action(student_intent="submit_micro", exam_locked=True)
    assert d1.action == "MICRO_VERIFY" and d1.allow_answer_reveal is False

    # 2. SCAFFOLD_HINT on hint request marks assisted
    d2 = select_pedagogical_action(student_intent="ask_hint")
    assert d2.action == "SCAFFOLD_HINT" and d2.mark_assisted is True

    # 3. EXAM_SPRINT_PLAN requires exam scope/deadline
    d3 = select_pedagogical_action(student_intent="exam_plan", has_exam_scope_or_deadline=True)
    assert d3.action == "EXAM_SPRINT_PLAN"

    # 4. DIAGNOSE_STEP under budget (< 2) with valid probe; degrades to DIRECT_EXPLAIN when budget == 2 or no probe
    d4 = select_pedagogical_action(diagnostic_trigger="enter", diagnosis_round=1, has_valid_probe=True)
    assert d4.action == "DIAGNOSE_STEP"
    d4_exhausted = select_pedagogical_action(diagnostic_trigger="enter", diagnosis_round=2, has_valid_probe=True)
    assert d4_exhausted.action == "DIRECT_EXPLAIN"
    d4_no_probe = select_pedagogical_action(diagnostic_trigger="enter", diagnosis_round=0, has_valid_probe=False)
    assert d4_no_probe.action == "DIRECT_EXPLAIN"

    # 5. CONTRAST_DRILL when confused pair + contrast materials exist
    d5 = select_pedagogical_action(confused_pair_identified=True, has_contrast_materials=True)
    assert d5.action == "CONTRAST_DRILL"

    # 6. DIRECT_EXPLAIN under exam_locked forbids answer reveal; verify all 6 degraded templates
    d6 = select_pedagogical_action(student_intent="direct_explain", exam_locked=True, reveal_allowed=True)
    assert d6.action == "DIRECT_EXPLAIN" and d6.allow_answer_reveal is False
    for dec in (d1, d2, d3, d4, d5, d6):
        rep = render_degraded_reply(dec, topic="洛必达法则", citations=["[doc1#p3]"])
        assert "[doc1#p3]" in rep and len(rep) <= dec.max_chars


def test_brief_serializer_8kib_budget_handle_integrity_and_privacy_strip():
    long_history = [{"role": "user", "summary": f"历史轮次{i}：" + "重复对话内容" * 40} for i in range(25)]
    cites = [
        {
            "handle": f"[DOC-{i:02d}#P{i}]",
            "doc_title": f"高数讲义第{i}章",
            "locator": f"p.{i}",
            "score": round(0.95 - 0.08 * i, 2),
            "snippet": "核心定理与推导片段" * 45,
            "answer": "SECRET_ANSWER_DO_NOT_LEAK",
        }
        for i in range(6)
    ]
    brief = serialize_tutor_brief(
        route_and_action={"action": "DIAGNOSE_STEP", "reason_code": "diagnostic_probe_step", "scope_mode": "restricted"},
        learner_summary=[
            {
                "subskill_id": "sk1",
                "label": "变指数幂对数改写",
                "status": "fragile",
                "target_action": "DIAGNOSE_STEP",
                "raw_self_report": "RAW_SELF_REPORT_SECRET",
                "user_note": "UPLOAD_NOTE_SECRET",
                "private_grading_contract": {"target": "ln(1+2x)/x"},
            }
        ],
        citations=cites,
        history=long_history,
        page_projection={"page_type": "chat", "focus_title": "半期高数复习", "correct_answer": "SECRET_42"},
    )
    assert brief.byte_size <= MAX_BRIEF_BYTES
    assert brief.estimated_tokens <= MAX_BRIEF_TOKENS
    assert brief.trimmed_history_count > 0
    # Privacy: zero private values leaked
    for secret in ("SECRET_ANSWER_DO_NOT_LEAK", "RAW_SELF_REPORT_SECRET", "UPLOAD_NOTE_SECRET", "SECRET_42", "ln(1+2x)/x"):
        assert secret not in brief.text
    assert "answer" in brief.stripped_private_keys
    assert "raw_self_report" in brief.stripped_private_keys
    # Remaining citation handles are preserved verbatim (never truncated)
    for kept in brief.payload["citations"]:
        assert kept["handle"] in brief.text
        assert kept["handle"].startswith("[DOC-") and kept["handle"].endswith("]")


# ---------------------------------------------------------------------------
# 5. Adversarial audit regressions (P0-2, P1-2, P1-3, P1-4, P1-8)
# ---------------------------------------------------------------------------


def test_audit_regressions_grader_scoring_and_contract_fingerprint():
    # [P0-2] Contract detail_safe containing secret formula/answer MUST NEVER leak through GradeResult.detail_safe
    leaky_contract = {
        "kind": "expr_equiv",
        "target": "ln(1+2*x)/x",
        "variables": ["x"],
        "error_signatures": [{
            "signature": "drop_outer_factor",
            "expr": "ln(1+2*x)",
            "detail_safe": "SECRET_FORMULA_LEAK: 正确应为 (1/x)*ln(1+2*x)",
        }],
    }
    res_leak = grade_micro_check(leaky_contract, "ln(1+2*x)")
    assert res_leak.outcome == "signature_error"
    assert res_leak.matched_signature == "drop_outer_factor"
    assert "SECRET_FORMULA_LEAK" not in res_leak.detail_safe
    assert "ln(1+2*x)" not in res_leak.detail_safe

    # [P1-3] Default real domain includes negative points: x vs abs(x) MUST be other_wrong (never pass)
    real_contract = {"kind": "expr_equiv", "target": "x", "variables": ["x"]}
    assert grade_micro_check(real_contract, "abs(x)").outcome == "other_wrong"
    # Explicit positive domain allows x == abs(x)
    pos_contract = {"kind": "expr_equiv", "domain": "positive", "target": "x", "variables": ["x"]}
    assert grade_micro_check(pos_contract, "abs(x)").outcome == "pass"
    # Insufficient valid reference points NEVER lowers min_valid_points -> must abstain
    sparse_contract = {"kind": "expr_equiv", "domain": "real", "target": "ln(x - 10)", "variables": ["x"], "min_valid_points": 3}
    assert grade_micro_check(sparse_contract, "ln(x - 10)").outcome == "abstain"
    assert grade_micro_check(sparse_contract, "ln(x - 10)").reason_code == "insufficient_valid_eval_points"
    # Unknown domain -> abstain; student undefined on valid target domain -> abstain
    assert grade_micro_check({"kind": "expr_equiv", "domain": "complex", "target": "x"}, "x").outcome == "abstain"
    assert grade_micro_check({"kind": "expr_equiv", "domain": "real", "target": "2*x"}, "ln(x)").outcome == "abstain"

    # [P1-2] Shared filter_eligible_evidences: is_guess, used_hint, used_answer, duplicate origin_key, daily 2-family cap
    day = datetime(2026, 11, 21, 9, 0, tzinfo=timezone.utc)
    raw_evs = [
        SubskillEvidence(False, 0.5, 0.0, is_micro=True, family_id="f1", error_signature="sigA", observed_at=day, origin_key="k1"),
        SubskillEvidence(False, 0.5, 0.0, is_micro=True, family_id="f2", error_signature="sigA", observed_at=day + timedelta(minutes=1), origin_key="k1"),  # dup origin_key dropped
        SubskillEvidence(True, 0.5, 0.0, is_micro=True, family_id="f2", observed_at=day + timedelta(minutes=2), is_guess=True, origin_key="k2"),  # guess dropped
        SubskillEvidence(True, 0.5, 0.0, is_micro=True, family_id="f2", observed_at=day + timedelta(minutes=3), used_hint=True, origin_key="k3"),  # used_hint dropped
        SubskillEvidence(False, 0.5, 0.0, is_micro=True, family_id="f2", error_signature="sigA", observed_at=day + timedelta(minutes=4), origin_key="k4"),  # 2nd valid family -> blind_spot
        SubskillEvidence(True, 0.5, 0.0, is_micro=True, family_id="f3", observed_at=day + timedelta(minutes=5), origin_key="k5"),  # 3rd family same UTC day -> dropped!
    ]
    elig = filter_eligible_evidences(raw_evs)
    assert [e.origin_key for e in elig] == ["k1", "k4"]
    assert determine_subskill_status(raw_evs) == "blind_spot"
    post = compute_beta_posterior(raw_evs)
    assert math.isclose(post.effective_weight, 1.0, abs_tol=1e-9)

    # [P1-4] Same expr_equiv kind with different domain must NOT auto_merge
    fp_real = grading_contract_fingerprint({"kind": "expr_equiv", "domain": "real", "variables": ["x"]})
    fp_pos = grading_contract_fingerprint({"kind": "expr_equiv", "domain": "positive", "variables": ["x"]})
    assert fp_real and fp_pos and fp_real != fp_pos
    d_real = SubskillDescriptor("sR", "transform", "幂指函数", "极限变形", "对数式", "expr_equiv", grading_contract={"kind": "expr_equiv", "domain": "real", "variables": ["x"]})
    d_pos = SubskillDescriptor("sP", "transform", "幂指函数", "极限变形", "对数式", "expr_equiv", grading_contract={"kind": "expr_equiv", "domain": "positive", "variables": ["x"]})
    dec_diff_domain = evaluate_merge_decision(d_pos, [d_real])
    assert dec_diff_domain.action == "alias_candidate"
    assert dec_diff_domain.reason_code == "contract_mismatch_alias_only"
