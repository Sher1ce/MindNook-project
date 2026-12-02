"""S1-A 智慧库核心数学引擎（零外部依赖，纯 Python stdlib）。

衰减加权 Beta 后验、高精度不完全 Beta CDF、三队列评分、子技能状态判定、
4:1 双队列调度、零人工似然表区分度计算与轻量诊断触发评分。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import math
import re
from typing import Literal, Mapping, Sequence

DECAY_HALF_LIFE_DAYS, URGENCY_HALF_LIFE_DAYS = 45.0, 3.0
MICRO_WEIGHT_CAP, MASTERY_THRESHOLD, REPAIR_WINDOW_DAYS = 2.0, 0.60, 30.0
SOLID_GAP_SECONDS, SOLID_GAP_DAYS = 24.0 * 3600.0, 1.0
IMPORTANCE_BASE: dict[str, float] = {"general": 0.4, "objective": 0.7, "exam_focus": 1.0}

SubskillStatus = Literal["blind_spot", "solid", "local_pass", "fragile", "unobserved"]
TriggerDecision = Literal["enter", "confirm", "normal"]


@dataclass(frozen=True)
class SubskillEvidence:
    is_correct: bool
    weight_q: float
    age_days: float = 0.0
    is_micro: bool = False
    is_direct: bool = True
    is_assisted: bool = False
    is_guess: bool = False
    family_id: str = ""
    error_signature: str | None = None
    observed_at: datetime | None = None
    event_id: str = ""
    used_hint: bool = False
    used_answer: bool = False
    origin_key: str = ""


@dataclass(frozen=True)
class BetaPosterior:
    alpha: float
    beta: float
    mean: float
    variance: float
    prob_below_threshold: float
    effective_weight: float
    micro_weight_raw: float
    micro_weight_capped: bool


@dataclass(frozen=True)
class QueueScores:
    effective_importance: float
    repair_eligible: bool
    repair_score: float
    exploration_score: float
    retention_half_life_days: float


@dataclass(frozen=True)
class QueueCandidate:
    skill_id: str
    score: float
    queue: Literal["repair", "retention", "exploration"]
    hours_since_last_explored: float | None = None


@dataclass(frozen=True)
class ProbeCandidate:
    probe_id: str
    signatures: Mapping[str, Sequence[str] | set[str] | None]
    estimated_seconds: float = 60.0


@dataclass(frozen=True)
class DiagnosticTriggerResult:
    decision: TriggerDecision
    score: int
    reason_codes: tuple[str, ...]
    excluded_by: tuple[str, ...]


def _betacf(a: float, b: float, x: float) -> float:
    """Modified Lentz continued fraction for incomplete Beta I_x(a, b)."""
    eps, fpmin = 1e-14, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (fpmin if abs(d) < fpmin else d)
    h = d
    for m in range(1, 201):
        m2 = 2 * m
        for aa in (
            m * (b - m) * x / ((qam + m2) * (a + m2)),
            -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2)),
        ):
            d = 1.0 / (fpmin if abs(1.0 + aa * d) < fpmin else 1.0 + aa * d)
            c = fpmin if abs(1.0 + aa / c) < fpmin else 1.0 + aa / c
            delta = d * c
            h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def beta_cdf(x: float, a: float, b: float) -> float:
    """Regularized incomplete Beta CDF I_x(a, b) = Pr(theta < x), theta ~ Beta(a, b)."""
    if a <= 0.0 or b <= 0.0:
        raise ValueError("Beta parameters a and b must be positive")
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    val = (bt * _betacf(a, b, x) / a) if x < (a + 1.0) / (a + b + 2.0) else (1.0 - bt * _betacf(b, a, 1.0 - x) / b)
    return max(0.0, min(1.0, val))


def _is_qualifying(ev: SubskillEvidence) -> bool:
    return (
        ev.is_direct
        and not ev.is_assisted
        and not ev.used_hint
        and not ev.used_answer
        and not ev.is_guess
        and ev.weight_q > 0.0
    )


def _chronological_sort(events: Sequence[SubskillEvidence]) -> list[SubskillEvidence]:
    indexed = list(enumerate(events))
    if all(ev.observed_at is not None for _, ev in indexed):
        indexed.sort(key=lambda pair: (pair[1].observed_at, pair[0]))
    else:
        indexed.sort(key=lambda pair: (-pair[1].age_days, pair[0]))
    return [ev for _, ev in indexed]


def filter_eligible_evidences(
    evidences: Sequence[SubskillEvidence],
    *,
    enforce_daily_micro_cap: bool = True,
) -> list[SubskillEvidence]:
    """Shared eligibility filter for Beta posterior and status machine.

    Drops non-direct/assisted/used_hint/used_answer/is_guess/zero-weight records,
    deduplicates non-empty origin_key, and enforces <= 2 micro-check families per UTC day.
    """
    ordered = _chronological_sort([ev for ev in evidences if _is_qualifying(ev)])
    accepted: list[SubskillEvidence] = []
    seen_origins: set[str] = set()
    daily_families: dict[tuple[int, int, int], list[str]] = {}
    for ev in ordered:
        origin = (ev.origin_key or "").strip()
        if origin:
            if origin in seen_origins:
                continue
            seen_origins.add(origin)
        if enforce_daily_micro_cap and ev.is_micro and ev.observed_at is not None and ev.family_id:
            fams = daily_families.setdefault((ev.observed_at.year, ev.observed_at.month, ev.observed_at.day), [])
            if ev.family_id in fams or len(fams) >= 2:
                continue
            fams.append(ev.family_id)
        accepted.append(ev)
    return accepted


def posterior_from_alpha_beta(
    alpha: float,
    beta: float,
    *,
    threshold: float = MASTERY_THRESHOLD,
    micro_weight_raw: float = 0.0,
    micro_weight_capped: bool = False,
) -> BetaPosterior:
    """Construct BetaPosterior directly from (alpha, beta)."""
    if alpha <= 0.0 or beta <= 0.0:
        raise ValueError("alpha and beta must be positive")
    total = alpha + beta
    return BetaPosterior(
        alpha, beta, alpha / total, (alpha * beta) / ((total * total) * (total + 1.0)),
        beta_cdf(threshold, alpha, beta), max(0.0, total - 2.0), micro_weight_raw, micro_weight_capped,
    )


def compute_beta_posterior(
    evidences: Sequence[SubskillEvidence],
    *,
    threshold: float = MASTERY_THRESHOLD,
    half_life_days: float = DECAY_HALF_LIFE_DAYS,
    micro_weight_cap: float = MICRO_WEIGHT_CAP,
    enforce_daily_micro_cap: bool = True,
) -> BetaPosterior:
    """Compute decayed-weighted Beta(a, b) posterior with proportional micro-check cap."""
    qualifying = filter_eligible_evidences(evidences, enforce_daily_micro_cap=enforce_daily_micro_cap)
    w_formal: list[tuple[float, bool]] = []
    w_micro: list[tuple[float, bool]] = []
    for ev in qualifying:
        w = float(ev.weight_q) * (2.0 ** (-max(0.0, float(ev.age_days)) / half_life_days))
        (w_micro if ev.is_micro else w_formal).append((w, ev.is_correct))
    micro_raw = sum(w for w, _ in w_micro)
    capped = micro_raw > micro_weight_cap
    scale = (micro_weight_cap / micro_raw) if capped else 1.0
    pos = sum(w for w, ok in w_formal if ok) + sum(w * scale for w, ok in w_micro if ok)
    neg = sum(w for w, ok in w_formal if not ok) + sum(w * scale for w, ok in w_micro if not ok)
    return posterior_from_alpha_beta(1.0 + pos, 1.0 + neg, threshold=threshold, micro_weight_raw=micro_raw, micro_weight_capped=capped)


def compute_urgency_weight(age_days: float, *, is_expired: bool = False) -> float:
    return 0.0 if is_expired else 2.0 ** (-max(0.0, float(age_days)) / URGENCY_HALF_LIFE_DAYS)


def compute_effective_importance(base_importance: float, *, self_report_m: float = 0.0, urgency_u: float = 0.0) -> float:
    return float(base_importance) * (1.0 + 0.1 * max(0.0, min(1.0, float(self_report_m))) + 0.2 * max(0.0, min(1.0, float(urgency_u))))


def retention_half_life_days(consecutive_cross_day_passes: int) -> float:
    return 7.0 * (2.0 ** min(3, max(0, int(consecutive_cross_day_passes))))


def compute_queue_scores(
    posterior: BetaPosterior,
    effective_importance: float,
    *,
    has_unresolved_direct_error_30d: bool,
    consecutive_cross_day_passes: int = 0,
) -> QueueScores:
    i_eff = max(0.0, float(effective_importance))
    return QueueScores(
        i_eff,
        has_unresolved_direct_error_30d,
        (i_eff * posterior.prob_below_threshold) if has_unresolved_direct_error_30d else 0.0,
        12.0 * i_eff * posterior.variance,
        retention_half_life_days(consecutive_cross_day_passes),
    )


def _time_gap_ge_24h(earlier: SubskillEvidence, later: SubskillEvidence) -> bool:
    if earlier.observed_at is not None and later.observed_at is not None:
        return abs((later.observed_at - earlier.observed_at).total_seconds()) >= SOLID_GAP_SECONDS
    return abs(float(earlier.age_days) - float(later.age_days)) >= SOLID_GAP_DAYS


def determine_subskill_status(
    evidences: Sequence[SubskillEvidence],
    *,
    solution_shown_families: Sequence[str] | set[str] = (),
    enforce_daily_micro_cap: bool = True,
) -> SubskillStatus:
    """Strict priority: blind_spot -> solid -> local_pass -> fragile -> unobserved."""
    ordered = filter_eligible_evidences(evidences, enforce_daily_micro_cap=enforce_daily_micro_cap)
    if not ordered:
        return "unobserved"

    last_pass_idx = max((i for i, ev in enumerate(ordered) if ev.is_correct), default=-1)
    attr_tail = [ev for ev in ordered[last_pass_idx + 1 :] if ev.weight_q >= 0.5]
    if len(attr_tail) >= 2:
        a, b = attr_tail[-2], attr_tail[-1]
        if (not a.is_correct and not b.is_correct and a.error_signature
                and a.error_signature == b.error_signature and a.family_id and b.family_id and a.family_id != b.family_id):
            return "blind_spot"

    formal_idxs = [i for i, ev in enumerate(ordered) if ev.is_correct and not ev.is_micro and ev.weight_q >= 1.0 and ev.family_id]
    if len(formal_idxs) >= 2 and not any(not ev.is_correct for ev in ordered[formal_idxs[-1] + 1 :]):
        for i, idx1 in enumerate(formal_idxs):
            for idx2 in formal_idxs[i + 1 :]:
                if ordered[idx1].family_id != ordered[idx2].family_id and _time_gap_ge_24h(ordered[idx1], ordered[idx2]):
                    return "solid"

    shown = set(solution_shown_families) | {
        ev.family_id for ev in evidences if (ev.is_assisted or ev.used_hint or ev.used_answer) and ev.family_id
    }
    latest = ordered[-1]
    if latest.is_correct and latest.weight_q >= 0.5 and (not latest.family_id or latest.family_id not in shown):
        return "local_pass"
    return "fragile"


def has_unresolved_direct_error_30d(
    evidences: Sequence[SubskillEvidence],
    *,
    window_days: float = REPAIR_WINDOW_DAYS,
    enforce_daily_micro_cap: bool = True,
) -> bool:
    eligible = filter_eligible_evidences(evidences, enforce_daily_micro_cap=enforce_daily_micro_cap)
    if determine_subskill_status(evidences, enforce_daily_micro_cap=enforce_daily_micro_cap) == "solid":
        return False
    return any(not ev.is_correct and float(ev.age_days) <= window_days for ev in eligible)


def schedule_dual_queue(
    repair_items: Sequence[QueueCandidate],
    exploration_items: Sequence[QueueCandidate],
    *,
    limit: int = 5,
    explore_cooldown_hours: float = 24.0,
    repair_ratio: int = 4,
    explore_ratio: int = 1,
) -> list[QueueCandidate]:
    """4:1 repair (incl. due retention) : exploration scheduler with 24h cooldown & empty-queue backfill."""
    if limit <= 0:
        return []
    rep = sorted(repair_items, key=lambda it: (-it.score, it.skill_id))
    exp = sorted(
        (it for it in exploration_items if it.hours_since_last_explored is None or it.hours_since_last_explored >= explore_cooldown_hours),
        key=lambda it: (-it.score, it.skill_id),
    )
    selected: list[QueueCandidate] = []
    seen: set[str] = set()
    r_idx, e_idx = 0, 0

    def _pop(pool: list[QueueCandidate], idx: int) -> tuple[QueueCandidate | None, int]:
        while idx < len(pool):
            cand = pool[idx]
            idx += 1
            if cand.skill_id not in seen:
                seen.add(cand.skill_id)
                return cand, idx
        return None, idx

    cycle = ["repair"] * max(1, repair_ratio) + ["exploration"] * max(1, explore_ratio)
    step = 0
    while len(selected) < limit:
        want = cycle[step % len(cycle)]
        step += 1
        if want == "repair":
            cand, r_idx = _pop(rep, r_idx)
            if cand is None:
                cand, e_idx = _pop(exp, e_idx)
        else:
            cand, e_idx = _pop(exp, e_idx)
            if cand is None:
                cand, r_idx = _pop(rep, r_idx)
        if cand is None:
            break
        selected.append(cand)
    return selected


def discriminative_pair_ratio(
    hypotheses: Sequence[str], signatures: Mapping[str, Sequence[str] | set[str] | None]
) -> float:
    """Compute J(t) = sum_{h<k} 1[S_h(t) cap S_k(t) == empty] / C(|H|, 2), excluding 'other'."""
    filtered = [h for h in dict.fromkeys(hypotheses) if h and h.strip().lower() != "other"]
    n = len(filtered)
    if n < 2:
        return 0.0
    separable = 0
    for i in range(n):
        set_i = set(signatures.get(filtered[i]) or ())
        if not set_i:
            continue
        for j in range(i + 1, n):
            set_j = set(signatures.get(filtered[j]) or ())
            if set_j and set_i.isdisjoint(set_j):
                separable += 1
    return separable / (n * (n - 1) // 2)


def select_best_probe(
    hypotheses: Sequence[str], candidates: Sequence[ProbeCandidate]
) -> tuple[ProbeCandidate, float] | None:
    """Pick candidate maximizing J(t), breaking ties by shorter estimated_seconds."""
    if not candidates:
        return None
    scored = [(c, discriminative_pair_ratio(hypotheses, c.signatures)) for c in candidates]
    scored.sort(key=lambda pair: (-pair[1], pair[0].estimated_seconds, pair[0].probe_id))
    return scored[0]


_REFUSE_RE = re.compile(r"(不用诊断|不要诊断|别诊断|不需要诊断|跳过诊断|别测我|不要出题|不用测)")
_THIRD_PERSON_RE = re.compile(r"(我同学|我室友|我朋友|朋友问|别人说|帮我朋友|他总是|她总是|他老是|她老是|他一知半解|她一知半解)")
_FIRST_TIME_RE = re.compile(r"(第一次学|第一次接触|刚接触|还没学过|从未学过|零基础|初次接触|刚开始学|刚预习)")
_PURE_DEF_RE = re.compile(r"(是什么|的定义|什么意思|怎么定义|公式是什么|概念是什么|讲一下定义|介绍一下)")
_EXPLICIT_DIAG_RE = re.compile(r"(还是不会|帮我诊断|诊断一下|帮我查漏|找一下卡点|卡在哪|哪里卡住|帮我定位)")
_FIRST_PERSON_CONFUSION_RE = re.compile(
    r"(我.{0,10}(一知半解|搞不懂|没搞明白|还是不懂|分不清|做不对|卡住|不理解|搞不清|老是错|总是错)|(一知半解|搞不懂|分不清|卡住了|没搞明白))"
)
_REPEATED_RE = re.compile(r"(学过几次|看了好几遍|学了好几次|刷了好几|复习了好几|反复|每次都|总是|老是|依然|还是不懂|还是不会|仍一知半解|仍不懂)")
_RECENT_MISS_RE = re.compile(r"(刚做错|又做错|蒙对|蒙的|猜的|刚错|错了一道)")
_SCOPE_RE = re.compile(r"(洛必达|泰勒|积分|导数|极限|级数|矩阵|特征值|概率|微积分|线代|高数|物理|计组|第[一二三四五六七八九十\d]+章|半期|期中|期末|无穷小|换元)")


def score_diagnostic_trigger(
    text: str,
    *,
    explicit_stuck: bool = False,
    has_recent_miss: bool = False,
    has_explicit_scope: bool = False,
) -> DiagnosticTriggerResult:
    """Lightweight rule scorer for entering/confirming diagnostic mode with exclusion guards."""
    cleaned = (text or "").strip()
    exclusions: list[str] = []
    if _REFUSE_RE.search(cleaned):
        exclusions.append("refused_diagnosis")
    if not explicit_stuck:
        if _THIRD_PERSON_RE.search(cleaned) and not re.search(r"(我自己|我也)", cleaned):
            exclusions.append("third_person_report")
        if _FIRST_TIME_RE.search(cleaned):
            exclusions.append("first_time_exposure")

    score, reasons, has_core = 0, [], False
    if explicit_stuck or _EXPLICIT_DIAG_RE.search(cleaned):
        score, has_core = score + 4, True
        reasons.append("explicit_stuck_or_seek_diagnosis")
    if _FIRST_PERSON_CONFUSION_RE.search(cleaned):
        score, has_core = score + 2, True
        reasons.append("first_person_confusion")
    if _REPEATED_RE.search(cleaned):
        score, has_core = score + 2, True
        reasons.append("repeated_struggle")
    if has_recent_miss or _RECENT_MISS_RE.search(cleaned):
        score += 1
        reasons.append("recent_miss_or_guess")
    if has_explicit_scope or _SCOPE_RE.search(cleaned):
        score += 1
        reasons.append("explicit_scope")
    if not explicit_stuck and _PURE_DEF_RE.search(cleaned) and not has_core:
        exclusions.append("pure_definition_query")

    if exclusions:
        return DiagnosticTriggerResult("normal", score, tuple(reasons), tuple(exclusions))
    if score >= 4 and has_core:
        return DiagnosticTriggerResult("enter", score, tuple(reasons), ())
    if score >= 2 and has_core:
        return DiagnosticTriggerResult("confirm", score, tuple(reasons), ())
    return DiagnosticTriggerResult("normal", score, tuple(reasons), ())
