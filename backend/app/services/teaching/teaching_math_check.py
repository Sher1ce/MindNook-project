"""Verify fixed math answer keys before saving generated teaching questions."""

import hashlib
import json
import time

from ..agent.ai_tool_math import verify_math
from ..agent.math_problem import math_problem, needs_math_verification, normalize_answer_operand
from .teaching_parsing import normalize_options, normalize_true_false

MATH_CHECK_SECONDS = 2.0
_VERSION = 1


def verify_question(question: dict, *, deadline: float) -> dict | None:
    stem = str(question.get("stem") or "")
    if not needs_math_verification(stem):
        return None
    key = {name: question.get(name) for name in ("stem", "type", "options", "answer")}
    fingerprint = hashlib.sha256(json.dumps(key, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    cached = (question.get("meta") or {}).get("math_verification") or {}
    if (cached.get("version"), cached.get("fingerprint"), cached.get("status")) == (_VERSION, fingerprint, "verified"):
        return cached

    status = _check_answer(question, math_problem(stem), deadline)
    return {"version": _VERSION, "fingerprint": fingerprint, "status": status}


def _check_answer(question: dict, args, deadline: float) -> str:
    if args is None:
        return "unknown"
    answer = question.get("answer")
    kind = question.get("type")
    if args.operation == "equals":
        if kind != "true_false" or (verdict := normalize_true_false(answer)) is None:
            return "unknown"
        expected = verdict == "true"
    else:
        options = normalize_options(question.get("options")) if kind == "single_choice" else []
        if kind == "single_choice" and not (2 <= len(options) <= 6 and answer in {option["key"] for option in options}):
            return "unknown"
        if kind not in ("short_answer", "single_choice"):
            return "unknown"
        values = [option["text"] for option in options] or [str(answer or "")]
        try:
            args.candidates = [normalize_answer_operand(value, args.variable) for value in values]
        except ValueError:
            return "unknown"
        expected = [option["key"] == answer for option in options] or [True]

    if time.monotonic() >= deadline:
        return "timeout"
    data = verify_math(None, "", args, deadline=deadline).data
    status = data.get("verification_status", "unknown")
    if status != "verified":
        return status
    actual = data.get("result") if args.operation == "equals" else data.get("matches_candidates")
    if actual is None or isinstance(actual, list) and any(item is None for item in actual):
        return "unknown"
    return "verified" if actual == expected else "incorrect"
