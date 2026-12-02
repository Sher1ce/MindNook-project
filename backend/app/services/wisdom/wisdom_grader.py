"""S1-A 智慧库零 LLM 确定性本地微检验裁判。

支持 expr_equiv（白名单 AST 安全数值等价 + 显式定义域采样）、numeric_unit、
mcq_frozen（>=4 选项严格 key 匹配）、material_exact。严禁 eval/exec 与透传契约原文。
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
import math
import operator
import re
from typing import Any, Literal, Mapping, Sequence
import unicodedata

GradeOutcome = Literal["pass", "signature_error", "other_wrong", "abstain"]
MAX_EXPR_CHARS, MAX_AST_NODES, MAX_EXPONENT = 300, 120, 50.0

# 封闭受控安全提示枚举：绝不透传契约原文、标准答案或推导公式
_SAFE_DETAIL_MESSAGES: dict[str, str] = {
    "empty_answer": "未提交有效作答，已跳过判分。",
    "invalid_contract": "判分契约无效，已安全弃判。",
    "unsupported_contract_type": "不支持的判分契约类型，已安全弃判。",
    "unsupported_domain": "判分契约定义域配置不受支持，已安全弃判。",
    "unexpected_equation": "请仅填写目标表达式，已安全弃判。",
    "unparseable_expression": "未能安全解析该数学表达式，已弃判。",
    "missing_target": "判分契约缺少目标表达式，已弃判。",
    "expr_equivalent": "表达式与目标等价，步骤通过。",
    "matched_error_signature": "命中常见变形失误模式，请检查关键步骤。",
    "insufficient_valid_eval_points": "有效定义域采样点不足，已安全弃判。",
    "domain_evaluation_error": "表达式在有效定义域内存在未定义点，已安全弃判。",
    "expr_mismatch": "该表达式与目标不等价，请复核变形过程。",
    "missing_expected_value": "判分契约缺少标准数值，已弃判。",
    "unparseable_numeric": "未能解析数值与单位，已安全弃判。",
    "missing_unit_signature": "命中常见失误：作答缺少单位。",
    "missing_unit": "作答缺少必要单位。",
    "unknown_unit": "包含未登记单位，已安全弃判。",
    "numeric_unit_match": "数值与单位校验通过。",
    "matched_numeric_signature": "命中常见数值或符号失误。",
    "matched_unit_signature": "命中常见单位换算失误。",
    "incompatible_unit": "单位量纲与目标不一致。",
    "numeric_mismatch": "数值结果与目标不一致。",
    "invalid_mcq_contract": "冻结选择题配置不足 4 项或键集合无效，已弃判。",
    "unparseable_mcq_choice": "请仅提交单个冻结选项键，已安全弃判。",
    "mcq_correct": "选项判断正确。",
    "mcq_distractor_signature": "命中典型干扰项误区。",
    "mcq_wrong": "所选选项与条件不符。",
    "missing_accepted_answers": "材料契约缺少标准集合，已弃判。",
    "ambiguous_material_answer": "该表述存在歧义边界，已安全弃判。",
    "material_exact_match": "关键依据匹配通过。",
    "material_error_signature": "命中典型概念混淆。",
    "open_ended_response": "开放式长作答不走精确规则裁判，已安全弃判。",
    "material_mismatch": "未匹配目标材料关键表述。",
}


@dataclass(frozen=True)
class GradeResult:
    outcome: GradeOutcome
    matched_signature: str | None = None
    reason_code: str = ""
    detail_safe: str = ""


class _ExprParseError(ValueError):
    pass


def _result(outcome: GradeOutcome, code: str, sig: str | None = None) -> GradeResult:
    return GradeResult(outcome, sig, code, _SAFE_DETAIL_MESSAGES[code])


_SAFE_FUNCS: dict[str, Any] = {
    "ln": math.log, "log": math.log, "exp": math.exp, "sin": math.sin,
    "cos": math.cos, "tan": math.tan, "sqrt": math.sqrt, "abs": abs,
}
_SAFE_CONSTS: dict[str, float] = {"e": math.e, "pi": math.pi}
_BIN_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_DOMAIN_GRIDS: dict[str, tuple[float, ...]] = {
    "real": (-2.37, -1.19, -0.43, 0.37, 1.13, 2.41),
    "nonzero": (-2.37, -1.19, -0.43, 0.37, 1.13, 2.41),
    "positive": (0.17, 0.43, 0.79, 1.13, 1.67, 2.31, 2.93),
}
_TOKEN_RE = re.compile(
    r"\s*(?:(?P<NUMBER>(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?)"
    r"|(?P<IDENT>[A-Za-z_][A-Za-z0-9_]*)|(?P<OP>\*\*|[+\-*/])"
    r"|(?P<LPAREN>\()|(?P<RPAREN>\))|(?P<COMMA>,)|(?P<BAD>.))"
)


def _extract_braced(s: str, start: int) -> tuple[str, int]:
    while start < len(s) and s[start].isspace():
        start += 1
    if start >= len(s) or s[start] != "{":
        raise _ExprParseError("expected '{'")
    depth = 0
    for i in range(start, len(s)):
        depth += (s[i] == "{") - (s[i] == "}")
        if depth == 0:
            return s[start + 1 : i], i + 1
    raise _ExprParseError("unbalanced braces")


def _expand_latex(expr: str) -> str:
    s, limit = expr, 16
    while limit > 0 and (idx := s.find("\\frac")) != -1:
        num, pos = _extract_braced(s, idx + 5)
        den, pos = _extract_braced(s, pos)
        s, limit = f"{s[:idx]}(({num})/({den})){s[pos:]}", limit - 1
    while limit > 0 and (idx := s.find("\\sqrt")) != -1:
        pos = idx + 5
        while pos < len(s) and s[pos].isspace():
            pos += 1
        if pos < len(s) and s[pos] == "{":
            inner, pos = _extract_braced(s, pos)
            s = f"{s[:idx]}sqrt({inner}){s[pos:]}"
        else:
            s = f"{s[:idx]}sqrt{s[pos:]}"
        limit -= 1
    return s


def _preprocess_expr(raw: str, allowed_vars: set[str]) -> str:
    s = raw.strip()
    if len(s) > MAX_EXPR_CHARS:
        raise _ExprParseError("too long")
    for ch in ("$", "\\(", "\\)", "\\[", "\\]", "\\left", "\\right", "\\,", "\\;", "\\!", "\\ "):
        s = s.replace(ch, " " if ch.startswith("\\") else "")
    s = re.sub(r"\\(ln|log|exp|sin|cos|tan|abs|pi)\b", r"\1", _expand_latex(s))
    for src, dst in (("\\cdot", "*"), ("\\times", "*"), ("\\div", "/"), ("−", "-"), ("–", "-"), ("×", "*"), ("·", "*"), ("÷", "/"), ("π", "pi"), ("^", "**"), ("{", "("), ("}", ")"), ("（", "("), ("）", ")")):
        s = s.replace(src, dst)
    tokens: list[tuple[str, str]] = []
    for m in _TOKEN_RE.finditer(s):
        kind, val = m.lastgroup or "", m.group(m.lastgroup or "")
        if kind == "BAD":
            raise _ExprParseError(val)
        if kind == "IDENT" and val not in _SAFE_FUNCS and val not in _SAFE_CONSTS and val not in allowed_vars:
            if len(val) > 1 and all(c in allowed_vars or c == "e" for c in val):
                tokens.extend(("IDENT", c) for c in val)
                continue
            raise _ExprParseError(val)
        tokens.append((kind, val))
    if not tokens:
        raise _ExprParseError("empty")
    norm: list[tuple[str, str]] = []
    i = 0
    while i < len(tokens):
        k, v = tokens[i]
        if k == "IDENT" and v in _SAFE_FUNCS and i + 1 < len(tokens) and tokens[i + 1][0] in ("IDENT", "NUMBER"):
            norm.extend([("IDENT", v), ("LPAREN", "("), tokens[i + 1], ("RPAREN", ")")])
            i += 2
        else:
            norm.append((k, v))
            i += 1
    out: list[str] = []
    for idx, (k, v) in enumerate(norm):
        if idx > 0:
            pk, pv = norm[idx - 1]
            if (pk == "NUMBER" and k in ("IDENT", "LPAREN")) or (pk == "RPAREN" and k in ("NUMBER", "IDENT", "LPAREN")) or (pk == "IDENT" and pv not in _SAFE_FUNCS and k in ("LPAREN", "IDENT", "NUMBER")):
                out.append("*")
        out.append(v)
    return "".join(out)


def _parse_ast(expr: str, allowed_vars: set[str]) -> ast.Expression:
    try:
        tree = ast.parse(_preprocess_expr(expr, allowed_vars), mode="eval")
    except SyntaxError as exc:
        raise _ExprParseError("syntax") from exc
    if sum(1 for _ in ast.walk(tree)) > MAX_AST_NODES:
        raise _ExprParseError("too complex")
    return tree


def _eval_ast(node: ast.AST, env: Mapping[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body, env)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise _ExprParseError("bad const")
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in env:
            return float(env[node.id])
        if node.id in _SAFE_CONSTS:
            return _SAFE_CONSTS[node.id]
        raise _ExprParseError(node.id)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        val = _eval_ast(node.operand, env)
        return val if isinstance(node.op, ast.UAdd) else -val
    if isinstance(node, ast.BinOp):
        left, right = _eval_ast(node.left, env), _eval_ast(node.right, env)
        fn = _BIN_OPS.get(type(node.op))
        if fn is not None:
            return fn(left, right)
        if isinstance(node.op, ast.Pow):
            if abs(right) > MAX_EXPONENT:
                raise OverflowError("exp limit")
            if left < 0.0 and not float(right).is_integer():
                raise ValueError("neg frac pow")
            return math.pow(left, right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _SAFE_FUNCS and not node.keywords:
        args = [_eval_ast(a, env) for a in node.args]
        if len(args) == 1 or (node.func.id == "log" and len(args) == 2):
            return float(_SAFE_FUNCS[node.func.id](*args))
    raise _ExprParseError("disallowed")


def _domain_points(variables: Sequence[str], domain: str) -> list[dict[str, float]] | None:
    grid = _DOMAIN_GRIDS.get(domain)
    if grid is None:
        return None
    pts: list[dict[str, float]] = []
    for i, val in enumerate(grid):
        sign = 1.0 if val >= 0 else -1.0
        pts.append({v: round(val * (1.0 + 0.13 * vi) + sign * (0.05 * vi + (0.03 * i if vi else 0.0)), 4) for vi, v in enumerate(variables)})
    return pts


def _safe_eval_point(tree: ast.Expression, pt: Mapping[str, float]) -> float | None:
    try:
        val = _eval_ast(tree, pt)
        return val if math.isfinite(val) else None
    except (ValueError, ZeroDivisionError, OverflowError):
        return None


def _equiv(stu: ast.Expression, ref: ast.Expression, pts: Sequence[Mapping[str, float]], rtol: float, atol: float, min_pts: int) -> tuple[bool, int, bool]:
    """Return (is_equivalent, valid_ref_points, student_had_domain_error). Never lowers min_pts."""
    matched = valid_ref = 0
    stu_dom_err = False
    for pt in pts:
        rv = _safe_eval_point(ref, pt)
        if rv is None:
            continue
        valid_ref += 1
        sv = _safe_eval_point(stu, pt)
        if sv is None:
            stu_dom_err = True
            continue
        if abs(sv - rv) <= atol + rtol * max(abs(sv), abs(rv)):
            matched += 1
    is_ok = valid_ref >= min_pts and not stu_dom_err and matched == valid_ref
    return is_ok, valid_ref, stu_dom_err


def _match_expr_list(
    stu_tree: ast.Expression, exprs: Sequence[Any], allowed: set[str], pts: Sequence[Mapping[str, float]], rtol: float, atol: float, min_pts: int
) -> tuple[bool, int, bool]:
    max_ref, any_dom_err = 0, False
    for expr in exprs:
        try:
            ok, vref, dom_err = _equiv(stu_tree, _parse_ast(str(expr), allowed), pts, rtol, atol, min_pts)
        except _ExprParseError:
            continue
        max_ref = max(max_ref, vref)
        any_dom_err = any_dom_err or dom_err
        if ok:
            return True, max_ref, False
    return False, max_ref, any_dom_err


def _grade_expr_equiv(contract: Mapping[str, Any], raw_answer: str) -> GradeResult:
    variables = [str(v) for v in (contract.get("variables") or ["x"]) if str(v)]
    allowed = set(variables)
    rtol, atol, min_pts = float(contract.get("rtol", 1e-6)), float(contract.get("atol", 1e-8)), max(1, int(contract.get("min_valid_points", 3)))
    if contract.get("test_points") is not None:
        pts = contract["test_points"]
    else:
        domain = str(contract.get("domain") or "real").strip().lower()
        pts = _domain_points(variables, domain)
        if pts is None:
            return _result("abstain", "unsupported_domain")

    cleaned = raw_answer.strip()
    if "=" in cleaned:
        lhs, _, rhs = cleaned.partition("=")
        if lhs.strip() not in {str(x).strip() for x in contract.get("allowed_lhs", ())} or "=" in rhs:
            return _result("abstain", "unexpected_equation")
        cleaned = rhs.strip()
    try:
        stu_tree = _parse_ast(cleaned, allowed)
    except _ExprParseError:
        return _result("abstain", "unparseable_expression")
    single = contract.get("target") or contract.get("expected_expr")
    targets = contract.get("targets") or ([single] if single else [])
    if not targets:
        return _result("abstain", "missing_target")

    ok, max_ref, stu_dom_err = _match_expr_list(stu_tree, targets, allowed, pts, rtol, atol, min_pts)
    if ok:
        return _result("pass", "expr_equivalent")
    for sig in contract.get("error_signatures", ()):
        if isinstance(sig, Mapping) and (sig.get("signature") or sig.get("code")):
            sig_name = str(sig.get("signature") or sig.get("code")).strip()
            sexprs = sig.get("exprs") or ([sig.get("expr") or sig.get("pattern")] if (sig.get("expr") or sig.get("pattern")) else [])
            matched, _, _ = _match_expr_list(stu_tree, sexprs, allowed, pts, rtol, atol, min_pts)
            if matched and sig_name:
                return _result("signature_error", "matched_error_signature", sig_name)
    if max_ref < min_pts:
        return _result("abstain", "insufficient_valid_eval_points")
    if stu_dom_err:
        return _result("abstain", "domain_evaluation_error")
    return _result("other_wrong", "expr_mismatch")


_UNIT_GROUPS: tuple[dict[str, float], ...] = (
    {"mm": 1e-3, "cm": 1e-2, "dm": 0.1, "m": 1.0, "km": 1e3},
    {"mg": 1e-6, "g": 1e-3, "kg": 1.0, "t": 1e3},
    {"ms": 1e-3, "s": 1.0, "sec": 1.0, "min": 60.0, "h": 3600.0, "hr": 3600.0},
    {"m/s": 1.0, "km/h": 1.0 / 3.6, "cm/s": 1e-2},
    {"m/s^2": 1.0, "cm/s^2": 0.01}, {"n": 1.0, "kn": 1e3}, {"j": 1.0, "kj": 1e3},
    {"rad": 1.0, "deg": math.pi / 180.0, "°": math.pi / 180.0}, {"%": 0.01, "": 1.0},
)
_NUM_UNIT_RE = re.compile(r"^\s*([+\-−]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?(?:\s*/\s*[+\-−]?\d+(?:\.\d+)?)?)\s*(.*?)\s*$")


def _norm_unit(u: str) -> str:
    return unicodedata.normalize("NFKC", u.strip()).replace("²", "^2").replace("³", "^3").replace("·", "*").replace(" ", "").lower()


def _convert_unit(val: float, src: str, dst: str, custom: Mapping[str, float] | None = None) -> tuple[float | None, str]:
    s, d = _norm_unit(src), _norm_unit(dst)
    if s == d:
        return val, "ok"
    if custom:
        cmap = {_norm_unit(k): float(v) for k, v in custom.items()}
        if s in cmap:
            return val * cmap[s], "ok"
    known = False
    for grp in _UNIT_GROUPS:
        if s in grp:
            known = True
            if d in grp:
                return val * (grp[s] / grp[d]), "ok"
    return (None, "incompatible_unit") if known else (None, "unknown_unit")


def _grade_numeric_unit(contract: Mapping[str, Any], raw_answer: str) -> GradeResult:
    if contract.get("expected_value") is None:
        return _result("abstain", "missing_expected_value")
    m = _NUM_UNIT_RE.match(raw_answer.strip())
    if not m:
        return _result("abstain", "unparseable_numeric")
    num_s, stu_unit = m.group(1).replace("−", "-").replace(" ", ""), m.group(2).strip()
    try:
        stu_val = (float(num_s.split("/", 1)[0]) / float(num_s.split("/", 1)[1])) if "/" in num_s else float(num_s)
    except (ValueError, ZeroDivisionError):
        return _result("abstain", "unparseable_numeric")
    if not math.isfinite(stu_val):
        return _result("abstain", "unparseable_numeric")
    exp_val = float(contract["expected_value"])
    exp_unit = str(contract.get("expected_unit") or contract.get("unit") or "")
    rtol, atol = float(contract.get("rtol", 1e-3)), float(contract.get("atol", contract.get("tolerance", 1e-6)))
    custom, sigs = contract.get("unit_conversions"), contract.get("error_signatures", ())
    if exp_unit and not stu_unit:
        for sig in sigs:
            if isinstance(sig, Mapping) and sig.get("missing_unit") and (sig.get("signature") or sig.get("code")):
                return _result("signature_error", "missing_unit_signature", str(sig.get("signature") or sig.get("code")))
        return _result("other_wrong", "missing_unit")
    conv, status = _convert_unit(stu_val, stu_unit, exp_unit, custom)
    if status == "unknown_unit":
        return _result("abstain", "unknown_unit")
    if conv is not None and abs(conv - exp_val) <= atol + rtol * abs(exp_val):
        return _result("pass", "numeric_unit_match")
    for sig in sigs:
        if not isinstance(sig, Mapping) or not (sig.get("signature") or sig.get("code")):
            continue
        sig_name, sunit = str(sig.get("signature") or sig.get("code")), str(sig.get("unit", exp_unit) or "")
        if "value" in sig:
            c2, st2 = _convert_unit(stu_val, stu_unit, sunit, custom)
            if st2 == "ok" and c2 is not None and abs(c2 - float(sig["value"])) <= atol + rtol * abs(float(sig["value"])):
                return _result("signature_error", "matched_numeric_signature", sig_name)
        elif sig.get("unit") and _norm_unit(stu_unit) == _norm_unit(sunit):
            return _result("signature_error", "matched_unit_signature", sig_name)
    return _result("other_wrong", "incompatible_unit" if status == "incompatible_unit" else "numeric_mismatch")


def _extract_mcq_keys(opts: Any) -> set[str] | None:
    if isinstance(opts, Mapping):
        keys = [str(k).strip().upper() for k in opts if str(k).strip()]
        return set(keys) if len(keys) == len(set(keys)) else None
    if isinstance(opts, Sequence) and not isinstance(opts, (str, bytes)):
        if opts and all(isinstance(it, Mapping) for it in opts):
            keys = [str(it.get("key", "")).strip().upper() for it in opts]
            if any(not k for k in keys) or len(keys) != len(set(keys)):
                return None
            return set(keys)
        return {chr(65 + i) for i in range(len(opts))}
    return None


def _grade_mcq_frozen(contract: Mapping[str, Any], raw_answer: str) -> GradeResult:
    valid_keys = _extract_mcq_keys(contract.get("options"))
    correct = str(contract.get("correct_key") or contract.get("correct_option") or "").strip().upper()
    if valid_keys is None or len(valid_keys) < 4 or correct not in valid_keys:
        return _result("abstain", "invalid_mcq_contract")
    choice = raw_answer.strip().upper()
    if choice not in valid_keys:
        return _result("abstain", "unparseable_mcq_choice")
    if choice == correct:
        return _result("pass", "mcq_correct")
    dist = {str(k).strip().upper(): str(v).strip() for k, v in (contract.get("distractor_signatures") or {}).items() if v}
    if choice in dist:
        return _result("signature_error", "mcq_distractor_signature", dist[choice])
    return _result("other_wrong", "mcq_wrong")


def _norm_material(text: str, case_sensitive: bool) -> str:
    s = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text.strip())).strip("。.;；,，!！?？")
    return s if case_sensitive else s.lower()


def _grade_material_exact(contract: Mapping[str, Any], raw_answer: str) -> GradeResult:
    cs, max_len = bool(contract.get("case_sensitive", False)), int(contract.get("max_length", 120))
    raw_acc = contract.get("accepted_answers") or contract.get("accepted_terms") or contract.get("synonyms") or ()
    accepted = {_norm_material(str(x), cs) for x in raw_acc if str(x).strip()}
    if not accepted:
        return _result("abstain", "missing_accepted_answers")
    norm = _norm_material(raw_answer, cs)
    if norm in {_norm_material(str(x), cs) for x in contract.get("ambiguous_answers", ()) if str(x).strip()}:
        return _result("abstain", "ambiguous_material_answer")
    if norm in accepted:
        return _result("pass", "material_exact_match")
    for sig in contract.get("error_signatures", ()):
        if isinstance(sig, Mapping) and (sig.get("signature") or sig.get("code")):
            sig_name = str(sig.get("signature") or sig.get("code"))
            if norm in {_norm_material(str(x), cs) for x in sig.get("answers", ()) if str(x).strip()}:
                return _result("signature_error", "material_error_signature", sig_name)
    if len(raw_answer.strip()) > max_len:
        return _result("abstain", "open_ended_response")
    return _result("other_wrong", "material_mismatch")


_HANDLERS = {"expr_equiv": _grade_expr_equiv, "numeric_unit": _grade_numeric_unit, "mcq_frozen": _grade_mcq_frozen, "material_exact": _grade_material_exact}


def grade_micro_check(private_grading_contract: Mapping[str, Any] | None, raw_answer: str | None) -> GradeResult:
    """Deterministic local micro-check grader (0 LLM). Never leaks contract answers."""
    if raw_answer is None or not str(raw_answer).strip():
        return _result("abstain", "empty_answer")
    if not isinstance(private_grading_contract, Mapping):
        return _result("abstain", "invalid_contract")
    ctype = str(private_grading_contract.get("kind") or private_grading_contract.get("type") or "").strip()
    fn = _HANDLERS.get(ctype)
    return fn(private_grading_contract, str(raw_answer)) if fn else _result("abstain", "unsupported_contract_type")
