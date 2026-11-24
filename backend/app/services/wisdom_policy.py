"""S1-A 智慧库确定性教学动作策略与 8 KiB 教学简报序列化器（纯函数，0 次 LLM）。"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from typing import Any, Literal, Mapping, Sequence

PedagogicalAction = Literal[
    "DIRECT_EXPLAIN",
    "EXAM_SPRINT_PLAN",
    "SCAFFOLD_HINT",
    "MICRO_VERIFY",
    "CONTRAST_DRILL",
    "DIAGNOSE_STEP",
]
StudentIntent = Literal["auto", "submit_micro", "ask_hint", "skip", "direct_explain", "exam_plan"]
SubskillStatus = Literal["blind_spot", "solid", "local_pass", "fragile", "unobserved"]
TriggerState = Literal["enter", "confirm", "normal"]

MAX_BRIEF_TOKENS = 1800
MAX_BRIEF_BYTES = 8192
MAX_DIAGNOSIS_ROUNDS = 2

ACTION_SPECS: dict[PedagogicalAction, tuple[tuple[str, ...], int]] = {
    "DIRECT_EXPLAIN": (
        ("core_intuition_and_conditions", "question_type_taxonomy", "worked_example_aligned", "pitfall_counterexample", "citations"),
        1800,
    ),
    "EXAM_SPRINT_PLAN": (("plan_steps_max_3", "first_action", "citations"), 480),
    "SCAFFOLD_HINT": (("single_scaffold_hint", "next_step_prompt", "citations"), 320),
    "MICRO_VERIFY": (("local_grade_feedback", "next_transfer_prompt", "citations"), 360),
    "CONTRAST_DRILL": (("two_minimal_cases", "single_contrast_question", "citations"), 380),
    "DIAGNOSE_STEP": (("neutral_single_step_probe", "response_instruction", "citations"), 340),
}

FORBIDDEN_PRIVATE_KEYS: frozenset[str] = frozenset({
    "answer", "answers", "answer_key", "correct_answer", "standard_answer", "solution",
    "private_explanation", "private_grading_contract", "private_grading_contract_json",
    "grading_contract", "grading_contract_json", "expected_expr", "expected_value",
    "target", "targets", "correct_option", "accepted_answers", "distractor_signatures",
    "raw_self_report", "self_report_text", "self_report_raw", "user_note", "user_note_raw",
    "upload_note", "upload_note_raw", "internal_comment", "internal_notes",
    "kp_analysis", "rubric", "grading_anchors", "scoring_anchors",
})


@dataclass(frozen=True)
class PolicyDecision:
    action: PedagogicalAction
    allowed_slots: tuple[str, ...]
    max_chars: int
    reason_code: str
    mark_assisted: bool = False
    allow_answer_reveal: bool = False
    degraded: bool = False


@dataclass(frozen=True)
class SerializedBrief:
    text: str
    payload: dict[str, Any]
    byte_size: int
    estimated_tokens: int
    trimmed_history_count: int
    trimmed_citation_count: int
    stripped_private_keys: tuple[str, ...]


def _make_decision(
    action: PedagogicalAction,
    reason_code: str,
    *,
    allow_answer_reveal: bool,
    mark_assisted: bool = False,
    degraded: bool = False,
) -> PolicyDecision:
    slots, max_chars = ACTION_SPECS[action]
    if allow_answer_reveal and action == "DIRECT_EXPLAIN":
        slots = (*slots, "worked_solution_optional")
    return PolicyDecision(action, slots, max_chars, reason_code, mark_assisted, allow_answer_reveal, degraded)


def select_pedagogical_action(
    *,
    exam_locked: bool = False,
    reveal_allowed: bool = True,
    student_intent: StudentIntent = "auto",
    diagnostic_trigger: TriggerState = "normal",
    diagnosis_round: int = 0,
    diagnosis_active: bool = False,
    has_valid_probe: bool = False,
    has_pending_micro_submission: bool = False,
    needs_post_help_verify: bool = False,
    confused_pair_identified: bool = False,
    has_contrast_materials: bool = False,
    has_exam_scope_or_deadline: bool = False,
    subskill_status: SubskillStatus = "unobserved",
    willing_to_continue: bool = True,
    degraded: bool = False,
) -> PolicyDecision:
    """Deterministically issue the single primary pedagogical action by strict priority."""
    allow_reveal = (not exam_locked) and reveal_allowed

    # 1 & 2. Exam lock / reveal permission + explicit student intent
    if student_intent == "submit_micro" or has_pending_micro_submission:
        return _make_decision("MICRO_VERIFY", "micro_submission_feedback", allow_answer_reveal=allow_reveal, degraded=degraded)
    if student_intent == "ask_hint":
        return _make_decision("SCAFFOLD_HINT", "student_requested_hint", allow_answer_reveal=False, mark_assisted=True, degraded=degraded)
    if student_intent == "skip":
        return _make_decision("DIRECT_EXPLAIN", "student_skipped_diagnosis", allow_answer_reveal=allow_reveal, degraded=degraded)
    if student_intent == "direct_explain":
        return _make_decision("DIRECT_EXPLAIN", "student_requested_explain", allow_answer_reveal=allow_reveal, degraded=degraded)
    if student_intent == "exam_plan":
        if has_exam_scope_or_deadline:
            return _make_decision("EXAM_SPRINT_PLAN", "student_requested_exam_plan", allow_answer_reveal=allow_reveal, degraded=degraded)
        return _make_decision("DIRECT_EXPLAIN", "exam_plan_missing_scope", allow_answer_reveal=allow_reveal, degraded=degraded)

    # 3. Diagnostic trigger & state machine budget (< 2 rounds)
    if diagnostic_trigger == "enter" or diagnosis_active:
        if diagnosis_round >= MAX_DIAGNOSIS_ROUNDS:
            return _make_decision("DIRECT_EXPLAIN", "diagnosis_budget_exhausted", allow_answer_reveal=allow_reveal, degraded=degraded)
        if confused_pair_identified and has_contrast_materials:
            return _make_decision("CONTRAST_DRILL", "diagnostic_contrast_pair", allow_answer_reveal=False, degraded=degraded)
        if has_valid_probe:
            return _make_decision("DIAGNOSE_STEP", "diagnostic_probe_step", allow_answer_reveal=False, degraded=degraded)
        return _make_decision("DIRECT_EXPLAIN", "no_valid_probe_degraded", allow_answer_reveal=allow_reveal, degraded=degraded)
    if diagnostic_trigger == "confirm":
        return _make_decision("DIRECT_EXPLAIN", "diagnostic_confirm_needed", allow_answer_reveal=allow_reveal, degraded=degraded)

    # 4. Node & subskill status
    if needs_post_help_verify:
        return _make_decision("MICRO_VERIFY", "post_help_transfer_verify", allow_answer_reveal=False, degraded=degraded)
    if confused_pair_identified and has_contrast_materials:
        return _make_decision("CONTRAST_DRILL", "contrast_pair_identified", allow_answer_reveal=False, degraded=degraded)
    if subskill_status == "blind_spot":
        if has_valid_probe and diagnosis_round < MAX_DIAGNOSIS_ROUNDS:
            return _make_decision("DIAGNOSE_STEP", "blind_spot_probe", allow_answer_reveal=False, degraded=degraded)
        if willing_to_continue:
            return _make_decision("SCAFFOLD_HINT", "blind_spot_scaffold", allow_answer_reveal=False, mark_assisted=True, degraded=degraded)
        return _make_decision("DIRECT_EXPLAIN", "blind_spot_direct_explain", allow_answer_reveal=allow_reveal, degraded=degraded)
    if subskill_status == "fragile" and willing_to_continue:
        return _make_decision("SCAFFOLD_HINT", "fragile_scaffold", allow_answer_reveal=False, mark_assisted=True, degraded=degraded)
    if subskill_status == "local_pass" and has_valid_probe:
        return _make_decision("MICRO_VERIFY", "local_pass_transfer_verify", allow_answer_reveal=False, degraded=degraded)
    return _make_decision("DIRECT_EXPLAIN", "default_direct_explain", allow_answer_reveal=allow_reveal, degraded=degraded)


def render_degraded_reply(
    decision: PolicyDecision,
    *,
    topic: str = "",
    hint: str = "",
    prompt_question: str = "",
    feedback: str = "",
    contrast_cases: tuple[str, str] | None = None,
    plan_steps: Sequence[str] = (),
    citations: Sequence[str] = (),
) -> str:
    """Deterministic fallback teaching template when LLM is unavailable or invalid."""
    focus = topic.strip() or "当前知识点"
    cite_suffix = f"（参考：{'、'.join(c for c in citations if c)}）" if citations else ""

    if decision.action == "DIRECT_EXPLAIN":
        guard = "" if decision.allow_answer_reveal else "（当前处于防泄题保护，不直接给出原题答案。）"
        body = f"【聚焦拆解·{focus}】先抓住关键变形条件，再按标准步骤推进。{guard}"
    elif decision.action == "EXAM_SPRINT_PLAN":
        steps = list(plan_steps)[:3] or [
            f"先复盘 {focus} 的高频错因与判定条件",
            "完成 1 道未见同类短题校验薄弱步",
            "次日跨题族复测巩固迁移",
        ]
        body = f"【备考冲刺清单·{focus}】当前唯一第 1 步：{steps[0]}。\n" + "\n".join(f"{i + 1}. {s}" for i, s in enumerate(steps))
    elif decision.action == "SCAFFOLD_HINT":
        clue = hint.strip() or f"先检查 {focus} 的触发条件与形式是否满足。"
        body = f"【关键提示·{focus}】{clue} 请根据该提示写出下一步，也可随时选择跳过。"
    elif decision.action == "MICRO_VERIFY":
        fb = feedback.strip() or "已记录本次微检验结果。"
        nxt = f" 下一步检验：{prompt_question.strip()}" if prompt_question.strip() else ""
        body = f"【微检验反馈·{focus}】{fb}{nxt}"
    elif decision.action == "CONTRAST_DRILL":
        c1, c2 = contrast_cases or ("情境 A：满足核心前提条件", "情境 B：仅改变 1 个关键前提条件")
        body = f"【对照辨析·{focus}】\n- {c1}\n- {c2}\n请先判断两者在第一步处理上有何区别。"
    else:
        q = prompt_question.strip() or f"请用你习惯的任意等价方法，写出 {focus} 的关键第一步。"
        body = f"【单步定位·{focus}】{q}（支持任意合法等价写法，也可跳过直接看讲解。）"

    if cite_suffix and len(body) + len(cite_suffix) <= decision.max_chars:
        return body + cite_suffix
    if len(body) > decision.max_chars:
        cut = max(16, decision.max_chars - (len(cite_suffix) + 1 if cite_suffix else 1))
        return body[:cut].rstrip() + "…" + cite_suffix
    return body


def estimate_tokens(text: str) -> int:
    """Conservative token estimator: 1 token per CJK char, ~1 token per 3 non-CJK chars."""
    if not text:
        return 0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f")
    return cjk + math.ceil((len(text) - cjk) / 3.0)


def _strip_private(obj: Any, stripped: list[str]) -> Any:
    if isinstance(obj, Mapping):
        clean: dict[str, Any] = {}
        for k, v in obj.items():
            ks = str(k)
            if ks.lower() in FORBIDDEN_PRIVATE_KEYS:
                stripped.append(ks)
            else:
                clean[ks] = _strip_private(v, stripped)
        return clean
    if isinstance(obj, (list, tuple)):
        return [_strip_private(item, stripped) for item in obj]
    return obj


def _project_dict(raw: Mapping[str, Any] | None, allowed: tuple[str, ...], stripped: list[str]) -> dict[str, Any]:
    if not raw:
        return {}
    clean = _strip_private(raw, stripped)
    return {k: clean[k] for k in allowed if k in clean}


def _dump_brief(payload: Mapping[str, Any]) -> tuple[str, int, int]:
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return text, len(text.encode("utf-8")), estimate_tokens(text)


def _fits(bsize: int, toks: int, max_bytes: int, max_tokens: int) -> bool:
    return bsize <= max_bytes and toks <= max_tokens


def serialize_tutor_brief(
    *,
    route_and_action: Mapping[str, Any],
    learner_summary: Sequence[Mapping[str, Any]] = (),
    learner_preferences: Sequence[Mapping[str, Any]] = (),
    citations: Sequence[Mapping[str, Any]] = (),
    history: Sequence[Mapping[str, Any]] = (),
    page_projection: Mapping[str, Any] | None = None,
    max_tokens: int = MAX_BRIEF_TOKENS,
    max_bytes: int = MAX_BRIEF_BYTES,
) -> SerializedBrief:
    """Serialize sanitized tutor brief within <=1800 tokens and <=8192 UTF-8 bytes.

    Trimming order: oldest history -> lowest-score citations -> snippet/page text -> learner tail.
    Citation handles & locators are NEVER truncated; private fields are always stripped.
    """
    stripped: list[str] = []
    cite_list: list[dict[str, Any]] = []
    for item in citations:
        proj = _project_dict(item, ("handle", "doc_title", "locator", "score", "snippet", "is_general"), stripped)
        if "handle" in proj:
            proj["handle"] = str(proj["handle"])
            proj["score"] = float(proj.get("score", 0.0))
            cite_list.append(proj)
    cite_list.sort(key=lambda c: (-float(c["score"]), str(c["handle"])))

    payload: dict[str, Any] = {
        "route_and_action": _project_dict(
            route_and_action,
            ("action", "reason_code", "allowed_slots", "max_chars", "scope_mode", "allow_answer_reveal", "stage", "subject_title"),
            stripped,
        ),
        "learner_summary": [
            p for p in (
                _project_dict(it, ("subskill_id", "label", "status", "target_action", "priority_queue", "note"), stripped)
                for it in learner_summary
            ) if p
        ],
        "citations": cite_list,
        "history": [
            p for p in (_project_dict(it, ("role", "summary"), stripped) for it in history) if p
        ],
        "page_projection": _project_dict(
            page_projection, ("page_type", "focus_title", "active_check_id", "public_prompt", "is_exam_mode", "related_links"), stripped
        ),
    }
    preferences = [_project_dict(item, ("title", "summary"), stripped) for item in learner_preferences]
    if any(preferences):
        payload["learner_preferences"] = [item for item in preferences if item]

    trimmed_history = trimmed_citations = 0
    text, bsize, toks = _dump_brief(payload)

    while not _fits(bsize, toks, max_bytes, max_tokens) and payload["history"]:
        payload["history"].pop(0)
        trimmed_history += 1
        text, bsize, toks = _dump_brief(payload)

    while not _fits(bsize, toks, max_bytes, max_tokens) and len(payload["citations"]) > 1:
        payload["citations"].pop()
        trimmed_citations += 1
        text, bsize, toks = _dump_brief(payload)

    if not _fits(bsize, toks, max_bytes, max_tokens) and payload["citations"]:
        top = payload["citations"][0]
        snip = str(top.get("snippet", ""))
        while snip and not _fits(bsize, toks, max_bytes, max_tokens):
            snip = snip[: len(snip) // 2]
            top["snippet"] = snip
            text, bsize, toks = _dump_brief(payload)
        if not _fits(bsize, toks, max_bytes, max_tokens):
            payload["citations"].pop()
            trimmed_citations += 1
            text, bsize, toks = _dump_brief(payload)

    if not _fits(bsize, toks, max_bytes, max_tokens) and payload["page_projection"]:
        for key in ("public_prompt", "focus_title"):
            val = str(payload["page_projection"].get(key, ""))
            while val and not _fits(bsize, toks, max_bytes, max_tokens):
                val = val[: len(val) // 2]
                payload["page_projection"][key] = val
                text, bsize, toks = _dump_brief(payload)

    while not _fits(bsize, toks, max_bytes, max_tokens) and payload["learner_summary"]:
        payload["learner_summary"].pop()
        text, bsize, toks = _dump_brief(payload)
    while not _fits(bsize, toks, max_bytes, max_tokens) and payload.get("learner_preferences"):
        payload["learner_preferences"].pop()
        if not payload["learner_preferences"]:
            del payload["learner_preferences"]
        text, bsize, toks = _dump_brief(payload)

    return SerializedBrief(text, payload, bsize, toks, trimmed_history, trimmed_citations, tuple(dict.fromkeys(stripped)))
