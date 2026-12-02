"""入库清洗层（决策 §19）：只删装饰，不改事实、不删句子。

硬约束（实现与测试共同遵守）：

1. **不删句子**：本模块不做分词、断句、同义替换或摘要；除“纯装饰行”和跨页重复的
   短页眉/页脚行外，其余文本逐字保留（含标点、编号、术语、表格与列表缩进）。
2. **不改事实**：数字、单位与语义符号不重写；行内箭头 ``x → 0``、``≤``、``±`` 等
   保留，仅在行首/行尾作为装饰标记时才删除；几何记号 ``△ABC``、``◇ABCD`` 不做行首
   切割（其后紧跟 ASCII 字母/数字时视为内容）。
3. **白名单原样保留**：围栏代码块（``` / ~~~）、行内代码、行内/块公式
   （``$...$``、``$$...$$``、``\\(...\\)``、``\\[...\\]``）、表格竖线与编号。
4. **未识别字形**：``□`` (U+25A1) 与替换符 ``�`` (U+FFFD) 不删除，替换为
   ``⟦?⟧`` 并计数，同时在 stats 里记录位置（资料体检可点开定位）。

对外接口：

- ``clean_text(text) -> (clean_text, stats)``：单段/整篇文本；含换页符 ``\\f``
  时按页检测页眉页脚。
- ``clean_pages(pages) -> (pages, stats)``：入库解析后的分页文本，保留
  ``locator`` / ``warnings`` / ``source`` 供切片定位。

5. **数学内容白名单（P0）**：希腊字母（α–ω/Α–Ω）、数学运算符与关系
   （× ÷ ± ∓ ≤ ≥ ≠ ≈ ∞ ∑ ∏ ∫ √ ∂ ∇ ∈ ∉ ⊂ ⊃ ∪ ∩ ° ′ ″ − ⋅ …）、数学箭头
   （→ ← ↔ ⇒ ⇔ ↑ ↓）与上下标在任何位置都不按装饰删除；行内/块公式（$…$、$$…$$、
   反斜杠括号与方括号定界）整段原样保留，跨行 $$/反斜杠方括号块同样保护。
   清洗曾误删 `(ε)`、`(ω)`、`(Ω)`、`(°)`、`(∀)` 与行首/行尾数学箭头，此为 P0 回归点。

stats 键：``removed_emoji``、``removed_decor``、``removed_headers``、
``unknown_glyphs``、``chars_before``、``chars_after``；另含 ``unknown_positions``
（最多 200 条 ``{page, line, column, glyph}``，供资料体检定位）。

``removed_emoji`` 按被删除的 emoji 字符数计（颜文字按 1 处计）；
``removed_decor`` 按被删除的装饰字符数计（纯装饰行按 1 处计），零宽字符也计入；
``removed_headers`` 按被删除的页眉/页脚/页码行数计。
"""

from __future__ import annotations

import math
import re
from collections import Counter

from .parsing import ParsedPage

__all__ = ["UNKNOWN_MARK", "clean_text", "clean_pages"]

UNKNOWN_MARK = "⟦?⟧"
MAX_POSITIONS = 200
HEADER_EDGE_LINES = 2
HEADER_MIN_PAGES = 3
HEADER_RATIO = 0.6
MAX_EDGE_LINE_LEN = 60

# ---------------------------------------------------------------- 字符分类

# Unicode 表情区：emoji/象形/交通/补充符号、区域旗帜、变体选择符、ZWJ/keycap、肤色。
_EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF"
    "\U00002600-\U000026FF"
    "\U00002700-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\U0000FE0E\U0000FE0F"
    "\U0000200D\U000020E3"
    "\U0001F3FB-\U0001F3FF]"
)
# 勾选/叉号可能承载判分语义，不按 emoji 删除。
_EMOJI_KEEP = frozenset("✓✔✗✘")
_ZERO_WIDTH_RE = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad]")
_UNKNOWN_RE = re.compile("[□\ufffd]")
# 数学内容白名单（P0）：希腊字母、运算符/关系、数学箭头、上下标、度分秒等。
_MATH_CHAR_RE = re.compile(
    "[\u0370-\u03FF"              # 希腊字母 α–ω / Α–Ω
    "\u00B0\u00B1\u00D7\u00F7"  # ° ± × ÷
    "\u2032\u2033"                 # ′ ″
    "\u2070-\u209F"                # 上下标 ⁰¹²…/₀₁₂…
    "\u02B0-\u02FF"                # 修饰字母 ᵃᵇ
    "\u2190-\u21FF"                # 箭头区（数学箭头）
    "\u2200-\u22FF"                # 数学运算符 ∑∫≤≥≠∞∂∇∈…
    "\u2A00-\u2AFF]"               # 补充数学运算符
)
# 颜文字特征字符：希腊字母/度号/数学箭头也可能是数学内容，不能单独当表情特征。
_KAOMOJI_SIGNATURE = frozenset("´`・･︵︶╯╰╭╮ノﾉヽゝ丿ツʖಠ益皿ㅂ◕◡‿ᴗᵕﾟ｡♡♥^_~")

# 颜文字：括号包裹、无 ASCII/汉字、含“表情特征字符”的短片段。
_KAOMOJI_RE = re.compile(r"[（(][^（()）\n]{1,24}[)）]")
_SHRUG_RE = re.compile(r"¯\\+_+\(ツ\)[_/]+¯")
_FACE_CHARS = frozenset("ωΩ°∀◕◡‿ツεзಠ益皿ㅂᵕᴗﾟ｡︵︶╯╰╭╮ノﾉ丿ヽゝ☆★♡♥❀✿^_")
_KAOMOJI_EXTRA = frozenset(
    "()（）[]【】<>《》{}｛｝^_~～-ー=＝+＋*＊/／\\|｜.,，。・･:：;；'\"＇＂`｀"
)

# 明确装饰（星星、花饰、指向标记等），任何位置都可删。
_STRONG_DECOR = frozenset(
    "★☆✦✧✩✪✫✬✭✮✯✰✱✲✳✴✵✶✷✸✹✺✻✼✽✾✿❀❁❂❃❖❥❦❧"
    "♪♫♬♩☛☞☜☝✎✏✐✑✒※〓"
    "➤➢➣➥➦➧➨➩➪➫➬➭➮➯➱➲➳➵➸➺➻➼➽➾"
)
# 几何形状可能出现在几何记号里（△ABC、◇ABCD），只在行首行尾或连续装饰时删除。
# 装饰性实心形状（★☆◆■●▲ 一类）可删；空心 △▽○◎◊◇⊙ 可能承载几何/数学语义，保留。
_DECOR_SHAPES = frozenset("■▲▼●◉◆◈")
_MATH_SHAPES = frozenset("△▽○◎◊◇⊙")
_SHAPES = _DECOR_SHAPES | _MATH_SHAPES
# 装饰箭头可删；数学箭头（→←↑↓↔↕⇒⇔ 及长箭头）在任何位置保留。
_DECOR_ARROWS = frozenset("➔➜➝➞➟➠➡⬅⬆⬇⬉⬊⬋⬌")
_MATH_ARROWS = frozenset("→←↑↓↔↕⇒⇔⟹⟸⟶⟵")
_ARROWS = _DECOR_ARROWS | _MATH_ARROWS
_BULLETS = frozenset("•▪▫‣⁃◦∙·")
_BULLET_MID = frozenset("•▪▫‣⁃◦")
_DIAGRAM = frozenset(
    "─━│┃┄┅┆┇┈┉┊┋┌┍┎┏┐┑┒┓└┕┖┗┘┙┚┛├┝┞┟┠┡┢┣┤┥┦┧┨┩┪┫"
    "┬┭┮┯┰┱┲┳┴┵┶┷┸┹┺┻┼┽┾┿╀╁╂╃╄╅╆╇╈╉╊╋╭╮╯╰"
    "═║╒╓╔╕╖╗╘╙╚╛╜╝╞╟╠╡╢╣╤╥╦╧╨╩╪╫╬▬▭▰▱︵︶"
)
_MARKERS = _STRONG_DECOR | _DECOR_SHAPES | _DECOR_ARROWS | _BULLETS
_MARKER_CLASS = re.escape("".join(sorted(_MARKERS)))
_DIAGRAM_CLASS = re.escape("".join(sorted(_DIAGRAM)))
_SHAPE_CLASS = re.escape("".join(sorted(_DECOR_SHAPES)))
_STRONG_RE = re.compile("[" + re.escape("".join(sorted(_STRONG_DECOR))) + "]+")
_SHAPE_RE = re.compile("[" + _SHAPE_CLASS + "]")
_SHAPE_RUN_RE = re.compile("[" + _SHAPE_CLASS + "]{2,}")
_BULLET_MID_RE = re.compile("[" + re.escape("".join(sorted(_BULLET_MID))) + "]")
# 颜文字残留的动作符号（如掀桌 ┻━┻、摆手 ╯︵）整段删除。
_ACTION_MARK_RE = re.compile(r"[╯╰╭╮ノヽ]?[︵︶]?[ \t]*[┻┳][━─┃│┻┳]{2,}")
# 制表符表格的边框线（含转角/交叉）属于结构，不按装饰删除。
_BOX_JUNCTION = frozenset("┌┬┐├┼┤└┴┘╔╦╗╠╬╣╚╩╝╒╤╕╞╪╡╘╧╛╓╥╖╟╫╢╙╨╜")
_TRAILING_RE = re.compile(
    r"[ \t]*(?:(?:[" + _MARKER_CLASS + r"]+|[ \t]*[" + _DIAGRAM_CLASS + r"]+)[ \t]*)+$"
)
# 框线表格行（首尾都是制表符）不删行尾框线，避免破坏表格结构。
_TRAILING_ROW_RE = re.compile(
    r"[ \t]*(?:[" + _MARKER_CLASS + r"]+[ \t]*)+$"
)
_ASCII_ALNUM_RE = re.compile(r"[0-9A-Za-z]")
# 删除行内装饰后收拢其留下的多余空格（不碰行首缩进）。
_INTERIOR_SPACES_RE = re.compile(r"(?<=\S)[ \t]{2,}")

_SENTENCE_END_RE = re.compile(r"[。！？!?；;：:，,、]$")
_PAGE_NUMBER_RE = re.compile(
    r"^(?:[-—–·\s]*\d{1,4}[-—–·\s]*"
    r"|第\s*\d{1,4}\s*页(?:\s*[/，,]?\s*共\s*\d{1,4}\s*页)?"
    r"|(?:page|p\.?)\s*\d{1,4}(?:\s*(?:of|/)\s*\d{1,4})?)$",
    re.IGNORECASE,
)

# 公式/代码白名单：先换成私用区占位符，净化结束后原样还原。
_FENCE_OPEN_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")
_FENCE_CLOSE_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})[ \t]*$")
_INLINE_RE = re.compile(
    r"`[^`\n]{1,400}`"
    r"|\$\$[^$\n]{1,1000}\$\$"
    r"|\$[^$\n]{1,400}\$"
    r"|\\\([^\n]{1,400}?\\\)"
    r"|\\\[[^\n]{1,400}?\\\]"
)


def _new_stats() -> dict:
    return {
        "removed_emoji": 0,
        "removed_decor": 0,
        "removed_headers": 0,
        "unknown_glyphs": 0,
        "chars_before": 0,
        "chars_after": 0,
        "unknown_positions": [],
    }


def _bump(stats: dict, key: str, amount: int = 1) -> None:
    stats[key] += amount


def _token(tokens: dict, value: str) -> str:
    key = f"\ue000{len(tokens)}\ue001"
    tokens[key] = value
    return key


_MATH_BLOCKS = (("$$", "$$"), ("\\[", "\\]"))


def _math_block_open(line: str):
    """识别跨行数学块起始：行首 $$ 或反斜杠方括号（单行内已闭合的交给行内正则）。"""
    stripped = line.strip()
    for opening, closing in _MATH_BLOCKS:
        if not stripped.startswith(opening):
            continue
        if closing in stripped[len(opening):]:
            return None
        return opening, closing
    return None


def _protect(text: str) -> tuple[str, dict]:
    """把围栏代码块、多行公式块、行内代码与公式换成占位符。"""
    tokens: dict[str, str] = {}
    lines = text.split("\n")
    output: list[str] = []
    index = 0
    while index < len(lines):
        opening = _FENCE_OPEN_RE.match(lines[index])
        if opening:
            marker = opening.group(1)
            block = [lines[index]]
            index += 1
            while index < len(lines):
                block.append(lines[index])
                closing = _FENCE_CLOSE_RE.match(lines[index])
                if (closing and closing.group(1)[0] == marker[0]
                        and len(closing.group(1)) >= len(marker)):
                    index += 1
                    break
                index += 1
            output.append(_token(tokens, "\n".join(block)))
            continue
        block_delimiters = _math_block_open(lines[index])
        if block_delimiters:
            closing = block_delimiters[1]
            block = [lines[index]]
            index += 1
            while index < len(lines):
                block.append(lines[index])
                if closing in lines[index]:
                    index += 1
                    break
                index += 1
            output.append(_token(tokens, "\n".join(block)))
            continue
        output.append(lines[index])
        index += 1
    text = _INLINE_RE.sub(lambda match: _token(tokens, match.group(0)), "\n".join(output))
    return text, tokens


def _restore(text: str, tokens: dict) -> str:
    for key, value in tokens.items():
        text = text.replace(key, value)
    return text


# ---------------------------------------------------------------- 颜文字/emoji


def _kaomoji_char_ok(char: str) -> bool:
    code = ord(char)
    return (
        char in _KAOMOJI_EXTRA
        or char in _FACE_CHARS
        or char in " _-"
        or 0x0300 <= code <= 0x036F   # 组合附加符号
        or 0x0370 <= code <= 0x03FF   # 希腊字母
        or 0x0400 <= code <= 0x04FF   # 西里尔字母
        or 0x2190 <= code <= 0x21FF   # 箭头
        or 0x2500 <= code <= 0x27BF   # 制表/几何/杂项符号
        or 0x2B00 <= code <= 0x2BFF
        or 0x3040 <= code <= 0x30FF   # 日文假名
        or 0xFE00 <= code <= 0xFE0F
        or 0xFF61 <= code <= 0xFF9F   # 半角假名
        or code == 0x3000
    )


def _is_kaomoji(span: str) -> bool:
    inner = span[1:-1]
    if not inner or len(inner) > 24:
        return False
    if re.search(r"[0-9A-Za-z\u4e00-\u9fff]", inner):
        return False
    if _MATH_CHAR_RE.search(inner) and not any(
            char in _KAOMOJI_SIGNATURE for char in inner):
        return False  # （ε）/（ω）/（°）/（∀）等数学括号内容不按颜文字删除
    if not any(char in _FACE_CHARS for char in inner):
        return False
    return all(_kaomoji_char_ok(char) for char in inner)


def _remove_kaomoji(line: str, stats: dict) -> str:
    def replace(match: re.Match) -> str:
        span = match.group(0)
        if not _is_kaomoji(span):
            return span
        _bump(stats, "removed_emoji")
        return ""

    line = _KAOMOJI_RE.sub(replace, line)

    def shrug(match: re.Match) -> str:
        _bump(stats, "removed_emoji")
        return ""

    line = _SHRUG_RE.sub(shrug, line)

    def action(match: re.Match) -> str:
        _bump(stats, "removed_emoji")
        return ""

    if _is_box_border(line):
        return line
    return _ACTION_MARK_RE.sub(action, line)


def _remove_emoji(line: str, stats: dict) -> str:
    def replace(match: re.Match) -> str:
        char = match.group(0)
        if char in _EMOJI_KEEP:
            return char
        _bump(stats, "removed_emoji")
        return ""

    return _EMOJI_RE.sub(replace, line)


# ---------------------------------------------------------------- 装饰/零宽


def _is_box_border(line: str) -> bool:
    stripped = line.strip()
    return (len(stripped) >= 3 and any(char in _BOX_JUNCTION for char in stripped)
            and all(char in _DIAGRAM or char.isspace() for char in stripped))


def _strip_leading(line: str, stats: dict) -> str:
    """只删除行首的项目符号/装饰标记，保留列表缩进、框线表格与内容。"""
    if _is_box_border(line):
        return line
    length = len(line)
    cursor = 0
    removed = 0
    while True:
        while cursor < length and line[cursor] in " \t":
            cursor += 1
        if cursor >= length:
            break
        char = line[cursor]
        if char in _STRONG_DECOR:
            while cursor < length and line[cursor] in _STRONG_DECOR:
                cursor += 1
                removed += 1
            continue
        if char in _BULLETS:
            end = cursor
            while end < length and line[end] in _BULLETS:
                end += 1
            if end >= length or line[end] in " \t":
                removed += end - cursor
                cursor = end
                continue
            break
        if char in _DECOR_SHAPES or char in _DECOR_ARROWS:
            end = cursor
            group = _DECOR_SHAPES if char in _DECOR_SHAPES else _DECOR_ARROWS
            while end < length and line[end] in group:
                end += 1
            following = line[end] if end < length else ""
            # 几何/箭头后紧跟 ASCII 字母数字时视为内容（△ABC、x→0），不按装饰处理。
            if end >= length or following in " \t" or not _ASCII_ALNUM_RE.match(following):
                removed += end - cursor
                cursor = end
                continue
            break
        if char in _DIAGRAM:
            end = cursor
            while end < length and line[end] in _DIAGRAM:
                end += 1
            if end - cursor >= 2 and (end >= length or line[end] in " \t"):
                removed += end - cursor
                cursor = end
                continue
            break
        break
    if not removed:
        return line
    _bump(stats, "removed_decor", removed)
    return line[cursor:]


def _strip_trailing(line: str, stats: dict) -> str:
    def replace(match: re.Match) -> str:
        _bump(stats, "removed_decor", sum(1 for char in match.group(0) if not char.isspace()))
        return ""

    stripped = line.rstrip(" \t")
    # 框线表格行保留右侧竖线，只清理其后真正的装饰标记。
    pattern = _TRAILING_ROW_RE if stripped[:1] in _DIAGRAM and len(stripped) > 1 else _TRAILING_RE
    result = pattern.sub(replace, stripped)
    return result.rstrip(" \t")


def _is_pure_decoration(line: str) -> bool:
    if _is_box_border(line):
        return False
    stripped = line.strip()
    return bool(stripped) and all(
        char in _MARKERS or char in _DIAGRAM or char.isspace() for char in stripped
    )


def _strip_interior_shapes(line: str, stats: dict) -> str:
    """删除正文中的装饰形状；紧邻 ASCII 字母数字时按几何/数学记号保留。"""

    def replace(match: re.Match) -> str:
        start = match.start()
        before = line[start - 1] if start else ""
        after = line[start + 1] if start + 1 < len(line) else ""
        if _ASCII_ALNUM_RE.match(before) or _ASCII_ALNUM_RE.match(after):
            return match.group(0)
        _bump(stats, "removed_decor")
        return ""

    return _SHAPE_RE.sub(replace, line)


def _strip_line(line: str, stats: dict) -> str:
    if not line.strip():
        return ""
    before = stats["removed_decor"]
    line = _strip_leading(line, stats)
    if not line.strip():
        return ""
    line = _strip_trailing(line, stats)
    if not line.strip():
        return ""
    if _is_pure_decoration(line):
        _bump(stats, "removed_decor")
        return ""

    def remove(match: re.Match) -> str:
        _bump(stats, "removed_decor", len(match.group(0)))
        return ""

    line = _STRONG_RE.sub(remove, line)
    line = _SHAPE_RUN_RE.sub(remove, line)
    line = _strip_interior_shapes(line, stats)
    line = _BULLET_MID_RE.sub(remove, line)
    if stats["removed_decor"] > before:
        line = _INTERIOR_SPACES_RE.sub(" ", line)
    return line.rstrip(" \t")


def _prepare_page(text: str, stats: dict) -> tuple[list[str], dict]:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u3000", " ")
    text, tokens = _protect(text)
    lines = []
    for raw_line in text.split("\n"):
        line = _ZERO_WIDTH_RE.sub(
            lambda match: (_bump(stats, "removed_decor"), "")[1], raw_line)
        line = _remove_kaomoji(line, stats)
        line = _strip_line(line, stats)
        line = _remove_emoji(line, stats)
        lines.append(line.rstrip(" \t"))
    return lines, tokens


# ---------------------------------------------------------------- 页眉页脚


def _squash(line: str) -> str:
    return re.sub(r"\s+", "", line)


def _edge_lines(lines: list[str]) -> list[str]:
    nonblank = [line.strip() for line in lines if line.strip()]
    return nonblank[:HEADER_EDGE_LINES] + nonblank[-HEADER_EDGE_LINES:]


def _candidate_edge_line(line: str) -> bool:
    return bool(line) and len(line) <= MAX_EDGE_LINE_LEN and not _SENTENCE_END_RE.search(line)


def _repeated_edges(prepared: list[tuple[list[str], dict]], page_count: int) -> set[str]:
    if page_count < HEADER_MIN_PAGES:
        return set()
    threshold = max(HEADER_MIN_PAGES, math.ceil(page_count * HEADER_RATIO))
    counter: Counter[str] = Counter()
    for lines, _ in prepared:
        for line in set(_edge_lines(lines)):
            if _candidate_edge_line(line):
                counter[_squash(line)] += 1
    return {key for key, count in counter.items() if key and count >= threshold}


def _drop_edges(lines: list[str], repeated: set[str], page_count: int,
                stats: dict) -> list[str]:
    nonblank = [index for index, line in enumerate(lines) if line.strip()]
    if not nonblank:
        return lines
    edge = set(nonblank[:HEADER_EDGE_LINES]) | set(nonblank[-HEADER_EDGE_LINES:])
    kept: list[str] = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if index in edge and _candidate_edge_line(stripped):
            page_number = page_count >= 2 and _PAGE_NUMBER_RE.match(stripped)
            if _squash(stripped) in repeated or page_number:
                _bump(stats, "removed_headers")
                continue
        kept.append(line)
    return kept


# ---------------------------------------------------------------- 收尾


def _compress_blank(lines: list[str]) -> list[str]:
    """连续空行压缩为一个空行，并去掉首尾空行。"""
    result: list[str] = []
    pending_blank = False
    for line in lines:
        if line.strip():
            if pending_blank and result:
                result.append("")
            pending_blank = False
            result.append(line)
        else:
            pending_blank = True
    return result


def _mark_unknown(text: str, page_no: int, stats: dict) -> str:
    count = 0
    positions = stats["unknown_positions"]
    pieces: list[str] = []
    last = 0
    for match in _UNKNOWN_RE.finditer(text):
        count += 1
        if len(positions) < MAX_POSITIONS:
            line_no = text.count("\n", 0, match.start()) + 1
            column = match.start() - text.rfind("\n", 0, match.start())
            positions.append({"page": page_no, "line": line_no,
                              "column": column, "glyph": match.group(0)})
        pieces.append(text[last:match.start()])
        pieces.append(UNKNOWN_MARK)
        last = match.end()
    _bump(stats, "unknown_glyphs", count)
    if not count:
        return text
    pieces.append(text[last:])
    return "".join(pieces)


def _page_text(lines: list[str], tokens: dict, page_no: int, stats: dict) -> str:
    text = "\n".join(_compress_blank(lines))
    text = _restore(text, tokens)
    return _mark_unknown(text, page_no, stats)


# ---------------------------------------------------------------- 公共接口


def clean_pages(pages: list[ParsedPage]) -> tuple[list[ParsedPage], dict]:
    """清洗入库解析后的分页正文，保留每页 locator/warnings/source。"""
    stats = _new_stats()
    source = [(page.text or "") for page in pages]
    stats["chars_before"] = sum(len(text) for text in source)
    prepared = [_prepare_page(text, stats) for text in source]
    repeated = _repeated_edges(prepared, len(prepared))
    cleaned: list[ParsedPage] = []
    for page_no, (page, (lines, tokens)) in enumerate(zip(pages, prepared), 1):
        kept = _drop_edges(lines, repeated, len(prepared), stats)
        text = _page_text(kept, tokens, page_no, stats)
        if text.strip():
            cleaned.append(ParsedPage(text, page.locator,
                                      list(page.warnings or []), page.source))
    stats["chars_after"] = sum(len(page.text) for page in cleaned)
    return cleaned, stats


def clean_text(text: str) -> tuple[str, dict]:
    """清洗单段/整篇文本；含换页符时按页检测页眉页脚。"""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    if "\f" in text:
        pages = [ParsedPage(part, f"第{index}页")
                 for index, part in enumerate(text.split("\f"), 1)]
        cleaned, stats = clean_pages(pages)
        return "\n\n".join(page.text for page in cleaned), stats
    cleaned, stats = clean_pages([ParsedPage(text, "正文")])
    return (cleaned[0].text if cleaned else ""), stats
