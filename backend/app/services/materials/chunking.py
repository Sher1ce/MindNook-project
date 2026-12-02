import re
from dataclasses import dataclass

from .parsing import ParsedPage
from ..platform.sections import normalize_section, SECTION

TARGET = 600
MAXIMUM = 900
MINIMUM = 120
OVERLAP = 80
HEADING = re.compile(r"^[ \t]*(?:#{1,6}[ \t]*\S.*|第[一二三四五六七八九十百千万零〇\d]+[章节篇].*|[一二三四五六七八九十百]+、.*|习题\s*\d+\.\d+.*|总习题.*|§\s*\d+\.\d+.*|\d+\.\d+(?:节)?(?:\s.*|$))$")


@dataclass
class Chunk:
    text: str
    heading: str | None
    locator: str
    ordinal: int
    section_id: str | None = None
    source: str | None = None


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
    headings = [(match.start(), match.group().strip().lstrip("#").strip())
                for match in re.finditer(HEADING.pattern, text, re.MULTILINE)]
    questions = [match.start() + 1 for match in re.finditer(r"\n(?=\s*\d+[.、．](?!\d))", text)]
    boundaries = [match.end() for match in re.finditer(r"\n\s*\n", text)]
    sentences = [match.end() for match in re.finditer(r"[。！？!?；;]|(?<!\d)\.(?!\d)", text)]
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + TARGET, len(text))
        if len(text) - start > MAXIMUM:
            # 优先选择附近段落边界，再考虑中英文句子边界。
            for candidates in (questions, boundaries, sentences):
                valid = [point for point in candidates
                         if start + MINIMUM <= point <= start + MAXIMUM]
                if valid:
                    end = min(valid, key=lambda point: abs(point - start - TARGET))
                    break
        else:
            end = len(text)
        remaining = len(text) - end
        if remaining and remaining + OVERLAP < MINIMUM:
            end = len(text) if len(text) - start <= MAXIMUM else len(text) - MINIMUM + OVERLAP
        locator = next(value for point, value in reversed(starts) if point <= start)
        heading = next((value for point, value in reversed(headings) if point <= start), None)
        if heading is None:
            heading = next((value for point, value in headings if start <= point < end), None)
        chunks.append(Chunk(text[start:end], heading, f"{locator}#{len(chunks) + 1}", len(chunks) + 1))
        if end == len(text):
            break
        # 固定 80 字重叠是 chunk_fts 与答案键定位的既有契约，不做边界漂移。
        start = end - OVERLAP
    return chunks


def chunk_pages(pages: list[ParsedPage]) -> list[Chunk]:
    """A chunk cannot cross a section boundary; carry section across PDF pages."""
    groups = []
    current = []
    section = None
    group_section = None
    heading = None
    for page in pages:
        lines = page.text.splitlines(keepends=True)
        buffer = ''
        for line in lines:
            is_heading = HEADING.match(line.strip())
            new_section = normalize_section(line.strip()) if is_heading else None
            if is_heading and not new_section and re.match(r'^\d+\.\d+(?:节|\s|$)', line.strip()):
                match = SECTION.match(line.strip())
                new_section = normalize_section(match[0]) if match else None
            new_group = new_section and new_section != section
            # Chapter and total-exercise headings close the preceding section.
            reset = bool(re.match(r'^(?:总习题|第.+章)', line.strip())) and not new_section
            if new_group or reset:
                if buffer.strip():
                    current.append(ParsedPage(buffer.strip(), page.locator, page.warnings, page.source))
                if current:
                    groups.append((current, group_section, heading))
                current, buffer = [], ''
                section = new_section
                group_section = section
                heading = line.strip()
            buffer += line
        if buffer.strip():
            current.append(ParsedPage(buffer.strip(), page.locator, page.warnings, page.source))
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
