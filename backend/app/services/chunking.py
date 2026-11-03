import re
from dataclasses import dataclass

from .parsing import ParsedPage

TARGET = 600
MAXIMUM = 900
MINIMUM = 120
OVERLAP = 80
HEADING = re.compile(r"^\s*(?:#{1,6}\s*\S.*|第[一二三四五六七八九十百千万零〇\d]+[章节篇].*|[一二三四五六七八九十百]+、.*)$")


@dataclass
class Chunk:
    text: str
    heading: str | None
    locator: str
    ordinal: int


def chunk_pages(pages: list[ParsedPage]) -> list[Chunk]:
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
    boundaries = [match.end() for match in re.finditer(r"\n\s*\n", text)]
    sentences = [match.end() for match in re.finditer(r"[。！？!?；;.](?:[\"'”’）)]|\s)*", text)]
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + TARGET, len(text))
        if len(text) - start > MAXIMUM:
            # 优先选择附近段落边界，再考虑中英文句子边界。
            for candidates in (boundaries, sentences):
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
        start = end - OVERLAP
    return chunks
