"""S1-A 智慧库自进化子技能纯逻辑模块（零 DB 依赖）。

保留数学语义规范化、char-bigram 倒排 Top-5 召回、加权词元 Jaccard、
严格非传递自动合并裁决与晋升准入/限流校验。
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Callable, Literal, Mapping, Sequence
import unicodedata

AUTO_MERGE_THRESHOLD = 0.88
ALIAS_CANDIDATE_THRESHOLD = 0.70
MIN_PROMOTION_SOURCES = 3
MIN_PROMOTION_FAMILIES = 2
MAX_ACTIVE_CANDIDATES_PER_NODE = 12
MAX_PROMOTIONS_PER_WEEK = 2
ARCHIVE_INACTIVE_DAYS = 30.0

SUPPORTED_CONTRACT_TYPES = frozenset({"expr_equiv", "numeric_unit", "mcq_frozen", "material_exact"})
DEFAULT_APPROVED_ALIASES: dict[str, str] = {
    "l'hopital": "洛必达法则",
    "lhopital": "洛必达法则",
    "洛必达": "洛必达法则",
    "自然对数": "ln",
    "无穷大": "∞",
    "infinity": "∞",
    "≠": "!=",
    "≥": ">=",
    "≤": "<=",
    "∀": "任意",
    "∃": "存在",
}
_SUPERSCRIPT_MAP = str.maketrans({"⁰": "^0", "¹": "^1", "²": "^2", "³": "^3", "⁴": "^4"})
_BOUND_VARS = frozenset({"x", "y", "z", "t", "u", "v", "w"})

MergeAction = Literal["auto_merge", "alias_candidate", "keep_separate"]
ReplayKind = Literal["positive", "typical_error", "valid_alternative", "abstain_boundary"]


@dataclass(frozen=True)
class SubskillDescriptor:
    skill_id: str
    operation: str
    object_desc: str = ""
    condition_desc: str = ""
    observable_output: str = ""
    grading_contract_type: str = ""
    title: str = ""
    grading_contract: Mapping[str, Any] | None = None

    def canonical_summary(self) -> str:
        return " ".join(p.strip() for p in (self.title, self.object_desc, self.condition_desc, self.observable_output) if p and p.strip())


@dataclass(frozen=True)
class MergeDecision:
    action: MergeAction
    min_similarity: float
    max_similarity: float
    member_scores: tuple[tuple[str, float], ...]
    reason_code: str


@dataclass(frozen=True)
class PromotionSource:
    source_id: str
    origin_key: str = ""
    family_id: str = ""
    locator: str = ""


@dataclass(frozen=True)
class ReplaySample:
    kind: ReplayKind
    raw_answer: str
    expected_outcome: str | tuple[str, ...]
    actual_outcome: str | None = None


@dataclass(frozen=True)
class PromotionDecision:
    eligible: bool
    should_archive: bool
    reasons: tuple[str, ...]
    unique_source_count: int
    unique_family_count: int
    replay_passed: bool


def _replace_bound_vars(text: str) -> str:
    """Alpha-rename standalone bound math variables in order of first appearance."""
    mapping: dict[str, str] = {}
    out: list[str] = []
    n = len(text)
    for i, ch in enumerate(text):
        prev = text[i - 1] if i > 0 else ""
        nxt = text[i + 1] if i + 1 < n else ""
        is_ton = ch == "t" and i >= 2 and text[i - 1].isspace() and text[i - 2].isdigit()
        if ch in _BOUND_VARS and not (prev.isalpha() or prev == "_") and not (nxt.isalpha() or nxt == "_") and not is_ton:
            out.append(mapping.setdefault(ch, f"var{len(mapping) + 1}"))
        else:
            out.append(ch)
    return "".join(out)


def normalize_skill_text(
    text: str | None,
    *,
    alias_map: Mapping[str, str] | None = None,
    normalize_vars: bool = True,
) -> str:
    """Normalize whitespace/case/aliases/vars while preserving -, ^, units, negations, quantifiers & domains."""
    if not text or not text.strip():
        return ""
    s = text.strip().translate(_SUPERSCRIPT_MAP).replace("**", "^")
    s = s.replace("−", "-").replace("–", "-").replace("—", "-")
    s = s.replace("×", "*").replace("·", "*").replace("÷", "/")
    s = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s).lower()).strip()

    merged = dict(DEFAULT_APPROVED_ALIASES)
    if alias_map:
        merged.update({k.lower().strip(): v.lower().strip() for k, v in alias_map.items() if k and v})
    for src in sorted(merged, key=len, reverse=True):
        dst = merged[src]
        if re.fullmatch(r"[a-z0-9_']+", src):
            s = re.sub(rf"(?<![a-z0-9_]){re.escape(src)}(?![a-z0-9_])", dst, s)
        else:
            s = s.replace(src, dst)

    s = re.sub(r"\s*([<>]=?|!=|=|\^|/)\s*", r"\1", s)
    s = re.sub(r"(?<=\()\s+|\s+(?=\))", "", s)
    if normalize_vars:
        s = _replace_bound_vars(s)
    return re.sub(r"\s+", " ", s).strip()


def char_bigrams(text: str | None, *, alias_map: Mapping[str, str] | None = None) -> set[str]:
    norm = normalize_skill_text(text, alias_map=alias_map).replace(" ", "")
    if not norm:
        return set()
    return {norm} if len(norm) == 1 else {norm[i : i + 2] for i in range(len(norm) - 1)}


def recall_top_k_candidates(
    query_text: str,
    candidates: Sequence[SubskillDescriptor],
    *,
    k: int = 5,
    alias_map: Mapping[str, str] | None = None,
) -> list[tuple[SubskillDescriptor, float]]:
    """Char-bigram inverted-index recall returning Top-k candidates."""
    q_grams = char_bigrams(query_text, alias_map=alias_map)
    if not q_grams or not candidates or k <= 0:
        return []
    inverted: dict[str, list[int]] = {}
    cand_grams: list[set[str]] = []
    for idx, cand in enumerate(candidates):
        grams = char_bigrams(cand.canonical_summary(), alias_map=alias_map)
        cand_grams.append(grams)
        for g in grams:
            inverted.setdefault(g, []).append(idx)

    hits: dict[int, int] = {}
    for g in q_grams:
        for idx in inverted.get(g, ()):
            hits[idx] = hits.get(idx, 0) + 1
    scored = [
        (candidates[idx], ov / (len(q_grams) + len(cand_grams[idx]) - ov))
        for idx, ov in hits.items()
    ]
    scored.sort(key=lambda pair: (-pair[1], pair[0].skill_id))
    return scored[:k]


_MATH_TOKEN_RE = re.compile(
    r"(?:-?\d+(?:\.\d+)?(?:\^[+-]?(?:\d+|∞|[a-z0-9]+))?"
    r"|[a-z0-9_]+(?:>=|<=|!=|>|<|=)-?[a-z0-9_.∞+]+"
    r"|[a-z]+/[a-z]+(?:\^\d+)?"
    r"|-?[a-z][a-z0-9_]*(?:\^[+-]?(?:\d+|∞|[a-z0-9_]+))?"
    r"|>=|<=|!=|[<>+\-*/^∞]|[\u4e00-\u9fff]+)"
)
_CJK_SEMANTIC_MARKERS = (
    "不能", "不可", "不连续", "不可导", "非负", "非零", "无穷", "无界",
    "任意", "所有", "存在", "至少", "至多", "唯一", "定义域", "不", "非", "无", "未",
)


def tokenize_skill_text(text: str | None, *, alias_map: Mapping[str, str] | None = None) -> set[str]:
    norm = normalize_skill_text(text, alias_map=alias_map)
    if not norm:
        return set()
    tokens: set[str] = set()
    for m in _MATH_TOKEN_RE.finditer(norm):
        tok = m.group(0)
        if "\u4e00" <= tok[0] <= "\u9fff":
            tokens.update({tok} if len(tok) <= 2 else {tok[i : i + 2] for i in range(len(tok) - 1)})
            for kw in _CJK_SEMANTIC_MARKERS:
                if kw in tok:
                    tokens.add(f"kw:{kw}")
        else:
            tokens.add(tok)
    return tokens


def token_jaccard(
    text_a: str | None, text_b: str | None, *, alias_map: Mapping[str, str] | None = None
) -> float:
    """Token Jaccard similarity; unknown/blank fields return 0.0."""
    tok_a = tokenize_skill_text(text_a, alias_map=alias_map)
    tok_b = tokenize_skill_text(text_b, alias_map=alias_map)
    return (len(tok_a & tok_b) / len(tok_a | tok_b)) if (tok_a and tok_b) else 0.0


def weighted_subskill_similarity(
    a: SubskillDescriptor, b: SubskillDescriptor, *, alias_map: Mapping[str, str] | None = None
) -> float:
    """s = 0.4 * J_obj + 0.3 * J_cond + 0.3 * J_resp."""
    return (
        0.4 * token_jaccard(a.object_desc, b.object_desc, alias_map=alias_map)
        + 0.3 * token_jaccard(a.condition_desc, b.condition_desc, alias_map=alias_map)
        + 0.3 * token_jaccard(a.observable_output, b.observable_output, alias_map=alias_map)
    )


_OPPOSITE_PAIRS: tuple[tuple[str, str], ...] = (
    ("连续", "不连续"), ("可导", "不可导"), ("收敛", "发散"), ("有界", "无界"),
    ("线性相关", "线性无关"), ("单调递增", "单调递减"), ("单调增", "单调减"), ("任意", "存在"), ("所有", "存在"),
)
_INDETERMINATE_FORMS = ("1^∞", "0/0", "∞/∞", "0*∞", "∞-∞", "0^0", "∞^0")
_INEQ_RE = re.compile(r"([a-z0-9_]+)(>=|<=|!=|>|<|=)(-?[a-z0-9_.∞]+)")
_UNIT_RE = re.compile(r"(?<![a-z])(m/s\^2|m/s|km/h|rad|deg|kg|cm|mm|km|pa|hz|mol)(?![a-z])")
_OPPOSITE_INEQ = {
    (">", "<"), ("<", ">"), (">=", "<="), ("<=", ">="), (">", "<="), ("<=", ">"),
    ("<", ">="), (">=", "<"), ("=", "!="), ("!=", "="), (">", "="), ("=", ">"), ("<", "="), ("=", "<"),
}


def has_condition_conflict(
    cond_a: str | None, cond_b: str | None, *, alias_map: Mapping[str, str] | None = None
) -> bool:
    """Detect semantic applicability conflicts (signs, domains, negations, quantifiers, forms, units)."""
    a = normalize_skill_text(cond_a, alias_map=alias_map)
    b = normalize_skill_text(cond_b, alias_map=alias_map)
    if not a or not b:
        return False
    for pos, neg in _OPPOSITE_PAIRS:
        if ((pos in a and neg not in a) and (neg in b)) or ((pos in b and neg not in b) and (neg in a)):
            return True
    forms_a, forms_b = {f for f in _INDETERMINATE_FORMS if f in a}, {f for f in _INDETERMINATE_FORMS if f in b}
    if forms_a and forms_b and forms_a.isdisjoint(forms_b):
        return True
    ineq_a = {(m.group(1), m.group(3)): m.group(2) for m in _INEQ_RE.finditer(a)}
    ineq_b = {(m.group(1), m.group(3)): m.group(2) for m in _INEQ_RE.finditer(b)}
    if any((ineq_a[k], ineq_b[k]) in _OPPOSITE_INEQ for k in ineq_a.keys() & ineq_b.keys()):
        return True
    units_a, units_b = set(_UNIT_RE.findall(a)), set(_UNIT_RE.findall(b))
    return bool(units_a and units_b and units_a != units_b)


def grading_contract_fingerprint(contract: Mapping[str, Any] | None) -> str:
    """Return a canonical structural fingerprint of a grading contract (kind + domain + key slots)."""
    if not isinstance(contract, Mapping):
        return ""
    kind = str(contract.get("kind") or contract.get("type") or "").strip().lower()
    if kind not in SUPPORTED_CONTRACT_TYPES:
        return ""
    if kind == "expr_equiv":
        domain = str(contract.get("domain") or "real").strip().lower()
        vars_norm = ",".join(sorted({str(v).strip() for v in (contract.get("variables") or ["x"]) if str(v).strip()}))
        lhs_norm = ",".join(sorted({str(x).strip() for x in contract.get("allowed_lhs", ()) if str(x).strip()}))
        return f"expr_equiv|domain={domain}|vars={vars_norm}|lhs={lhs_norm}"
    if kind == "numeric_unit":
        raw_u = str(contract.get("expected_unit") or contract.get("unit") or "").strip()
        unit_norm = unicodedata.normalize("NFKC", raw_u).replace("²", "^2").replace("³", "^3").replace(" ", "").lower()
        return f"numeric_unit|unit={unit_norm}"
    if kind == "mcq_frozen":
        opts = contract.get("options")
        if isinstance(opts, Mapping):
            keys = sorted({str(k).strip().upper() for k in opts if str(k).strip()})
        elif isinstance(opts, Sequence) and not isinstance(opts, (str, bytes)):
            if opts and all(isinstance(it, Mapping) for it in opts):
                keys = sorted({str(it.get("key", "")).strip().upper() for it in opts if str(it.get("key", "")).strip()})
            else:
                keys = [chr(65 + i) for i in range(len(opts))]
        else:
            keys = []
        return f"mcq_frozen|keys={','.join(keys)}"
    cs = "1" if bool(contract.get("case_sensitive", False)) else "0"
    return f"material_exact|cs={cs}"


def _descriptor_contract_fp(desc: SubskillDescriptor) -> str:
    if desc.grading_contract is not None:
        return grading_contract_fingerprint(desc.grading_contract)
    ctype = desc.grading_contract_type.strip().lower()
    if ctype in SUPPORTED_CONTRACT_TYPES:
        return grading_contract_fingerprint({"kind": ctype})
    return ""


def evaluate_merge_decision(
    incoming: SubskillDescriptor,
    cluster_members: Sequence[SubskillDescriptor],
    *,
    alias_map: Mapping[str, str] | None = None,
) -> MergeDecision:
    """Strict non-transitive merge arbiter against EVERY existing member of target cluster."""
    if not cluster_members:
        return MergeDecision("keep_separate", 0.0, 0.0, (), "empty_cluster")
    if incoming.operation and any(m.operation and m.operation != incoming.operation for m in cluster_members):
        return MergeDecision("keep_separate", 0.0, 0.0, (), "operation_mismatch")

    scores: list[tuple[str, float]] = []
    for member in cluster_members:
        if has_condition_conflict(incoming.condition_desc, member.condition_desc, alias_map=alias_map):
            return MergeDecision("keep_separate", 0.0, 0.0, tuple(scores), "condition_conflict")
        scores.append((member.skill_id, weighted_subskill_similarity(incoming, member, alias_map=alias_map)))

    min_s, max_s = min(s for _, s in scores), max(s for _, s in scores)
    inc_fp = _descriptor_contract_fp(incoming)
    contract_same = bool(inc_fp) and all(_descriptor_contract_fp(m) == inc_fp for m in cluster_members)
    if min_s >= AUTO_MERGE_THRESHOLD and contract_same:
        return MergeDecision("auto_merge", min_s, max_s, tuple(scores), "all_members_ge_0.88")
    if min_s >= ALIAS_CANDIDATE_THRESHOLD:
        reason = "contract_mismatch_alias_only" if min_s >= AUTO_MERGE_THRESHOLD else "similarity_in_alias_band"
        return MergeDecision("alias_candidate", min_s, max_s, tuple(scores), reason)
    if max_s >= AUTO_MERGE_THRESHOLD:
        return MergeDecision("keep_separate", min_s, max_s, tuple(scores), "blocked_transitive_merge")
    return MergeDecision("keep_separate", min_s, max_s, tuple(scores), "below_similarity_threshold")


def check_promotion_eligibility(
    sources: Sequence[PromotionSource],
    grading_contract: Mapping[str, Any] | None,
    replay_samples: Sequence[ReplaySample],
    *,
    active_candidates_in_node: int = 0,
    promoted_in_last_7d: int = 0,
    days_since_last_support: float = 0.0,
    grader_fn: Callable[[Mapping[str, Any], str], str] | None = None,
) -> PromotionDecision:
    """Validate promotion gates: >=3 dedup sources, >=2 families, frozen contract, 3-sample replay, caps."""
    u_sources = {(s.origin_key.strip() or s.source_id.strip()) for s in sources if (s.origin_key.strip() or s.source_id.strip())}
    u_fams = {(s.family_id.strip() or s.locator.strip()) for s in sources if (s.family_id.strip() or s.locator.strip())}
    reasons: list[str] = []
    should_archive = days_since_last_support >= ARCHIVE_INACTIVE_DAYS
    if should_archive:
        reasons.append("inactive_30d_auto_archive")
    if len(u_sources) < MIN_PROMOTION_SOURCES:
        reasons.append("insufficient_dedup_sources")
    if len(u_fams) < MIN_PROMOTION_FAMILIES:
        reasons.append("insufficient_distinct_families")
    ctype = str((grading_contract or {}).get("kind") or (grading_contract or {}).get("type") or "")
    if not (isinstance(grading_contract, Mapping) and ctype in SUPPORTED_CONTRACT_TYPES and bool(grading_contract.get("frozen", False))):
        reasons.append("missing_or_unfrozen_grading_contract")
    if active_candidates_in_node > MAX_ACTIVE_CANDIDATES_PER_NODE:
        reasons.append("node_candidate_capacity_exceeded")
    if promoted_in_last_7d >= MAX_PROMOTIONS_PER_WEEK:
        reasons.append("weekly_promotion_rate_limited")

    seen_kinds: set[str] = set()
    replay_ok = True
    for sample in replay_samples:
        actual = sample.actual_outcome
        if actual is None and grader_fn is not None and isinstance(grading_contract, Mapping):
            actual = grader_fn(grading_contract, sample.raw_answer)
        expected = (sample.expected_outcome,) if isinstance(sample.expected_outcome, str) else tuple(sample.expected_outcome)
        if actual is None or actual not in expected:
            replay_ok = False
        else:
            seen_kinds.add(sample.kind)
    replay_passed = replay_ok and "positive" in seen_kinds and "typical_error" in seen_kinds and bool(seen_kinds & {"valid_alternative", "abstain_boundary"})
    if not replay_passed:
        reasons.append("replay_triplet_failed")

    return PromotionDecision(not reasons, should_archive, tuple(reasons), len(u_sources), len(u_fams), replay_passed)
