"""Chat release gate for fixed mathematical conclusions."""

import json
import time

from pydantic import ValidationError

from ...llm import LLMError
from . import ai_tools
from .agent_stream import buffered_math_model
from .ai_contract import CODE_TIMEOUT, STATUS_OK
from .ai_tool_math import VerifyMathArgs
from .math_problem import math_problem, normalize_operand

VERIFY_INCREMENT_SECONDS = 2.0
_PLAN = (
    "本轮只调用一次 verify_math，参数必须完整对应用户原题。不要输出正文或猜答案。"
    "比较等式用 equals；解方程用 solve 和 real_domain=true。"
)
_SUMMARIZE = (
    "根据服务端的已验算事实选择呈现方式。只返回 brief 或 explain 中的一个词。"
    "brief 表示先给精确结论，explain 表示先给复算方法。不要输出其它内容。"
)
_FALLBACK = {
    "unknown": "这道题尚未完成验算。请把要计算的式子、变量和适用条件列出来，我们可以先确认题意。",
    "timeout": "这次验算超时。可以先写出要比较的左右两式，或把计算分成一个可单独核对的步骤。",
    "skipped": "本轮计算资源正忙，已跳过自动验算。可以先明确所求量和它的适用条件，再继续推导。",
}
_METHOD = {
    "diff": "对原函数按指定变量做符号求导。",
    "equals": "复算左右两式并检查它们是否恒等。",
    "solve": "在实数域求使两边之差为零的解集。",
    "simplify": "按运算顺序做精确化简。",
}


def math_status(result: dict) -> str:
    if result.get("reason_code") == CODE_TIMEOUT:
        return "timeout"
    data = result.get("data")
    if result.get("status") == STATUS_OK and isinstance(data, dict):
        status = data.get("verification_status")
        if status in ("timeout", "skipped"):
            return status
        exact = data.get("result")
        if status == "verified" and type(exact) in (str, bool) and exact not in ("unknown", ""):
            return "verified"
    return "unknown"


def _matches_plan(reply, args: VerifyMathArgs) -> bool:
    calls = getattr(reply, "calls", ())
    if len(calls) != 1 or calls[0].name != "verify_math":
        return False
    try:
        planned = VerifyMathArgs.model_validate_json(calls[0].arguments)
        actual = planned.model_dump(exclude={"candidates"})
        for key in ("expression", "rhs"):
            if actual[key] is not None:
                actual[key] = normalize_operand(actual[key])
        if args.operation in ("equals", "simplify"):
            actual["variable"] = args.variable
        return actual == args.model_dump(exclude={"candidates"})
    except (ValueError, ValidationError):
        return False


def _trace(status: str, *, result: dict | None = None, args=None) -> dict:
    item = {
        "tool": "verify_math", "status": result.get("status") if result else "unavailable",
        "duration_ms": (result or {}).get("elapsed_ms", 0.0), "truncated": False,
        "reason_code": (result or {}).get("reason_code"),
        "verification_status": status, "verify_first": True,
    }
    if status == "verified":
        item["receipt"] = {
            "input": args.expression + (f" = {args.rhs}" if args.rhs is not None else ""),
            "operation": args.operation, "engine": "SymPy", "exact_result": result["data"]["result"],
            "variable": args.variable,
        }
    return item


def _render(args, exact: bool | str, explain: bool) -> str:
    if args.operation == "equals":
        conclusion = "两式恒等。" if exact is True else "两式不恒等。"
    else:
        label = {"diff": f"对 `{args.variable}` 求导的结果", "solve": "实数解集", "simplify": "精确结果"}[args.operation]
        conclusion = f"{label}为 `{exact}`。"
    return f"{_METHOD[args.operation]}\n\n{conclusion}" if explain else conclusion


def run_verify_first(chat, messages, tools, question, *, deadline, user_id, stage, guard_output, restricted):
    if restricted:
        return ("先写出你准备核对的那一步，并标出所用条件或求导变量。",), ()
    args = math_problem(question)
    if chat is None or messages is None or args is None:
        return (_FALLBACK["unknown"],), (_trace("unknown"),)

    yield stage("agent_plan", "正在确定需要验算的式子…", current=1, total=1)
    guard_output()
    try:
        reply = buffered_math_model(chat, [*messages, {"role": "system", "content": _PLAN}], tools,
                                    deadline, allow_tools=True)
    except TimeoutError:
        return (_FALLBACK["timeout"],), (_trace("timeout"),)
    except LLMError:
        return (_FALLBACK["unknown"],), (_trace("unknown"),)
    if not _matches_plan(reply, args):
        return (_FALLBACK["unknown"],), (_trace("unknown"),)

    limit = min(deadline, time.monotonic() + VERIFY_INCREMENT_SECONDS)
    yield stage("agent_tools", "正在做数学符号验算…", tools=["verify_math"], current=1, total=1)
    guard_output()
    timeout = limit - time.monotonic()
    if timeout <= 0:
        return (_FALLBACK["timeout"],), (_trace("timeout"),)
    result = ai_tools.call("verify_math", args.model_dump(exclude_none=True), user_id=user_id, timeout=timeout)
    status = math_status(result)
    if status == "verified" and (type(result["data"]["result"]) is bool) != (args.operation == "equals"):
        status = "unknown"
    trace = (_trace(status, result=result, args=args),)
    if status != "verified":
        return (_FALLBACK[status],), trace

    yield stage("agent_summary", "正在整理已验算的结果…")
    guard_output()
    exact = result["data"]["result"]
    verified = json.dumps(trace[0]["receipt"], ensure_ascii=False)
    try:
        draft = buffered_math_model(chat, [*messages, {"role": "system", "content": _SUMMARIZE},
                                          {"role": "user", "content": verified}], tools,
                                    limit, allow_tools=False)
        explain = bool(getattr(draft, "calls", ())) or "".join(getattr(draft, "chunks", ())).strip() != "brief"
    except (TimeoutError, LLMError):
        explain = True
    return (_render(args, exact, explain),), trace
