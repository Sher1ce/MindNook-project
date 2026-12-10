"""Topic snapshot projection and a subprocess interpreter for small Python exercises."""
from __future__ import annotations

import ast
import operator
import subprocess
import sys
import time
from pathlib import Path

_CODE_CHARS = 1500
_TIMEOUT = 1.5
_MAX_STEPS = 5000
_CPU_SECONDS = 1
_MEMORY_BYTES = 256 * 1024 * 1024
_STDOUT_BYTES = 4096
_STDERR_BYTES = 512
_CLIPPED = b"\x01"
_VALUE_LIMIT = 16_384
_INT_BITS = 1024
_BLOCKED_NAMES = {"open", "exec", "eval", "compile", "__import__", "globals", "locals",
                  "getattr", "setattr", "delattr"}
_FUNCTIONS = {fn.__name__: fn for fn in (
    abs, all, any, bool, float, int, len, list, max, min, range, round, sorted, str, sum, tuple,
)}
_BINARY = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg, ast.Not: operator.not_}
_COMPARE = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
    ast.Gt: operator.gt, ast.GtE: operator.ge, ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
}
_NODES = {
    ast.Module, ast.Expr, ast.Assign, ast.AugAssign, ast.For, ast.While, ast.If, ast.Pass,
    ast.Break, ast.Continue, ast.Name, ast.Load, ast.Store, ast.Call, ast.Constant,
    ast.List, ast.Tuple, ast.Subscript, ast.Slice, ast.BinOp, ast.UnaryOp, ast.BoolOp,
    ast.And, ast.Or, ast.Compare, ast.IfExp, *_BINARY, *_UNARY, *_COMPARE,
}
_UNSUPPORTED_SYNTAX = (
    "仅支持变量、表达式、列表/元组、if、for、while 和白名单函数。"
    "禁止导入、属性、方法、推导式与自定义函数。"
)
_LOOP_TARGET = "循环仅支持单个变量，例如 for i in range(len(items))，再用 items[i] 取值。"


class _SandboxInputError(ValueError):
    """Fixed guidance that is safe to show without echoing input or exceptions."""


class _StepLimitError(ValueError):
    pass


def _parse(code: str) -> ast.Module:
    if not code.strip() or len(code) > _CODE_CHARS:
        raise _SandboxInputError(f"请提供 1 到 {_CODE_CHARS} 字符的 Python 代码。")
    tree = ast.parse(code)
    for index, node in enumerate(ast.walk(tree)):
        if index >= 500:
            raise _SandboxInputError("代码结构过长，请缩短片段或拆成更小的示例。")
        if type(node) not in _NODES:
            raise _SandboxInputError(_UNSUPPORTED_SYNTAX)
        if isinstance(node, ast.Name) and (node.id.startswith("_") or node.id in _BLOCKED_NAMES):
            raise _SandboxInputError("请使用普通变量名，避免内置访问或执行函数。")
        if isinstance(node, ast.Call) and (
            not isinstance(node.func, ast.Name) or node.func.id not in (*_FUNCTIONS, "print")
        ):
            raise _SandboxInputError("只允许直接调用白名单函数；遍历下标用 range(len(items))。")
        if isinstance(node, ast.Constant) and type(node.value) not in (str, int, float, bool, type(None)):
            raise _SandboxInputError("字面量须为数字、布尔值、字符串或 None。")
        if isinstance(node, ast.For) and not isinstance(node.target, ast.Name):
            raise _SandboxInputError(_LOOP_TARGET)
        if (isinstance(node, ast.AugAssign) and not isinstance(node.target, ast.Name)
                or isinstance(node, ast.Assign) and any(not isinstance(target, ast.Name) for target in node.targets)):
            raise _SandboxInputError("赋值目标须为变量名，不支持解包赋值和修改列表元素。")
    return tree


def _bounded(value):
    if isinstance(value, int) and value.bit_length() > _INT_BITS:
        raise ValueError
    if isinstance(value, (str, list, tuple, range)) and len(value) > _VALUE_LIMIT:
        raise ValueError
    if isinstance(value, (list, tuple)):
        weight = 0
        for item in value:
            if isinstance(item, (list, tuple, range)):
                raise ValueError
            weight += len(item) if isinstance(item, str) else 1
            if weight > _VALUE_LIMIT:
                raise ValueError
    return value


def _binary(op, left, right):
    kind = type(op)
    if kind is ast.Pow and (not isinstance(right, (int, float)) or abs(right) > _INT_BITS):
        raise ValueError
    if kind is ast.Mod and isinstance(left, str):
        raise ValueError
    if kind is ast.Mult:
        if isinstance(left, int):
            left, right = right, left
        if isinstance(left, (str, list, tuple)) and isinstance(right, int):
            if len(left) * right > _VALUE_LIMIT:
                raise ValueError
    result = _BINARY[kind](left, right)
    if isinstance(result, complex):
        raise ValueError
    return _bounded(result)


class _Interpreter:
    def __init__(self):
        self.variables = {}
        self.output_left = _STDOUT_BYTES
        self.clipped = False
        self.steps_left = _MAX_STEPS

    def _step(self):
        if self.steps_left <= 0:
            raise _StepLimitError("step limit exceeded")
        self.steps_left -= 1

    def _print(self, *values):
        if self.clipped:
            return
        for index, value in enumerate((*values, "\n")):
            prefix = " " if 0 < index < len(values) else ""
            data = (prefix + str(value)).encode("utf-8", errors="replace")
            sys.stdout.buffer.write(data[:self.output_left])
            sys.stdout.buffer.flush()
            if len(data) > self.output_left:
                sys.stderr.buffer.write(_CLIPPED)
                sys.stderr.buffer.flush()
                self.clipped = True
                return
            self.output_left -= len(data)

    def expression(self, node):
        match node:
            case ast.Constant(value=value):
                return _bounded(value)
            case ast.Name(id=name):
                return self.variables[name]
            case ast.BinOp(left=left, op=op, right=right):
                return _binary(op, self.expression(left), self.expression(right))
            case ast.UnaryOp(op=op, operand=value):
                return _UNARY[type(op)](self.expression(value))
            case ast.BoolOp(op=op, values=values):
                for value in values:
                    result = self.expression(value)
                    if bool(result) == isinstance(op, ast.Or):
                        break
                return result
            case ast.Compare(left=left, ops=ops, comparators=values):
                result = self.expression(left)
                for op, value in zip(ops, values, strict=True):
                    right = self.expression(value)
                    if not _COMPARE[type(op)](result, right):
                        return False
                    result = right
                return True
            case ast.Call(func=ast.Name(id=name), args=args):
                function = self._print if name == "print" else _FUNCTIONS[name]
                return _bounded(function(*(self.expression(arg) for arg in args)))
            case ast.List(elts=items) | ast.Tuple(elts=items):
                factory = list if isinstance(node, ast.List) else tuple
                return _bounded(factory(self.expression(item) for item in items))
            case ast.Subscript(value=value, slice=index):
                return self.expression(value)[self.expression(index)]
            case ast.Slice(lower=lower, upper=upper, step=step):
                return slice(*(self.expression(part) if part is not None else None for part in (lower, upper, step)))
            case ast.IfExp(test=test, body=body, orelse=otherwise):
                return self.expression(body if self.expression(test) else otherwise)
        raise ValueError

    def block(self, statements):
        for node in statements:
            self._step()
            match node:
                case ast.Assign(targets=targets, value=value):
                    value = self.expression(value)
                    for target in targets:
                        self.variables[target.id] = value
                case ast.AugAssign(target=ast.Name(id=name), op=op, value=value):
                    self.variables[name] = _binary(op, self.variables[name], self.expression(value))
                case ast.Expr(value=value):
                    self.expression(value)
                case ast.If(test=test, body=body, orelse=otherwise):
                    signal = self.block(body if self.expression(test) else otherwise)
                    if signal is not None:
                        return signal
                case ast.While(test=test, body=body, orelse=otherwise):
                    while self.expression(test):
                        self._step()
                        if self.block(body) is ast.Break:
                            break
                    else:
                        if signal := self.block(otherwise):
                            return signal
                case ast.For(target=ast.Name(id=name), iter=values, body=body, orelse=otherwise):
                    iterable = self.expression(values)
                    if not isinstance(iterable, (str, list, tuple, range)):
                        raise _SandboxInputError("for 只遍历短字符串、列表、元组或 range。")
                    for value in iterable:
                        self._step()
                        self.variables[name] = value
                        if self.block(body) is ast.Break:
                            break
                    else:
                        if signal := self.block(otherwise):
                            return signal
                case ast.Break() | ast.Continue():
                    return type(node)


def _set_worker_limits() -> None:
    try:
        import resource
    except ImportError:
        return

    for name, ceiling in (("RLIMIT_CPU", _CPU_SECONDS), ("RLIMIT_AS", _MEMORY_BYTES)):
        limit = getattr(resource, name, None)
        if limit is None:
            continue
        soft, hard = resource.getrlimit(limit)
        resource.setrlimit(limit, (
            ceiling if soft == resource.RLIM_INFINITY else min(soft, ceiling),
            ceiling if hard == resource.RLIM_INFINITY else min(hard, ceiling),
        ))


def _worker() -> str | None:
    try:
        code = sys.stdin.buffer.read(4 * _CODE_CHARS + 1).decode("utf-8")
        tree = _parse(code)
    except _SandboxInputError as exc:
        return str(exc)
    except (SyntaxError, ValueError, RecursionError):
        return "请检查 Python 缩进、括号和语法，只提交代码正文。"
    try:
        if _Interpreter().block(tree.body) is None:
            return None
    except _SandboxInputError as exc:
        return str(exc)
    except _StepLimitError:
        return f"超过 {_MAX_STEPS} 步。请缩小 range 或输入规模，确保 while 会终止。"
    except (ArithmeticError, KeyError, IndexError, TypeError, ValueError, MemoryError, RecursionError):
        return "请检查变量是否赋值、下标和运算类型是否有效，并缩小数值或序列。"
    return "break 和 continue 须在循环体内使用。"


if __name__ == "__main__":
    try:
        _set_worker_limits()
    except (OSError, ValueError):
        error = "无法设置代码进程资源上限。"
    else:
        error = _worker()
    if error is not None:
        sys.stderr.buffer.write(error.encode("utf-8"))
        sys.exit(1)
else:
    from pydantic import ConfigDict, Field
    from sqlalchemy import or_, select
    from sqlalchemy.orm import Session

    from ...models import KnowledgePoint
    from ...schemas.ai_assistant import (
        GetLearningPathArgs, GetMasteryArgs, GetMistakesArgs, SearchKnowledgePointsArgs, StrictArgs,
    )
    from .ai_contract import ToolOutput
    from .ai_tool_docs import ChunkScope
    from .ai_tool_paths import get_learning_path
    from ..materials.search import contains_text

    class TopicSnapshotArgs(StrictArgs):
        subject_id: str | None = Field(default=None, min_length=1, max_length=64)
        query: str | None = Field(default=None, min_length=1, max_length=200)
        knowledge_point_id: str | None = Field(default=None, min_length=1, max_length=64)

    class RunCodeSandboxArgs(StrictArgs):
        model_config = ConfigDict(str_strip_whitespace=False)
        code: str = Field(min_length=1, max_length=_CODE_CHARS)

    _TOPIC_LIMIT = 3
    _PATH_LIMIT = 8
    _MISTAKE_FIELDS = ("mistake_id", "wrong_count", "error_cause", "last_at", "state", "source_ref")

    def get_topic_snapshot(db: Session, user_id: str, args: TopicSnapshotArgs, *,
                           scope: ChunkScope | None = None) -> ToolOutput:
        # Reuse the existing user-scoped, public projections without extra dispatches.
        from . import ai_tools

        data = {"mastery": [], "recent_mistakes": [], "prerequisites_path": []}
        subject_id = args.subject_id
        if subject_id is not None:
            ai_tools._owned_subject(db, user_id, subject_id)
        point_id = args.knowledge_point_id
        point = ai_tools._owned_point(db, user_id, point_id) if point_id else None
        if scope and scope.subject_id is not None:
            if subject_id not in (None, scope.subject_id):
                return ToolOutput(data, empty=True)
            subject_id = scope.subject_id
            ai_tools._owned_subject(db, user_id, subject_id)
        if args.query and point is None:
            matches = ai_tools.search_knowledge_points(db, user_id, SearchKnowledgePointsArgs(
                query=args.query, subject_id=subject_id, limit=_TOPIC_LIMIT,
            ))
            ids, truncated = [item["id"] for item in matches.data["items"]], matches.truncated
        else:
            statement = select(KnowledgePoint.id).where(KnowledgePoint.user_id == user_id)
            if subject_id is not None:
                statement = statement.where(KnowledgePoint.subject_id == subject_id)
            if point is not None:
                statement = statement.where(KnowledgePoint.id == point.id)
            if args.query:
                statement = statement.where(or_(*(contains_text(column, args.query) for column in (
                    KnowledgePoint.name, KnowledgePoint.summary, KnowledgePoint.detail,
                ))))
            ids = list(db.scalars(statement.order_by(
                KnowledgePoint.last_activity_at.desc(), KnowledgePoint.id,
            ).limit(_TOPIC_LIMIT + 1)))
            truncated = len(ids) > _TOPIC_LIMIT

        mistakes = {}
        versions = set()
        for identifier in ids[:_TOPIC_LIMIT]:
            mastery = ai_tools.get_mastery(db, user_id, GetMasteryArgs(point_id=identifier))
            recent = ai_tools.get_mistakes(db, user_id, GetMistakesArgs(point_id=identifier, limit=_TOPIC_LIMIT))
            path = get_learning_path(db, user_id, GetLearningPathArgs(point_id=identifier, include_mastered=True))
            data["mastery"].append({**mastery.data, "name": path.data["target"]["name"]})
            steps = path.data["steps"]
            data["prerequisites_path"].append({"point_id": identifier, "steps": steps[:_PATH_LIMIT]})
            truncated |= path.truncated or len(steps) > _PATH_LIMIT
            versions.update(path.source_versions)
            for item in recent.data["items"]:
                mistakes[item["mistake_id"]] = {key: item[key] for key in _MISTAKE_FIELDS}
        data["recent_mistakes"] = sorted(mistakes.values(), key=lambda item: (
            item["last_at"], item["mistake_id"],
        ), reverse=True)[:_TOPIC_LIMIT]
        return ToolOutput(data, tuple(sorted(versions)), truncated=truncated or len(mistakes) > _TOPIC_LIMIT,
                          empty=not ids)

    def _code_output(ok: bool, stdout: bytes, stderr: bytes, *, timed_out: bool = False) -> ToolOutput:
        return ToolOutput({
            "ok": ok, "stdout": stdout[:_STDOUT_BYTES].decode("utf-8", errors="ignore"),
            "stderr": stderr.removeprefix(_CLIPPED).decode("utf-8", errors="replace"), "timed_out": timed_out,
        }, truncated=stderr.startswith(_CLIPPED))

    def run_code_sandbox(_db, _user_id: str, args: RunCodeSandboxArgs, *,
                         deadline: float | None = None) -> ToolOutput:
        timeout = _TIMEOUT if deadline is None else min(_TIMEOUT, deadline - time.monotonic() - 0.05)
        if timeout <= 0:
            return _code_output(False, b"", "代码运行超时，请减少迭代次数。".encode(), timed_out=True)
        command = [sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve())]
        try:
            process = subprocess.run(command, input=args.code.encode("utf-8"), capture_output=True,
                                     timeout=timeout, env={}, close_fds=True,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired as exc:
            return _code_output(False, exc.output or b"", (exc.stderr or b"") + "代码运行超时，请减少迭代次数。".encode(),
                                timed_out=True)
        except (OSError, UnicodeError):
            return _code_output(False, b"", "代码无法运行。".encode())
        stderr = process.stderr
        if process.returncode not in (0, 1) or len(stderr) > _STDERR_BYTES:
            stderr = "代码进程异常结束。".encode()
        return _code_output(process.returncode == 0, process.stdout, stderr)

    TOOL_DEFINITIONS = (
        ("get_topic_snapshot", "读取知识点掌握证据、近期错题统计与先修路径。可按学科、关键词或知识点 ID 筛选。",
         TopicSnapshotArgs, get_topic_snapshot),
        ("run_code_sandbox", f"试算 Python 片段（≤{_CODE_CHARS} 字符、{_MAX_STEPS} 步、{_TIMEOUT} 秒）。"
         "支持变量、运算、列表/元组、索引/切片、if、for、while、break、continue。"
         "for 使用单变量遍历短列表、元组、字符串或 range；下标遍历用 for i in range(len(items))。"
         "用 print 输出；可直接调用 " + "、".join(_FUNCTIONS) + "。"
         "仅接收位置参数。无 import、属性、方法、推导式、解包、元素赋值、文件或网络。",
         RunCodeSandboxArgs, run_code_sandbox),
    )
