"""AI 工具层共用契约（Codex 裁决 §4.2 / §7.1 / §7.3，shared 域）。

集中 ToolResult 信封、工具级 reason_code、SafeErrorEnum 错因投影与预算计数，
供 `ai_tools` 与后续 `ai_assistant_policy` 共用。本模块不读写业务表，也不持有会话。
"""
from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from ..platform.heavy_work import COURSE_TIMEOUT_SECONDS

# ---------------------------------------------------------------------------
# ToolResult 信封（裁决 §4.2）
# ---------------------------------------------------------------------------

STATUS_OK = "ok"
STATUS_EMPTY = "empty"
STATUS_UNAVAILABLE = "unavailable"
STATUS_FORBIDDEN = "forbidden"
STATUS_BUDGET_EXCEEDED = "budget_exceeded"
RESULT_STATUSES = (STATUS_OK, STATUS_EMPTY, STATUS_UNAVAILABLE,
                   STATUS_FORBIDDEN, STATUS_BUDGET_EXCEEDED)

# 单工具序列化上限（裁决 §7.2：入口事实 + 五工具结果序列化 UTF-8 ≤16 KiB）。
MAX_RESULT_BYTES = 16 * 1024
DATA_RESERVE_BYTES = 512
DEFAULT_TOOL_TIMEOUT_SECONDS = 2.0
MIN_TOOL_TIMEOUT_SECONDS = 0.01
MAX_TOOL_TIMEOUT_SECONDS = 30.0
COURSE_CREATE_TOOL_TIMEOUT_SECONDS = COURSE_TIMEOUT_SECONDS

# 工具级 reason_code（调试端点与后续运行时共用，前后端按字符串对齐）。
CODE_INVALID_ARGS = "INVALID_ARGS"
CODE_TOOL_NOT_FOUND = "TOOL_NOT_FOUND"
CODE_FORBIDDEN = "FORBIDDEN"
CODE_TIMEOUT = "TIMEOUT"
CODE_INTERNAL = "INTERNAL"
CODE_BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
CODE_OUTPUT_TOO_LARGE = "OUTPUT_TOO_LARGE"
CODE_UNAVAILABLE = "UNAVAILABLE"
REASON_CODES = (CODE_INVALID_ARGS, CODE_TOOL_NOT_FOUND, CODE_FORBIDDEN,
                CODE_TIMEOUT, CODE_INTERNAL, CODE_BUDGET_EXCEEDED,
                CODE_OUTPUT_TOO_LARGE, CODE_UNAVAILABLE)

# 只有权限和预算有专属 status；其余失败归 unavailable（裁决 §4.2 枚举无 invalid 态）。
_STATUS_BY_CODE = {CODE_FORBIDDEN: STATUS_FORBIDDEN,
                   CODE_BUDGET_EXCEEDED: STATUS_BUDGET_EXCEEDED}


def status_for_error(code: str) -> str:
    return _STATUS_BY_CODE.get(code, STATUS_UNAVAILABLE)


def result_envelope(*, status: str, data: Any, as_of_utc: str,
                    source_versions=(), truncated: bool = False,
                    reason_code: str | None = None, elapsed_ms: float | None = None) -> dict:
    """统一构造工具结果信封，reason_code 只在失败时出现。"""
    if status not in RESULT_STATUSES:
        raise ValueError(f"未知 ToolResult status: {status}")
    envelope = {
        "status": status,
        "data": data,
        "as_of_utc": as_of_utc,
        "source_versions": [str(item) for item in source_versions],
        "truncated": bool(truncated),
    }
    if reason_code is not None:
        envelope["reason_code"] = reason_code
    if elapsed_ms is not None:
        envelope["elapsed_ms"] = round(elapsed_ms, 2)
    return envelope


def is_retryable_error(code: str) -> bool:
    return code in {CODE_TIMEOUT, CODE_UNAVAILABLE}


def error_envelope(code: str, as_of_utc: str, elapsed_ms: float | None = None) -> dict:
    return {
        **result_envelope(status=status_for_error(code), data=None, as_of_utc=as_of_utc,
                          reason_code=code, elapsed_ms=elapsed_ms),
        "retryable": is_retryable_error(code),
    }


# ---------------------------------------------------------------------------
# SafeErrorEnum（裁决 §4.2 / §4.5 / §4.6）
# ---------------------------------------------------------------------------

SAFE_ERRORS = ("concept", "step", "condition", "method", "calculation", "unknown")

# 只在已记录错因的自由文本上做确定性归类；命中顺序即优先级，无法归类返回 unknown。
_CAUSE_KEYWORDS = (
    ("concept", ("概念", "定义", "理解", "混淆", "不懂", "不会")),
    ("step", ("步骤", "漏步", "跳步", "顺序")),
    ("condition", ("条件", "范围", "前提", "忽略", "定义域")),
    ("method", ("方法", "思路", "选错", "用错", "套错")),
    ("calculation", ("计算", "算错", "运算", "化简", "代入", "符号", "算术")),
)


def safe_error_code(cause: Any) -> str:
    """已记录错因 → SafeErrorEnum；空值或无法归类为 unknown，不做语义猜测。"""
    text = "" if cause is None else str(cause)
    if not text.strip():
        return "unknown"
    for code, keywords in _CAUSE_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            return code
    return "unknown"


def safe_error_codes(causes, limit: int = 3) -> list[str]:
    """把多条已记录错因聚合成 ≤limit 个枚举，按出现次数降序、枚举顺序稳定。"""
    counts: dict[str, int] = {}
    for cause in causes:
        code = safe_error_code(cause)
        counts[code] = counts.get(code, 0) + 1
    ordered = sorted(counts.items(),
                     key=lambda item: (-item[1], SAFE_ERRORS.index(item[0])))
    return [code for code, _ in ordered[:limit]]


# ---------------------------------------------------------------------------
# 工具输出与失败
# ---------------------------------------------------------------------------

@dataclass
class ToolOutput:
    """工具成功结果：数据 + 来源版本 + 是否因体积/长度截断。"""

    data: Any
    source_versions: tuple[str, ...] = ()
    truncated: bool = False
    empty: bool = False


class ToolError(Exception):
    """工具级失败：由执行器转成结构化信封，不穿透为 HTTP 500。"""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code
        self.message = message or code


# ---------------------------------------------------------------------------
# 预算（裁决 §7.1 / §7.3：预算会话 ≤8 次，单回合 ≤5 次）
# ---------------------------------------------------------------------------

@dataclass
class ToolBudget:
    session_id: str = ""
    session_limit: int = 8
    turn_limit: int = 5
    uses: int = 0
    turn_uses: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock,
                                  repr=False, compare=False)

    def consume(self) -> None:
        """原子领取一次调用；达限抛 BUDGET_EXCEEDED。失败调用同样计数。"""
        with self._lock:
            if self.uses >= self.session_limit:
                raise ToolError(CODE_BUDGET_EXCEEDED, "预算会话工具调用已达上限")
            if self.turn_uses >= self.turn_limit:
                raise ToolError(CODE_BUDGET_EXCEEDED, "本回合工具调用已达上限")
            self.uses += 1
            self.turn_uses += 1

    def new_turn(self) -> None:
        with self._lock:
            self.turn_uses = 0

    def state(self) -> dict:
        with self._lock:
            return {"session_id": self.session_id, "uses": self.uses,
                    "session_limit": self.session_limit, "turn_uses": self.turn_uses,
                    "turn_limit": self.turn_limit}


# ---------------------------------------------------------------------------
# 时间与体积
# ---------------------------------------------------------------------------

def normalize_timeout(timeout: float | None, *, max_timeout: float = MAX_TOOL_TIMEOUT_SECONDS) -> float:
    """单工具读取目标 ≤2s（裁决 §7.3）；非法值回退默认，不抛给调用方。"""
    if timeout is None:
        return DEFAULT_TOOL_TIMEOUT_SECONDS
    try:
        value = float(timeout)
    except (TypeError, ValueError):
        return DEFAULT_TOOL_TIMEOUT_SECONDS
    return max(MIN_TOOL_TIMEOUT_SECONDS, min(value, max_timeout))


def hash_args(arguments: Any) -> str:
    """审计用参数指纹：不记录原始 args。"""
    try:
        payload = json.dumps(arguments, ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        payload = repr(arguments)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def validation_message(exc: ValidationError) -> str:
    error = exc.errors()[0]
    location = ".".join(str(part) for part in error.get("loc", ())) or "参数"
    kind = str(error.get("type", ""))
    if kind == "missing":
        return f"缺少必填参数：{location}"
    if kind in {"string_too_short", "too_short"}:
        return f"参数不能为空：{location}"
    if kind in {"string_too_long", "too_long"}:
        return f"参数超出长度上限：{location}"
    if kind == "extra_forbidden":
        return f"不支持的参数：{location}"
    if kind == "value_error":
        message = str(error.get("msg", "")).removeprefix("Value error, ")
        return f"参数不合法：{message or location}"
    if kind in {"int_parsing", "int_type", "string_type", "float_parsing", "bool_type"}:
        return f"参数类型不正确：{location}"
    if kind in {"greater_than_equal", "less_than_equal", "greater_than", "less_than"}:
        return f"参数超出允许范围：{location}"
    return f"参数不合法：{location}"


def _trim_longest_list(value: Any) -> bool:
    if isinstance(value, list):
        if not value:
            return False
        value.pop()
        return True
    if isinstance(value, dict):
        candidates = [key for key, item in value.items() if isinstance(item, list) and item]
        if not candidates:
            return False
        key = max(candidates, key=lambda name: encode_size(value[name]))
        return _trim_longest_list(value[key])
    return False


def bound_result(data: Any) -> tuple[Any, bool]:
    """兜底裁剪到数据预算内；返回 (data, 是否截断)，由信封标记 truncated。"""
    changed = False
    for _ in range(256):
        if encode_size(data) <= MAX_RESULT_BYTES - DATA_RESERVE_BYTES:
            return data, changed
        if not _trim_longest_list(data):
            return data, changed
        changed = True
    return data, changed


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def iso_utc(stamp: datetime | None) -> str | None:
    if stamp is None:
        return None
    if stamp.tzinfo is not None:
        stamp = stamp.astimezone(timezone.utc).replace(tzinfo=None)
    return stamp.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def encode_size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, default=str).encode("utf-8"))
