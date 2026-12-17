"""Bounded SymPy operations in a worker that accepts only mathematical AST nodes."""
from __future__ import annotations

import ast
import ctypes
import errno
import json
import math
import os
import re
import socket
import subprocess
import sys
import sysconfig
import time
from pathlib import Path
from typing import Literal

_OPERATIONS = ("simplify", "diff", "integrate", "limit", "solve", "equals")
_EXPRESSION_SIZE = 384
# Windows starts a fresh isolated interpreter and preloads SymPy on every call.
_WORKER_TIMEOUT = 4.0 if sys.platform == "win32" else 1.8
_MEMORY_BYTES = 384 * 1024 * 1024
_FUNCTIONS = {"sin": 1, "cos": 1, "tan": 1, "sqrt": 1, "exp": 1,
              "log": (1, 2), "Abs": 1, "asin": 1, "acos": 1, "atan": 1}
_CONSTANTS = {"pi": "pi", "E": "E", "oo": "oo"}
_SYMBOL = re.compile(r"[A-Za-z][A-Za-z0-9]{0,15}\Z")
_BINARY = {ast.Add: "Add", ast.Sub: "Add", ast.Mult: "Mul", ast.Div: "Mul", ast.Pow: "Pow"}
_UNKNOWN = {"result": "unknown"}


class InvalidExpression(ValueError):
    pass


def _exponent(node: ast.expr) -> bool:
    if isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd, ast.USub):
        node = node.operand
    return isinstance(node, ast.Constant) and type(node.value) is int and abs(node.value) <= 32


def _validate_node(node: ast.expr, depth: int = 0) -> None:
    if depth > 12:
        raise InvalidExpression("表达式嵌套太深")
    if isinstance(node, ast.Constant):
        value = node.value
        if type(value) in (int, float) and abs(value) <= 10**12 and math.isfinite(value):
            return
    elif isinstance(node, ast.Name) and _SYMBOL.fullmatch(node.id) and node.id not in _FUNCTIONS:
        return
    elif isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd, ast.USub):
        _validate_node(node.operand, depth + 1)
        return
    elif isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        if isinstance(node.op, ast.Pow) and not _exponent(node.right):
            raise InvalidExpression("指数必须是 -32 到 32 的整数字面量")
        _validate_node(node.left, depth + 1)
        _validate_node(node.right, depth + 1)
        return
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        allowed = _FUNCTIONS.get(node.func.id)
        if len(node.args) in (allowed if isinstance(allowed, tuple) else (allowed,)):
            for arg in node.args:
                _validate_node(arg, depth + 1)
            return
    raise InvalidExpression("表达式含有未允许的语法")


def _parse(expression: str) -> ast.expr:
    if len(expression) > _EXPRESSION_SIZE or not expression.isascii():
        raise InvalidExpression("请使用有界 ASCII 数学表达式")
    try:
        node = ast.parse(expression, mode="eval").body
    except (SyntaxError, ValueError) as exc:
        raise InvalidExpression("数学表达式语法无效") from exc
    if sum(1 for _ in ast.walk(node)) > 80:
        raise InvalidExpression("数学表达式节点过多")
    _validate_node(node)
    return node


def _build(sp, node: ast.expr):
    if isinstance(node, ast.Constant):
        return sp.Integer(node.value) if type(node.value) is int else sp.Rational(str(node.value))
    if isinstance(node, ast.Name):
        return getattr(sp, _CONSTANTS[node.id]) if node.id in _CONSTANTS else sp.Symbol(node.id)
    if isinstance(node, ast.UnaryOp):
        value = _build(sp, node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.Call):
        return getattr(sp, node.func.id)(*(_build(sp, arg) for arg in node.args))
    left, right = _build(sp, node.left), _build(sp, node.right)
    if isinstance(node.op, ast.Sub):
        right = -right
    elif isinstance(node.op, ast.Div):
        right = sp.Pow(right, -1)
    return getattr(sp, _BINARY[type(node.op)])(left, right)


def _calculate(sp, args: dict):
    trees = {key: _parse(args[key]) for key in ("expression", "rhs", "point", "lower", "upper")
             if args.get(key) is not None}
    values = {key: _build(sp, tree) for key, tree in trees.items()}
    expr, rhs = values["expression"], values.get("rhs")
    variable = sp.Symbol(args["variable"])
    operation = args["operation"]
    if operation == "simplify":
        result = sp.simplify(expr)
    elif operation == "diff":
        result = sp.diff(expr, variable, args["order"])
    elif operation == "integrate":
        interval = (variable, values["lower"], values["upper"]) if "lower" in values else variable
        result = sp.integrate(expr, interval)
    elif operation == "limit":
        result = sp.limit(expr, variable, values["point"], dir=args["direction"])
    elif operation == "solve":
        domain = sp.S.Reals if args.get("real_domain") else sp.S.Complexes
        result = sp.solveset(expr if rhs is None else expr - rhs, variable, domain=domain)
    elif operation == "equals":
        # .equals tests symbolic identity, not equality at randomly chosen points.
        if expr.has(sp.zoo, sp.nan) or rhs.has(sp.zoo, sp.nan):
            return _UNKNOWN
        equal = expr.equals(rhs)
        return {"result": equal} if equal is not None else _UNKNOWN
    else:
        return _UNKNOWN
    if result.has(sp.Integral, sp.Limit, sp.Derivative, sp.ConditionSet, sp.nan, sp.zoo):
        return _UNKNOWN
    rendered = str(result)
    if len(rendered) > 2000:
        return _UNKNOWN
    reply = {"result": rendered}
    if args.get("candidates"):
        candidates = [_build(sp, _parse(item)) for item in args["candidates"]]
        reply["matches_candidates"] = [
            result == sp.FiniteSet(candidate) if operation == "solve" else result.equals(candidate)
            for candidate in candidates
        ]
    return reply


def _linux_lockdown() -> None:
    import resource

    # Allow only local computation and the pre-opened standard I/O descriptors.
    # No open, socket, exec, process creation, signal delivery to others or io_uring.
    resource.setrlimit(resource.RLIMIT_AS, (_MEMORY_BYTES, _MEMORY_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    seccomp = ctypes.CDLL("libseccomp.so.2")
    seccomp.seccomp_init.argtypes = (ctypes.c_uint32,)
    seccomp.seccomp_init.restype = ctypes.c_void_p
    seccomp.seccomp_rule_add.argtypes = (ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint)
    seccomp.seccomp_syscall_resolve_name.argtypes = (ctypes.c_char_p,)
    seccomp.seccomp_load.argtypes = (ctypes.c_void_p,)
    seccomp.seccomp_release.argtypes = (ctypes.c_void_p,)
    seccomp.seccomp_release.restype = None
    filt = seccomp.seccomp_init(0x00050000 | errno.EPERM)  # SCMP_ACT_ERRNO
    if not filt:
        raise OSError("seccomp_init")
    allowed = (
        b"read", b"write", b"readv", b"writev", b"close", b"fstat", b"lseek",
        b"brk", b"mmap", b"mmap2", b"munmap", b"mremap", b"mprotect", b"madvise",
        b"clock_gettime", b"clock_gettime64", b"gettimeofday", b"getpid", b"gettid",
        b"getrandom", b"getrusage", b"futex", b"rt_sigaction", b"rt_sigprocmask",
        b"rt_sigreturn", b"sigaltstack", b"sched_yield", b"exit", b"exit_group",
    )
    try:
        for name in allowed:
            syscall = seccomp.seccomp_syscall_resolve_name(name)
            if syscall >= 0 and seccomp.seccomp_rule_add(filt, 0x7FFF0000, syscall, 0):
                raise OSError("seccomp_rule_add")
        if seccomp.seccomp_load(filt):
            raise OSError("seccomp_load")
    finally:
        seccomp.seccomp_release(filt)


def _windows_lockdown() -> None:
    from ctypes import wintypes as w

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    pointer, dword, handle = ctypes.c_void_p, w.DWORD, w.HANDLE

    def api(dll, name, result, *params):
        function = getattr(dll, name)
        function.restype = result
        function.argtypes = params
        return function

    def check(value):
        if not value:
            raise ctypes.WinError(ctypes.get_last_error())
        return value

    class SidAndAttributes(ctypes.Structure):
        _fields_ = [("sid", pointer), ("attributes", dword)]

    class BasicLimits(ctypes.Structure):
        _fields_ = [
            ("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", dword),
            ("min_working_set", ctypes.c_size_t), ("max_working_set", ctypes.c_size_t),
            ("active_processes", dword), ("affinity", ctypes.c_size_t),
            ("priority", dword), ("scheduling_class", dword),
        ]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("basic", BasicLimits), ("io_counters", ctypes.c_uint64 * 6),
            ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
            ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t),
        ]

    process = api(kernel, "GetCurrentProcess", handle)()
    job = check(api(kernel, "CreateJobObjectW", handle, pointer, w.LPCWSTR)(None, None))
    limits = ExtendedLimits()
    # PROCESS_TIME | ACTIVE_PROCESS | PROCESS_MEMORY | KILL_ON_JOB_CLOSE
    limits.basic.flags = 0x0002 | 0x0008 | 0x0100 | 0x2000
    limits.basic.process_time = 20_000_000  # 100ns units
    limits.basic.active_processes = 1
    limits.process_memory = _MEMORY_BYTES
    check(api(kernel, "SetInformationJobObject", w.BOOL, handle, ctypes.c_int, pointer, dword)(
        job, 9, ctypes.byref(limits), ctypes.sizeof(limits),
    ))
    check(api(kernel, "AssignProcessToJobObject", w.BOOL, handle, handle)(job, process))

    token, restricted, null_sid = handle(), handle(), pointer()
    handle_out = ctypes.POINTER(handle)
    close = api(kernel, "CloseHandle", w.BOOL, handle)
    local_free = api(kernel, "LocalFree", pointer, pointer)
    check(api(advapi, "OpenProcessToken", w.BOOL, handle, dword, handle_out)(
        process, 0x000A, ctypes.byref(token),  # TOKEN_DUPLICATE | TOKEN_QUERY
    ))
    try:
        # Preserve any restrictions imposed by the host. The token API requires
        # existing restricting SIDs to be supplied when deriving another token.
        query = api(advapi, "GetTokenInformation", w.BOOL, handle, ctypes.c_int,
                    pointer, dword, ctypes.POINTER(dword))
        length = dword()
        query(token, 11, None, 0, ctypes.byref(length))  # TokenRestrictedSids
        if length.value < ctypes.sizeof(dword):
            raise OSError("TokenRestrictedSids")
        buffer = ctypes.create_string_buffer(length.value)
        check(query(token, 11, buffer, length, ctypes.byref(length)))
        count = dword.from_buffer(buffer).value
        existing = ((SidAndAttributes * count).from_buffer(buffer, ctypes.alignment(SidAndAttributes))
                    if count else ())
        check(api(advapi, "ConvertStringSidToSidW", w.BOOL, w.LPCWSTR, ctypes.POINTER(pointer))(
            "S-1-0-0", ctypes.byref(null_sid),
        ))
        restricting = (SidAndAttributes * (count + 1))(
            *(SidAndAttributes(item.sid, 0) for item in existing), SidAndAttributes(null_sid, 0),
        )
        check(api(advapi, "CreateRestrictedToken", w.BOOL, handle, dword, dword, pointer,
                  dword, pointer, dword, pointer, handle_out)(
            token, 1, 0, None, 0, None, len(restricting), restricting, ctypes.byref(restricted),
        ))
        check(api(advapi, "ImpersonateLoggedOnUser", w.BOOL, handle)(restricted))
    finally:
        if null_sid:
            local_free(null_sid)
        if restricted:
            close(restricted)
        close(token)
    # The Windows impersonation token is active for the single computation thread.
    # Keep the job handle open until Windows tears down this process.


def _verify_isolation() -> None:
    # Fail closed if the host still allows filesystem or Winsock access under
    # its native policy. Check before installing the Python audit defense.
    probes = (lambda: open(__file__, "rb"), socket.socket)
    for probe in probes:
        try:
            with probe():
                pass
        except OSError:
            continue
        raise OSError("math worker isolation unavailable")


def _audit_io(event: str, _arguments) -> None:
    if event == "open" or event.startswith(
        ("socket.", "os.", "ctypes.", "subprocess.", "winreg.", "mmap."),
    ):
        raise PermissionError("math worker I/O disabled")


def _worker() -> None:
    # Start with -I -S -B, only adding the trusted interpreter's installed packages.
    sys.path.append(sys.argv[1])
    try:
        import sympy as sp

        # Load algorithm dependencies using fixed data before disabling I/O.
        x = sp.Symbol("x")
        sp.simplify(sp.sin(x)**2 + sp.cos(x)**2)
        sp.diff(sp.sin(x), x)
        sp.integrate(x**2, x)
        sp.limit(sp.sin(x) / x, x, 0)
        sp.solveset(x**2 - 1, x)
        (x**2).equals(x*x)

        if sys.platform == "win32":
            _windows_lockdown()
        elif sys.platform == "linux":
            _linux_lockdown()
        else:
            raise OSError("no native math worker sandbox available")
        _verify_isolation()
        sys.addaudithook(_audit_io)
        args = json.loads(sys.stdin.buffer.read(8192))
        response = _calculate(sp, args)
    except InvalidExpression:
        response = {"error": "invalid_expression"}
    except Exception:  # noqa: BLE001 - unsupported/failed symbolic work degrades
        response = _UNKNOWN
    sys.stdout.write(json.dumps(response, allow_nan=False))


if __name__ == "__main__":
    _worker()
else:
    from typing import Annotated

    from pydantic import Field, model_validator

    from ...schemas.ai_assistant import StrictArgs
    from ..platform.heavy_work import HeavyWorkBusy, MATH_WORK, heavy_work_slot
    from .ai_contract import CODE_INVALID_ARGS, ToolError, ToolOutput

    class VerifyMathArgs(StrictArgs):
        operation: Literal["simplify", "diff", "integrate", "limit", "solve", "equals"]
        expression: str = Field(min_length=1, max_length=_EXPRESSION_SIZE,
                                description="ASCII 表达式，用 ** 表示幂；允许 sin、cos、sqrt、log 等常见函数")
        rhs: str | None = Field(None, min_length=1, max_length=_EXPRESSION_SIZE)
        variable: str = Field("x", pattern=r"^[A-Za-z][A-Za-z0-9]{0,15}$")
        point: str | None = Field(None, min_length=1, max_length=_EXPRESSION_SIZE)
        lower: str | None = Field(None, min_length=1, max_length=_EXPRESSION_SIZE)
        upper: str | None = Field(None, min_length=1, max_length=_EXPRESSION_SIZE)
        direction: Literal["+", "-", "+-"] = "+-"
        order: int = Field(1, ge=1, le=6)
        real_domain: bool = False
        candidates: list[Annotated[str, Field(min_length=1, max_length=_EXPRESSION_SIZE)]] = Field(
            default_factory=list, max_length=6, description="可选参考答案，工具复算后逐项判断是否相符",
        )

        @model_validator(mode="after")
        def _validate_operands(self):
            if self.variable in _CONSTANTS or self.variable in _FUNCTIONS:
                raise ValueError("求解变量不能是常量或函数名")
            for key in ("expression", "rhs", "point", "lower", "upper"):
                value = getattr(self, key)
                if value is not None:
                    _parse(value)
            operation = self.operation
            if operation == "equals" and self.rhs is None:
                raise ValueError("比对等式须提供 rhs")
            if self.rhs is not None and operation not in {"solve", "equals"}:
                raise ValueError("仅 solve 和 equals 支持 rhs")
            if (operation == "limit") != (self.point is not None):
                raise ValueError("仅 limit 使用且必须提供 point")
            if self.lower is not None or self.upper is not None:
                if operation != "integrate" or self.lower is None or self.upper is None:
                    raise ValueError("定积分须同时提供 lower 和 upper")
            if self.real_domain and operation != "solve":
                raise ValueError("仅 solve 支持实数解集")
            if self.candidates and operation == "equals":
                raise ValueError("equals 直接返回等式真值")
            for candidate in self.candidates:
                _parse(candidate)
            return self

    def verify_math(_db, _user_id: str, args: VerifyMathArgs,
                    *, deadline: float | None = None) -> ToolOutput:
        try:
            with heavy_work_slot(MATH_WORK, reentrant=False):
                return ToolOutput(_verification_result(args, deadline))
        except HeavyWorkBusy:
            return ToolOutput({**_UNKNOWN, "verification_status": "skipped"})

    def _verification_result(args: VerifyMathArgs, deadline: float | None) -> dict:
        timeout = _WORKER_TIMEOUT
        if deadline is not None:
            timeout = min(timeout, deadline - time.monotonic() - 0.08)
        if timeout <= 0:
            return {**_UNKNOWN, "verification_status": "timeout"}
        env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
        command = [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()),
                   sysconfig.get_path("purelib")]
        try:
            process = subprocess.run(
                command, input=args.model_dump_json().encode(), stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, timeout=timeout, check=True, env=env, close_fds=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            reply = json.loads(process.stdout)
        except subprocess.TimeoutExpired:
            return {**_UNKNOWN, "verification_status": "timeout"}
        except (OSError, subprocess.SubprocessError, ValueError):
            return {**_UNKNOWN, "verification_status": "unknown"}
        if not isinstance(reply, dict):
            return {**_UNKNOWN, "verification_status": "unknown"}
        if reply.get("error") == "invalid_expression":
            raise ToolError(CODE_INVALID_ARGS, "数学表达式语法未获允许")
        result = reply.get("result", "unknown")
        if result == "unknown" or type(result) not in (str, bool):
            return {**_UNKNOWN, "verification_status": "unknown"}
        return {**reply, "verification_status": "verified"}

    TOOL_DEFINITION = ("verify_math", "对有界数学表达式验算，支持化简、求导、积分、极限、求解和等式比对",
                       VerifyMathArgs, verify_math)
