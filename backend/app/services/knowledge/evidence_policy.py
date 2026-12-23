"""Unified independence and promotion-eligibility predicates across realtime, backfill, and replay."""
from __future__ import annotations

from typing import Any

GUESS_CONFIDENCE_LEVELS = frozenset({"guessed", "eliminated"})


def is_reported_guess(value: Any) -> bool:
    return value == "guess" or value is True


def _flag_sources(data: dict | None) -> tuple[dict, ...]:
    if not isinstance(data, dict):
        return ()
    grading = data.get("grading")
    if isinstance(grading, dict):
        return (data, grading)
    return (data,)


def extract_confidence_level(data: dict | None) -> str | None:
    for src in _flag_sources(data):
        value = src.get("confidence_level")
        if value is not None:
            return value
    return None


def extract_self_reported_guess(data: dict | None) -> Any:
    for src in _flag_sources(data):
        value = src.get("self_reported_guess")
        if value is not None:
            return value
    return None


def is_guess_detail(data: dict | None) -> bool:
    for src in _flag_sources(data):
        if src.get("confidence_level") in GUESS_CONFIDENCE_LEVELS:
            return True
        if is_reported_guess(src.get("self_reported_guess")):
            return True
    return False


def is_non_independent_detail(data: dict | None) -> bool:
    for src in _flag_sources(data):
        if (
            src.get("used_hint") is True
            or src.get("used_answer") is True
            or src.get("confidence_level") in GUESS_CONFIDENCE_LEVELS
            or is_reported_guess(src.get("self_reported_guess"))
        ):
            return True
    return False


def compute_independence(
    *,
    used_hint: bool = False,
    used_answer: bool = False,
    confidence_level: str | None = None,
    self_reported_guess: Any = None,
) -> bool:
    """Strict boolean independence for real-time attempts; completely orthogonal to correctness."""
    return not (
        bool(used_hint)
        or bool(used_answer)
        or confidence_level in GUESS_CONFIDENCE_LEVELS
        or is_reported_guess(self_reported_guess)
    )


def infer_independence(data: dict | None) -> bool | None:
    """Infer independence from serialized attempt/result dicts; unknown stays None, any assist/guess is False."""
    sources = _flag_sources(data)
    if not sources:
        return None
    if is_non_independent_detail(data):
        return False
    for src in sources:
        if "independent" in src:
            return src["independent"] if type(src["independent"]) is bool else None
    for src in sources:
        if type(src.get("used_hint")) is bool and type(src.get("used_answer")) is bool:
            return not src["used_hint"] and not src["used_answer"]
    return None


def base_promotion_eligible(
    independent: bool | None,
    *,
    used_hint: bool = False,
    used_answer: bool = False,
    detail: dict | None = None,
) -> bool:
    """Base mastery-promotion eligibility before source-specific (e.g. review novelty) rules."""
    return (
        independent is True
        and not used_hint
        and not used_answer
        and not is_non_independent_detail(detail)
    )


def merge_guess_metadata(detail: dict, source: dict | None) -> dict:
    """Promote top-level guess markers from nested grading/result dicts without clobbering existing fields."""
    if not isinstance(source, dict):
        return detail
    updated = dict(detail)
    conf = extract_confidence_level(source)
    if conf is not None and updated.get("confidence_level") is None:
        updated["confidence_level"] = conf
    guess = extract_self_reported_guess(source)
    if guess is not None and updated.get("self_reported_guess") is None:
        updated["self_reported_guess"] = guess
    return updated


def reconcile_non_independent_row(row, source: dict | None = None) -> bool:
    """Ensure an existing evidence row with guess/assist signals never retains independent/promotion_eligible=True."""
    detail = row.detail or {}
    if not (is_non_independent_detail(source) or is_non_independent_detail(detail)):
        return False
    merged = merge_guess_metadata(detail, source)
    if row.independent is False and merged.get("promotion_eligible") is False and merged == detail:
        return False
    row.independent = False
    merged["promotion_eligible"] = False
    row.detail = merged
    return True


FORBIDDEN_EVIDENCE_DETAIL_KEYS = frozenset({
    "answer", "expected_answer", "standard_answer", "reference_answer",
    "private_grading_contract", "private_grading_contract_json",
    "grading_contract", "grading_contract_json", "grading_anchors",
    "error_signatures", "error_signatures_json", "private_explanation",
    "explanation", "correct_option", "expected_expr", "expected_value",
    "grading", "self_note", "correct_answer", "reference_steps", "your_answer",
})

SAFE_EVIDENCE_DETAIL_KEYS = frozenset({
    "subtype", "origin_table", "origin_id", "check_id", "session_id",
    "direct_subskill_id", "sub_skill_id", "wisdom_node_id", "family_id",
    "outcome", "matched_signature", "reason_code", "prompt_version",
    "source_ref", "quiz_id", "question_id", "original_question_id",
    "knowledge_point_id", "attempt_id", "quiz_attempt_id", "review_history_id",
    "duration_ms", "difficulty", "assisted", "self_reported_guess",
    "used_hint", "used_answer", "graded", "source", "verdict",
    "hint_level_used", "semantic_verification", "confidence_level",
    "quality", "legacy", "legacy_correct", "promotion_eligible",
})


def sanitize_evidence_detail(detail: dict | None) -> dict:
    """对证据 detail 进行严格正向白名单标量投影，彻底剥离 grading、self_note、答案与私有判分契约。"""
    if not isinstance(detail, dict):
        return {}
    out: dict = {}
    for k, v in detail.items():
        if k in SAFE_EVIDENCE_DETAIL_KEYS and k not in FORBIDDEN_EVIDENCE_DETAIL_KEYS:
            if isinstance(v, (str, int, float, bool)) or v is None:
                out[k] = v
    return out
