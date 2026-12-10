"""Deterministic checks for the two visualization fences emitted by the tutor."""

import ast
import json
import math
import re
from dataclasses import dataclass
from html.parser import HTMLParser

_MAX_SOURCE = 64 * 1024
_MATH_CHARS = re.compile(r"[a-zA-Z0-9_.+*/^(),\s-]+", re.ASCII)
_DECIMAL = re.compile(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")
_NAME = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")
_FUNCTIONS = dict.fromkeys(("sin", "cos", "tan", "exp", "log", "sqrt", "abs"), 1) | {"pow": 2}


@dataclass(frozen=True)
class VizIssue:
    code: str
    path: str
    message: str


def _number(value):
    if type(value) is int:
        return abs(value) <= int(float.fromhex("0x1.fffffffffffffp1023"))
    return type(value) is float and math.isfinite(value)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _objects(value):
    return isinstance(value, list) and bool(value) and all(isinstance(item, dict) for item in value)


def _safe_expression(value, parameters):
    if not isinstance(value, str) or not 0 < len(value) <= 256 or not _MATH_CHARS.fullmatch(value):
        return False
    if "**" in value or "//" in value:
        return False
    try:
        tree = ast.parse(value.strip().replace("^", "**"), mode="eval")
    except (SyntaxError, RecursionError):
        return False
    source = value.strip().replace("^", "**")
    allowed = (ast.Expression, ast.Load, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub,
               ast.Mult, ast.Div, ast.Pow, ast.UAdd, ast.USub)
    function_ids = {id(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    for node in ast.walk(tree):
        if isinstance(node, allowed):
            continue
        if isinstance(node, ast.Constant) and _number(node.value) and _DECIMAL.fullmatch(
            ast.get_source_segment(source, node) or "",
        ):
            continue
        if isinstance(node, ast.Name) and (id(node) in function_ids or node.id in parameters
                                           or node.id == "x" or node.id.lower() in {"pi", "e"}):
            continue
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and (
            _FUNCTIONS.get(node.func.id.lower()) == len(node.args) and not node.keywords
        ):
            continue
        return False
    # Python accepts a trailing comma in a call, whereas the runtime reads it as another argument.
    return not re.search(r",\s*\)", value)


def _matrix(scene):
    tokens = scene.get("tokens")
    if not isinstance(tokens, list) or not 1 <= len(tokens) <= 12 or not all(map(_text, tokens)):
        return "tokens", "提供 1 至 12 个非空字符串 token"
    widths = {}
    for key in ("q", "k", "v"):
        if key not in scene:
            continue
        matrix = scene[key]
        if not isinstance(matrix, list) or len(matrix) != len(tokens) or not all(
            isinstance(row, list) and row and all(map(_number, row)) for row in matrix
        ) or len({len(row) for row in matrix}) != 1:
            return key, "矩阵须使用有限数值，行数与 token 数一致，各行等宽"
        widths[key] = len(matrix[0])
    if "q" in widths and "k" in widths and widths["q"] != widths["k"]:
        return "k", "Q 与 K 的列数须一致"
    if "dk" in scene and (not _number(scene["dk"]) or scene["dk"] <= 0):
        return "dk", "dk 须为有限正数"
    if "explanation" in scene and not isinstance(scene["explanation"], str):
        return "explanation", "提供文本说明"
    return None


def _stepper(scene):
    nodes, steps = scene.get("nodes"), scene.get("steps")
    if not _objects(nodes) or any(not _text(node.get("id")) or not _text(node.get("label"))
                                  or not isinstance(node.get("role", ""), str) for node in nodes):
        return "nodes", "提供带 id 和 label 的节点"
    ids = {node["id"] for node in nodes}
    if len(ids) != len(nodes):
        return "nodes", "节点 id 须唯一"
    if not _objects(steps):
        return "steps", "至少提供一个步骤"
    for index, step in enumerate(steps):
        path = f"steps[{index}]"
        if not _text(step.get("title")) or not isinstance(step.get("description"), str):
            return path, "步骤须提供 title 和 description"
        active = step.get("activeNodes", [])
        if not isinstance(active, list) or any(not isinstance(key, str) or key not in ids for key in active):
            return f"{path}.activeNodes", "活动节点须引用已定义的 id"
        if "edge" in step:
            edge = step["edge"]
            if not isinstance(edge, dict) or not isinstance(edge.get("label", ""), str) or any(
                not isinstance(edge.get(key), str) or edge[key] not in ids for key in ("from", "to")
            ):
                return f"{path}.edge", "边的起止点须引用已定义的 id"
    return None


def _plot(scene):
    for key in ("xRange", "yRange"):
        if key in scene:
            bounds = scene[key]
            if (not isinstance(bounds, list) or len(bounds) != 2 or not all(map(_number, bounds))
                    or bounds[0] >= bounds[1]):
                return key, "坐标范围须由两个递增的有限值组成"
    params, curves = scene.get("params", []), scene.get("curves")
    if not isinstance(params, list) or any(not isinstance(param, dict) for param in params):
        return "params", "参数须为对象数组"
    names = set()
    for index, param in enumerate(params):
        name = param.get("name")
        if (not isinstance(name, str) or not _NAME.fullmatch(name) or name in names
                or name.lower() in {"x", "e", "pi", "__proto__", "constructor", "prototype", *_FUNCTIONS}
                or not _text(param.get("label"))):
            return f"params[{index}]", "参数须有唯一、非保留的变量名及 label"
        if not all(_number(param.get(key)) for key in ("min", "max", "step", "default")) or not (
            param["min"] < param["max"] and param["min"] <= param["default"] <= param["max"] and param["step"] > 0
        ):
            return f"params[{index}]", "参数范围须递增，步长须为正数，默认值须在范围内"
        names.add(name)
    if not _objects(curves):
        return "curves", "至少提供一条曲线"
    for index, curve in enumerate(curves):
        if not _text(curve.get("label")) or curve.get("color", "accent") not in ("accent", "secondary", "muted"):
            return f"curves[{index}]", "曲线须提供 label 和有效的可选色彩标记"
        if not _safe_expression(curve.get("expr"), names):
            return f"curves[{index}].expr", "只使用有限常数、已声明变量、算术和受支持的数学函数"
    return None


_SCENES = {"matrix-attention": _matrix, "stepper-flow": _stepper, "function-plot": _plot}


def _finite_json(value):
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
        elif type(item) in (int, float) and not _number(item):
            return False
    return True


def verify_viz_scene(source: str) -> list[VizIssue]:
    try:
        scene = json.loads(source) if len(source) <= _MAX_SOURCE else None
    except (ValueError, RecursionError):
        scene = None
    kind = scene.get("kind") if isinstance(scene, dict) else None
    if not isinstance(kind, str) or kind not in _SCENES:
        return [VizIssue("scene_kind", "kind", "提供受支持的 viz-scene JSON 对象与 kind")]
    if not _finite_json(scene):
        return [VizIssue("non_finite", "scene", "JSON 数值须有限")]
    if not _text(scene.get("title")) or not isinstance(scene.get("subtitle", ""), str):
        return [VizIssue("scene_schema", "title", "提供非空 title 和可选的文本 subtitle")]
    invalid = _SCENES[kind](scene)
    return [VizIssue("scene_schema", *invalid)] if invalid else []


_DARK_COLOR = r"#(?:000000|101010|111111|0f172a|111827|000|111)(?![\da-f])|\bblack\b"
_DARK_BACKGROUND = re.compile(rf"\bbackground(?:-color)?\s*:\s*[^;{{}}]*?(?:{_DARK_COLOR})", re.I)
_DARK_MEDIA = re.compile(r"@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)\s*$", re.I)
_DARK_SELECTOR = re.compile(
    r"\[\s*data-(?:theme\s*=\s*['\"]?(?:dark|night)|mn-light\s*=\s*['\"]?0)"
    r"['\"]?\s*\]|\.(?:dark|theme-dark|theme-night)(?![\w-])", re.I,
)
_CSS_TOKEN = re.compile(r"/\*[\s\S]*?\*/|'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|[{};]")
_CSS_IMPORT = re.compile(r"@import\b", re.I)
_CSS_URL = re.compile(r"\burl\(\s*(?:'([^']*)'|\"([^\"]*)\"|([^)]*))\)", re.I)
_EMBEDDED_IMAGE = re.compile(r"data:image/[a-z0-9.+-]+[;,]", re.I)


def _offline_reference(value):
    value = (value or "").strip()
    return not value or value.startswith("#") or _EMBEDDED_IMAGE.match(value) is not None


def _dark_css(css):
    scopes = [False]
    start = 0
    for token in _CSS_TOKEN.finditer(css):
        delimiter = token.group()
        if delimiter not in ("{", "}", ";"):
            continue
        part = css[start:token.start()].strip()
        start = token.end()
        if delimiter == "{":
            dark_selector = not part.startswith("@") and all(
                _DARK_SELECTOR.search(re.sub(r":[\w-]+\([^)]*\)", "", selector)) for selector in part.split(",")
            )
            scopes.append(bool(scopes[-1] or _DARK_MEDIA.fullmatch(part) or dark_selector))
            continue
        if not scopes[-1] and _DARK_BACKGROUND.search(part):
            return True
        if delimiter == "}" and len(scopes) > 1:
            scopes.pop()
    return not scopes[-1] and bool(_DARK_BACKGROUND.search(css[start:]))


_BRACKETS = {"(": ")", "[": "]", "{": "}"}
_JS_LEXEME = re.compile(r"//[^\n]*|/\*[\s\S]*?\*/|[A-Za-z_$][\w$]*|=>|&&|\|\||\?\?|[^\s]")
_REGEX_LITERAL = re.compile(r"/(?:\\[^\n]|\[(?:\\[^\n]|[^\]\\\n])*\]|[^/\[\\\n])+/[a-z]*")
_REGEX_PREVIOUS = {"", "=", "(", "[", "{", ":", ",", "!", "?", ";", "return", "=>", "&&", "||", "??", "case", "throw"}


def _balanced_script(code):
    stack = []
    position = 0
    quote = previous = ""
    while position < len(code):
        char = code[position]
        if quote:
            if char == "\\":
                position += 3 if code[position + 1:position + 3] == "\r\n" else 2
                continue
            if char == quote:
                quote, previous = "", "string"
            elif quote == "`" and code.startswith("${", position):
                stack.append("template")
                quote, previous = "", "{"
                position += 2
                continue
            elif char in "\r\n" and quote != "`":
                return False
            position += 1
            continue
        token = _JS_LEXEME.search(code, position)
        if not token:
            break
        char = token.group()
        position = token.end()
        if char.startswith(("//", "/*")):
            continue
        if char == "/" and code.startswith("/*", token.start()):
            return False
        if char == "/" and previous in _REGEX_PREVIOUS:
            literal = _REGEX_LITERAL.match(code, token.start())
            if literal:
                position, previous = literal.end(), "string"
                continue
        if char in ("'", '"', "`"):
            quote = char
        elif char in _BRACKETS:
            stack.append(_BRACKETS[char])
        elif char in _BRACKETS.values():
            if not stack:
                return False
            expected = stack.pop()
            if expected == "template" and char == "}":
                quote = "`"
            elif char != expected:
                return False
        previous = char
    return not stack and not quote


_VOID_TAGS = set("area base br col embed hr img input link meta param source track wbr".split())
_RAW_TAGS = {"script", "style"}
_JS_EXTERNAL = re.compile(r"\b(?:fetch|import)\s*\(|\b(?:XMLHttpRequest|WebSocket|EventSource)\s*\(", re.I)


class _CanvasHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.issues = []
        self.has_canvas = False

    def report(self, code, message):
        self.issues.append(VizIssue(code, f"HTML line {self.getpos()[0]}", message))

    def check_css(self, css):
        stripped = re.sub(r"/\*[\s\S]*?\*/", "", css)
        if _CSS_IMPORT.search(stripped) or any(not _offline_reference(next(
            (group for group in match.groups() if group is not None), "",
        )) for match in _CSS_URL.finditer(stripped)):
            self.report("external_asset", "移除 CSS 外部资源引用")
        if _dark_css(stripped):
            self.report("dark_background", "使用主题变量或透明背景，硬编码深色背景须限定在深色主题内")

    def check_tag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"link", "iframe", "object", "embed", "base"} or tag == "script" and "src" in attrs:
            self.report("external_asset", "移除外部资源标签，使用自包含代码")
        elif any(not _offline_reference(attrs.get(name)) for name in ("src", "href", "xlink:href", "poster")) or any(
            attrs.get(name) for name in ("srcset", "imagesrcset", "ping")
        ):
            self.report("external_asset", "资源只允许引用同一画板的片段或内嵌图片")
        if tag == "script" and (attrs.get("type") or "").strip().lower() not in (
            "", "text/javascript", "application/javascript", "text/ecmascript",
        ):
            self.report("script_type", "使用内联经典 JavaScript")
        if "style" in attrs:
            self.check_css(attrs["style"] or "")
        if attrs.get("bgcolor") and re.fullmatch(_DARK_COLOR, attrs["bgcolor"].strip(), re.I):
            self.report("dark_background", "使用主题变量或透明背景")
        self.has_canvas |= tag in {"svg", "canvas", "script", "style"}

    def handle_starttag(self, tag, attrs):
        self.check_tag(tag, attrs)
        if tag not in _VOID_TAGS:
            self.stack.append(tag)
        if tag == "style":
            self.set_cdata_mode(tag)

    def handle_startendtag(self, tag, attrs):
        self.check_tag(tag, attrs)
        if tag in _RAW_TAGS:
            self.report("html_tags", "script 和 style 须使用成对标签")

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.report("html_tags", "HTML 标签须按顺序闭合")
        else:
            self.stack.pop()

    def handle_data(self, data):
        if not self.stack:
            return
        if self.stack[-1] == "style":
            self.check_css(data)
        elif self.stack[-1] == "script":
            if not _balanced_script(data):
                self.report("js_balance", "闭合 JavaScript 括号、字符串和注释")
            if _JS_EXTERNAL.search(data):
                self.report("external_asset", "移除 JavaScript 网络请求与动态导入")


def verify_interactive_html(source: str) -> list[VizIssue]:
    if not source.strip() or len(source) > _MAX_SOURCE:
        return [VizIssue("html_size", "HTML", "提供非空且不超过 64 Ki 字符的自包含画板")]
    parser = _CanvasHTML()
    try:
        parser.feed(source)
        parser.close()
    except (AssertionError, ValueError):
        parser.report("html_tags", "修正无效的 HTML 声明或标签")
    if parser.stack or parser.rawdata:
        parser.report("html_tags", "补全未闭合的 HTML、script 或 style 标签")
    if not parser.has_canvas:
        parser.report("html_content", "提供 SVG、画布、样式或脚本")
    return parser.issues


_OPEN_FENCE = re.compile(r"(?m)^ {0,3}(`{3,}|~{3,})[ \t]*([^\r\n]*)\r?$")
_VALIDATORS = {"viz-scene": verify_viz_scene, "interactive-html": verify_interactive_html}
_HTML_MARKER = re.compile(r"<(?:canvas|svg|script)\b", re.I)


@dataclass(frozen=True)
class VizBlock:
    start: int
    end: int
    kind: str
    issues: list[VizIssue]


def find_viz_blocks(answer: str) -> list[VizBlock]:
    blocks = []
    offset = 0
    while opening := _OPEN_FENCE.search(answer, offset):
        marker, info = opening.group(1, 2)
        closing = re.compile(rf"(?m)^ {{0,3}}{marker[0]}{{{len(marker)},}}[ \t]*\r?$").search(
            answer, opening.end(),
        )
        offset = closing.end() if closing else len(answer)
        words = info.lower().split()
        kind = words[0] if words else ""
        content = answer[opening.end():closing.start() if closing else offset]
        if kind == "viz-html" or kind == "html" and _HTML_MARKER.search(content):
            kind = "interactive-html"
        if kind in _VALIDATORS:
            issues = _VALIDATORS[kind](content) if closing else [
                VizIssue("unclosed_fence", kind, "闭合 Markdown 可视化代码围栏"),
            ]
            blocks.append(VizBlock(opening.start(), offset, kind, issues))
    return blocks
