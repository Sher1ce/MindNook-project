import re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass

from .parsing import ParsedPage
from ..platform.sections import normalize_section, SECTION

TARGET = 600
MAXIMUM = 900
MINIMUM = 120
OVERLAP = 80
HEADING = re.compile(r"^[ \t]*(?:#{1,6}[ \t]*\S.*|第[一二三四五六七八九十百千万零〇\d]+[章节篇].*|[一二三四五六七八九十百]+、.*|习题\s*\d+\.\d+.*|总习题.*|§\s*\d+\.\d+.*|\d+\.\d+(?:节)?(?:\s.*|$))$")
_BLOCK = re.compile(
    r"^[ \t]*(?:(?P<ticks>\x60{3,})|(?P<tildes>~{3,}))[^\n]*\n"
    r"[\s\S]*?(?:^[ \t]*(?(ticks)(?P=ticks)\x60*|(?P=tildes)~*)[ \t]*$|\Z)"
    r"|(?<![\\$])\$\$(?!\$)[\s\S]*?(?<!\\)\$\$"
    r"|^[^\n]*\|[^\n]*\n[ \t]*\|?[ \t]*:?-+:?[ \t]*"
    r"(?:\|[ \t]*:?-+:?[ \t]*)+\|?[ \t]*$(?:\n[^\n]*\|[^\n]*)*"
    r"|^[ \t]*\|[^\n]+\|[ \t]*\n[ \t]*\|[ \t]*:?-+:?[ \t]*\|[ \t]*$"
    r"(?:\n[ \t]*\|[^\n]+\|[ \t]*$)*",
    re.MULTILINE,
)
_THEOREM_LABEL = r"(?:定理|引理|推论|命题|证明|Theorem\b|Lemma\b|Corollary\b|Proposition\b|Proof\b)"
_THEOREM_START = r"[ \t]*(?:>[ \t]*)?(?:\*{1,2})?" + _THEOREM_LABEL
_THEOREM = re.compile(
    rf"^{_THEOREM_START}[^\n]*(?:\n(?![ \t]*(?:\n|#)|{_THEOREM_START})[^\n]*)*",
    re.IGNORECASE | re.MULTILINE,
)
_PAGE = re.compile(r"(?:p(?:age)?\.?\s*(\d+)|第\s*(\d+)\s*页)", re.IGNORECASE)


@dataclass
class Chunk:
    text: str
    heading: str | None
    locator: str
    ordinal: int
    section_id: str | None = None
    source: str | None = None


def _containing_span(spans: list[tuple[int, int]], point: int) -> tuple[int, int] | None:
    index = bisect_right(spans, (point, -1)) - 1
    if index >= 0 and point < spans[index][1]:
        return spans[index]
    return None


def _protected_spans(text: str) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    blocks = [match.span() for match in _BLOCK.finditer(text)]
    paragraphs = [match.span() for match in _THEOREM.finditer(text)
                  if not _containing_span(blocks, match.start())]
    protected: list[tuple[int, int]] = []
    for left, right in sorted(blocks + paragraphs):
        if protected and left < protected[-1][1]:
            start, end = protected[-1]
            protected[-1] = (start, max(end, right))
        else:
            protected.append((left, right))
    # An oversized paragraph may still contain individual blocks that fit.
    bounded = sorted(
        [span for span in protected if span[1] - span[0] <= MAXIMUM]
        + [span for span in blocks if span[1] - span[0] <= MAXIMUM
           and (parent := _containing_span(protected, span[0] + 1))
           and parent[1] - parent[0] > MAXIMUM]
    )
    # Long fenced blocks and display equations are single structural units.
    bounded.extend((a, b) for a, b in blocks if b-a > MAXIMUM and
                   text[a:b].lstrip().startswith(("`"*3, "~~~", "$$")))
    return blocks, sorted(bounded)


def _choose_end(text_length: int, start: int, spans: list[tuple[int, int]],
                boundaries: list[list[int]]) -> int:
    index = bisect_left(spans, (start, -1))
    if index < len(spans):
        left, right = spans[index]
        if left == start and right-left > MAXIMUM:
            return right
    if text_length - start <= MAXIMUM:
        return text_length
    target = start + TARGET
    lower = start + MINIMUM
    upper = min(start + MAXIMUM, text_length - MINIMUM + OVERLAP)
    first_span = max(0, bisect_right(spans, (start, text_length)) - 1)
    last_span = bisect_right(spans, (start + MAXIMUM, text_length))
    points = [point for span in spans[first_span:last_span] for point in span
              if start < point <= start + MAXIMUM]
    if enclosing := _containing_span(spans, target):
        target = min((point for point in enclosing if start < point <= start + MAXIMUM),
                     key=lambda point: abs(point - target), default=target)
    nearby = [items[bisect_left(items, lower):bisect_right(items, upper)] for items in boundaries]
    for preserve_overlap in (True, False):
        for candidates in (*nearby, [target, upper, *points]):
            valid = [point for point in candidates if lower <= point <= upper
                     and not _containing_span(spans, point)
                     and (not preserve_overlap or not _containing_span(spans, point - OVERLAP))]
            if valid:
                return min(valid, key=lambda point: abs(point - start - TARGET))
    # A fitting block can force a short adjacent chunk or consume the tail allowance.
    return max((point for point in [start + MAXIMUM, *points]
                if not _containing_span(spans, point)), default=target)


def _chunk_group(pages: list[ParsedPage]) -> list[Chunk]:
    # 跨短段落聚合，保留起始页定位；仅整篇不足下限时允许短块。
    if not pages:
        return []
    text = "\n\n".join(page.text for page in pages)
    if not text.strip():
        return []
    starts = []
    offset = 0
    for page in pages:
        starts.append((offset, page.locator))
        offset += len(page.text) + 2
    blocks, protected = _protected_spans(text)
    headings = [(match.start(), match.group().strip().lstrip("#").strip())
                for match in re.finditer(HEADING.pattern, text, re.MULTILINE)
                if not _containing_span(blocks, match.start())]
    questions = [match.start() + 1 for match in re.finditer(r"\n(?=\s*\d+[.、．](?!\d))", text)]
    section_starts = [point for point, _ in headings]
    boundaries = [match.end() for match in re.finditer(r"\n\s*\n", text)]
    sentences = [match.end() for match in re.finditer(r"[。！？!?；;]|(?<!\d)\.(?!\d)", text)]
    chunks = []
    start = 0
    while start < len(text):
        end = _choose_end(len(text), start, protected, [section_starts, questions, boundaries, sentences])
        locator = next(value for point, value in reversed(starts) if point <= start)
        heading = next((value for point, value in reversed(headings) if point <= start), None)
        if heading is None:
            heading = next((value for point, value in headings if start <= point < end), None)
        chunks.append(Chunk(text[start:end], heading, f"{locator}#{len(chunks) + 1}", len(chunks) + 1))
        if end == len(text):
            break
        next_start = end - OVERLAP
        next_block = bisect_left(protected, (end, -1))
        if (next_start <= start or _containing_span(protected, next_start)
                or next_block < len(protected)
                and protected[next_block][0] == end
                and protected[next_block][1] - end > MAXIMUM - OVERLAP):
            next_start = end
        start = next_start
    return chunks


def chunk_pages(pages: list[ParsedPage]) -> list[Chunk]:
    """A chunk cannot cross a section boundary; carry section across PDF pages."""
    groups = []
    current = []
    section = None
    group_section = None
    heading = None
    blocks, _ = _protected_spans("\n\n".join(page.text for page in pages))
    offset = 0
    for page in pages:
        # Preserve page anchors while carrying the section across physical pages.
        if current and _PAGE.fullmatch(page.locator) and not _containing_span(blocks, offset):
            groups.append((current, group_section, heading))
            current = []
        lines = page.text.splitlines(keepends=True)
        buffer = ''
        for line in lines:
            is_heading = not _containing_span(blocks, offset) and HEADING.match(line.strip())
            new_section = normalize_section(line.strip()) if is_heading else None
            if is_heading and not new_section and re.match(r'^\d+\.\d+(?:节|\s|$)', line.strip()):
                match = SECTION.match(line.strip())
                new_section = normalize_section(match[0]) if match else None
            new_group = new_section and new_section != section
            # Chapter and total-exercise headings close the preceding section.
            reset = is_heading and re.match(r'^(?:总习题|第.+章)', line.strip()) and not new_section
            if new_group or reset:
                if buffer.strip():
                    current.append(ParsedPage(buffer.strip("\r\n"), page.locator, page.warnings, page.source))
                if current:
                    groups.append((current, group_section, heading))
                current, buffer = [], ''
                section = new_section
                group_section = section
                heading = line.strip()
            buffer += line
            offset += len(line)
        if buffer.strip():
            current.append(ParsedPage(buffer.strip("\r\n"), page.locator, page.warnings, page.source))
        offset += 2
    if current:
        groups.append((current, group_section, heading))
    result = []
    for group, section, heading in groups:
        pieces = _chunk_group(group)
        for piece in pieces:
            piece.section_id = section
            piece.heading = piece.heading or heading
            piece.ordinal = len(result) + 1
            piece.locator = piece.locator.rsplit('#', 1)[0] + f'#{piece.ordinal}'
            # Source is conservative when a chunk spans multiple pages.
            piece.source = 'ocr_fallback' if any(p.source == 'ocr_fallback' for p in group) else group[0].source
            result.append(piece)
    return result


def page_number(locator: str | None) -> int | None:
    match = _PAGE.fullmatch((locator or "").split("#", 1)[0].strip())
    if match and len(match[1] or match[2]) <= 9:
        return int(match[1] or match[2]) or None
    return None


def with_semantic_anchor(text: str, heading: str | None, locator: str) -> str:
    """Render retrieval context without changing stored source text or offsets."""
    label = " ".join((heading or "").lstrip("#").split())[:64]
    page = _PAGE.fullmatch(locator.split("#", 1)[0])
    location = f"P.{page[1] or page[2]}" if page else ""
    anchor = " | ".join(value for value in (label, location) if value)
    return f"[{anchor}]\n{text}" if anchor else text


def expand_parent_window(chunks: list[Chunk], ordinal: int, radius: int = 1) -> list[Chunk]:
    """Return nearby chunks from the same section of one ordered document."""
    center = next((index for index, chunk in enumerate(chunks) if chunk.ordinal == ordinal), None)
    if center is None:
        return []
    section = chunks[center].section_id
    left = right = center
    for _ in range(max(0, radius)):
        if left <= 0 or chunks[left - 1].section_id != section:
            break
        left -= 1
    for _ in range(max(0, radius)):
        if right + 1 == len(chunks) or chunks[right + 1].section_id != section:
            break
        right += 1
    return chunks[left:right + 1]


def index_text(piece, title="", subject=""):
    page = page_number(piece.locator)
    labels = (subject, title, piece.heading, f"第{page}页" if page else "")
    prefix = " · ".join(" ".join(v.split())[:100] for v in labels if v)
    return f"[{prefix}]\n{piece.text}" if prefix else piece.text
