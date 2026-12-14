"""Bind a symbolic check to a single, explicit problem stated in the source text."""

import ast
import re
import unicodedata
from decimal import Decimal

from pydantic import ValidationError

from .ai_tool_math import InvalidExpression, VerifyMathArgs, _parse

_FORMULA = r"[A-Za-z0-9(){}+*/^.,= _\\\-$|]+"
_REQUEST = re.compile(
    r"求导|[求算]高?阶?导数|[求算].{0,100}(?:导数|斜率|极值|最值|极限|积分|不定积分|相等)"
    r"|(?:验算|核对|验证|判断|证明|请问).{0,100}(?:等式|恒等|相等|成立|正确)"
    r"|解(?:下列|这个|方程)|计算(?!机)|化简|换算|等于多少|(?:^|[，, ])求(?:值|解|[A-Za-z0-9($])"
    r"|\b(?:differentiate|derivative\s+of|find the (?:derivative|limit|roots?|value)|solve|simplify|calculate|evaluate|"
    r"check (?:the )?(?:equation|equality)|is .{1,100} equal to)\b",
    re.I,
)
_MATH_CUE = re.compile(r"[0-9]|[=+*/^%∫√]|导数|斜率|方程|等式|恒等|极限|积分|极值|求导|化简|相等")
_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
_SYMBOLIC_IMPERATIVE = re.compile(
    r"^(?:求导|解方程|验算|核对等式|differentiate|solve|calculate|simplify)[。.!！?？]?$", re.I,
)
_PATTERNS = {
    "diff": (
        rf"(?:请|帮我|请帮我)?(?:对|给)?\s*(?:函数\s*)?({_FORMULA})\s*(?:关于\s*([a-z])\s*)?求导",
        rf"(?:请|帮我|请帮我)?(?:求|计算)\s*(?:函数\s*)?({_FORMULA})\s*的\s*(?:一阶)?导数(?:表达式)?",
        rf"(?:请)?求导\s*[: ]*({_FORMULA})",
        rf"({_FORMULA})\s*的(?:一阶)?导数(?:是多少|为多少|是什么)?",
        rf"(?:what is the |find the )?derivative of\s+({_FORMULA}?)(?:\s+with respect to\s+([a-z]))?",
        rf"differentiate\s+({_FORMULA}?)(?:\s+with respect to\s+([a-z]))?",
    ),
    "solve": (
        rf"(?:请|帮我|请帮我)?(?:解\s*(?:方程)?|求解|solve\s+)\s*[: ]*({_FORMULA})",
    ),
    "equals": (
        rf"(?:请|帮我|请帮我)?(?:验算|核对|验证|判断|证明)?\s*(?:等式|恒等式|check the equation)?"
        rf"\s*[: ]*({_FORMULA})(?:\s*(?:是否|能否)?(?:成立|正确|相等))?",
        rf"is\s+({_FORMULA})\s+equal to\s+({_FORMULA})",
    ),
    "simplify": (
        rf"(?:请|帮我|请帮我)?(?:计算|化简|求值|simplify|calculate|evaluate|what is)?\s*[: ]*({_FORMULA})(?:\s*等于多少)?",
    ),
}


def _statement(text: str) -> str:
    text = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+", lambda match: "^(" + match[0].translate(_SUPERSCRIPTS) + ")", text[:1400])
    text = unicodedata.normalize("NFKC", text).strip().rstrip("。.!！?？").rstrip()
    return text.translate(str.maketrans({"−": "-", "×": "*", "÷": "/", "·": "*"}))


def needs_math_verification(text: str) -> bool:
    text = _statement(text)
    # A learner reporting difficulty with a topic has supplied no operand.
    # Keep explicit requests, formulas and mixed turns on the verification path.
    if re.fullmatch(r"我(?:总是|一直|经常|还是|老是)?(?:不会|不懂|搞不懂|弄不懂|学不会|不擅长)"
                    r"(?:算|做)?[一-鿿]{0,16}(?:求导|解方程|化简|积分|求极限)(?:题|法)?", text):
        if not re.search(r"请|帮|验算|核对|计算|这道|这个|下列", text):
            return False
    if _SYMBOLIC_IMPERATIVE.fullmatch(text):
        return True
    if _REQUEST.search(text) and (_MATH_CUE.search(text) or re.search(r"\b[a-z]\b", text, re.I)):
        return True
    if re.search(r"导数|导函数|斜率|极限|极值|积分", text) and re.search(r"[=+*/^∫√]|\b[a-z]\b", text, re.I):
        return True
    if re.search(r"\d\s*(?:[+*/^%=-]|\.\d+\s*[+*/^%=-])", text):
        return True
    return bool(re.fullmatch(_FORMULA, text) and "=" in text)


def normalize_operand(text: str) -> str:
    text = _statement(text).strip().strip("$").strip()
    text = text.removeprefix(r"\(").removesuffix(r"\)").strip()
    text = re.sub(r"\\(?:left|right)\b", "", text)
    text = re.sub(r"\\(?:cdot|times)\b", "*", text)
    text = re.sub(r"\\(sin|cos|exp)\b", r"\1", text)
    text = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"((\1)/(\2))", text)
    text = re.sub(r"\^\{(-?\d+)\}", r"**\1", text).replace("^", "**")
    if re.search(r"/\s*[+-]?\d+(?:\.\d+)?\s*[A-DF-Za-df-z(]", text):
        raise InvalidExpression("请用括号明确分母范围")
    text = re.sub(r"(?<![\w.])(\d+(?:\.\d+)?)(?=[A-DF-Za-df-z(])", r"\1*", text)
    tree = _parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and type(node.value) is float:
            if Decimal(ast.get_source_segment(text, node)) != Decimal(str(node.value)):
                raise InvalidExpression("数值精度超出当前符号验算范围")
    return ast.unparse(tree)


def _safe_operands(operands: list[str]) -> set[str] | None:
    """Restrict publication to expressions with no hidden real-domain exclusions."""
    symbols: set[str] = set()
    for operand in operands:
        for node in ast.walk(_parse(operand)):
            if isinstance(node, ast.Call) and node.func.id not in ("sin", "cos", "exp"):
                return None
            if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.Pow)):
                if not isinstance(node.right, ast.Constant):
                    return None
                if isinstance(node.op, ast.Div) and node.right.value == 0:
                    return None
            if isinstance(node, ast.Name) and node.id not in ("sin", "cos", "exp", "E", "pi"):
                if len(node.id) != 1:
                    return None
                symbols.add(node.id)
    return symbols


def normalize_answer_operand(text: str, variable: str) -> str:
    operand = normalize_operand(text)
    symbols = _safe_operands([operand])
    if symbols is None or symbols - {variable}:
        raise InvalidExpression("参考答案含未声明变量或定义域限制")
    return operand


def math_problem(text: str) -> VerifyMathArgs | None:
    """Parse only whole requests. A model-selected subexpression cannot authorize release."""
    if len(text) > 1400 or not needs_math_verification(text):
        return None
    text = _statement(text)
    if text.endswith("=") and text.count("=") == 1:
        text = text[:-1].rstrip()
    for operation, patterns in _PATTERNS.items():
        for pattern in patterns:
            if not (match := re.fullmatch(pattern, text, re.I)):
                continue
            groups = match.groups()
            raw = groups[0].strip()
            explicit_variable = groups[1] if operation == "diff" and len(groups) == 2 else None
            if operation == "diff":
                function = re.fullmatch(rf"[A-Za-z]\(([a-z])\)\s*=\s*({_FORMULA})", raw)
                if function:
                    explicit_variable = explicit_variable or function[1]
                    raw = function[2]
            if operation in ("equals", "solve"):
                sides = groups if len(groups) == 2 else raw.split("=")
                if len(sides) != 2:
                    continue
            else:
                sides = (raw,)
            try:
                operands = [normalize_operand(side) for side in sides]
                symbols = _safe_operands(operands)
                if symbols is None or len(symbols) > 1:
                    return None
                variable = explicit_variable or next(iter(symbols), "x")
                if (explicit_variable and symbols - {variable}) or (operation == "solve" and not symbols):
                    return None
                if operation == "simplify" and symbols and not re.search(r"化简|\bsimplify\b", text, re.I):
                    return None
                if operation == "equals" and symbols and not re.search(
                    r"验算|核对|验证|判断|证明|成立|相等|正确|等式|equal|check", text, re.I,
                ):
                    return None
                return VerifyMathArgs(
                    operation=operation, expression=operands[0], variable=variable,
                    rhs=operands[1] if len(operands) == 2 else None, real_domain=operation == "solve",
                )
            except (InvalidExpression, ValidationError, ValueError):
                return None
    return None
