"""Conservative geometry-only reconstruction; never infer missing OCR content."""

from dataclasses import dataclass
import re
from statistics import median


@dataclass
class _Line:
    text: str
    left: float
    top: float
    right: float
    bottom: float
    char_width: float
    content_left: float | None = None

    @property
    def height(self):
        return max(self.bottom - self.top, 1.0)

    @property
    def center(self):
        return (self.top + self.bottom) / 2


def _vertically_close(a, b, local_height):
    overlap = min(a.bottom, b.bottom) - max(a.top, b.top)
    return (overlap / min(a.height, b.height) >= 0.5
            and abs(a.center - b.center) <= 0.5 * local_height)


def _join(parts):
    # Keep word boundaries and explicitly separate Chinese/English fragments.
    result = parts[0].text
    for part in parts[1:]:
        previous, current = result[-1:], part.text[:1]
        separator = " " if (_is_code_label(result) and current
                             or previous.isalnum() and current.isalnum()
                             and (previous.isascii() or current.isascii())
                             or previous in ")]" and current.isalnum()) else ""
        result += separator + part.text
    return result


def _is_code_label(text):
    return bool(text) and all(len(part) <= 3 and re.fullmatch(r"[\d().（）]+", part)
                              for part in text.split())


def _combined(parts):
    content_left = next((p.content_left if p.content_left is not None else p.left
                         for p in parts if p.text and not _is_code_label(p.text)), None)
    return _Line(_join(parts), min(p.left for p in parts), min(p.top for p in parts),
                 max(p.right for p in parts), max(p.bottom for p in parts),
                 median(p.char_width for p in parts if p.text) if any(p.text for p in parts) else 1.0,
                 content_left)


def _merge_short_labels(fragments, typical_height):
    # Do this before row assignment: a distant sidebar box at a different
    # baseline must not separate a label from its matching code fragment.
    pending = sorted(fragments, key=lambda line: (line.left, line.center))
    merged = []
    while pending:
        group = [pending.pop(0)]
        neighbors = [line for line in fragments
                     if abs(line.center - group[0].center) <= 3 * typical_height]
        char_width = median(line.char_width for line in neighbors if line.text) if any(
            line.text for line in neighbors) else 1.0
        local_height = median(line.height for line in neighbors)
        while 0 < len(group[-1].text) <= 3:
            previous = group[-1]
            candidate = next((line for line in pending
                              if line.left >= previous.left
                              and line.left - previous.right <= 3.5 * char_width
                              and (min(previous.bottom, line.bottom) - max(previous.top, line.top))
                              / min(previous.height, line.height) >= 0.6
                              and all(_vertically_close(line, part, local_height) for part in group)), None)
            if candidate is None:
                break
            group.append(candidate)
            pending.remove(candidate)
        merged.append(_combined(group))
    return sorted(merged, key=lambda line: (line.center, line.left))


def _merge_rows(items):
    fragments = []
    for item in items:
        box = item["box"]
        text = item["text"].strip()
        left, right = min(p[0] for p in box), max(p[0] for p in box)
        top, bottom = min(p[1] for p in box), max(p[1] for p in box)
        fragments.append(_Line(text, left, top, right, bottom,
                               max((right - left) / max(len(text), 1), 1.0)))
    fragments.sort(key=lambda line: (line.center, line.left))
    if not fragments:
        return [], []
    typical_height = median(line.height for line in fragments)
    fragments = _merge_short_labels(fragments, typical_height)
    rows = []
    for fragment in fragments:
        neighbors = [line for line in fragments
                     if abs(line.center - fragment.center) <= 3 * typical_height]
        local_height = median(line.height for line in neighbors)
        # All members must satisfy the vertical rules: no tall bridge boxes.
        row = next((row for row in reversed(rows)
                    if all(_vertically_close(fragment, other, local_height) for other in row)), None)
        if row is None:
            rows.append([fragment])
        else:
            row.append(fragment)
    lines, bands = [], []
    for row in rows:
        row.sort(key=lambda line: line.left)
        neighbors = [line for line in fragments
                     if abs(line.center - row[0].center) <= 3 * typical_height]
        char_width = median(line.char_width for line in neighbors if line.text) if any(
            line.text for line in neighbors) else 1.0
        groups = [[row[0]]]
        for fragment in row[1:]:
            gap = fragment.left - max(line.right for line in groups[-1])
            if gap <= 1.5 * char_width:
                groups[-1].append(fragment)
            else:
                groups.append([fragment])
        band = []
        for group in groups:
            line = _combined(group)
            lines.append(line)
            band.append(line)
        bands.append(band)
    return lines, bands


_OPTION = re.compile(r"(?:^|\s)(?:[ABCD]\.|(?:10|[1-9])\))")


def _partition_sidebar(lines, bands, page_width):
    if page_width <= 0 or len(bands) < 3:
        return lines, []
    # A gutter occupied by any spanning stem is excluded. This deliberately
    # requires stronger evidence than a gutter visible in just three rows.
    intervals = sorted((line.left, line.right) for line in lines if line.text)
    occupied = []
    for left, right in intervals:
        if occupied and left <= occupied[-1][1]:
            occupied[-1][1] = max(right, occupied[-1][1])
        else:
            occupied.append([left, right])
    sidebar_ids = set()
    for first, second in zip(occupied, occupied[1:]):
        gutter_left, gutter_right = first[1], second[0]
        run = longest = 0
        for band in bands:
            clear = all(line.right <= gutter_left or line.left >= gutter_right for line in band)
            run = run + 1 if clear else 0
            longest = max(longest, run)
        if longest < 3:
            continue
        left = [line for line in lines if line.right <= gutter_left]
        right = [line for line in lines if line.left >= gutter_right]
        if len(left) < 3 or len(right) < 3:
            continue
        left_length = median(len(line.text) for line in left)
        right_length = median(len(line.text) for line in right)
        if (abs(len(left) - len(right)) <= 2
                and abs(left_length - right_length) <= 0.25 * max(left_length, right_length)):
            continue
        for column in (left, right):
            width = max(line.right for line in column) - min(line.left for line in column)
            if (width < 0.15 * page_width and median(len(line.text) for line in column) < 12
                    and not any(_OPTION.search(line.text) for line in column)):
                sidebar_ids.update(id(line) for line in column)
    return ([line for line in lines if id(line) not in sidebar_ids],
            [line for line in lines if id(line) in sidebar_ids])


def _cjk_ratio(text):
    if not text:
        return 0.0
    cjk = sum(1 for char in text if "\u4e00" <= char <= "\u9fff")
    return cjk / len(text)


def _is_code(line, page_left, char_width):
    text = line.text
    # 中文为主的行（如“9.把程序第7行修改为…”）属于题干/说明，不按代码块处理，
    # 否则会被排除在文本校准之外，标点错误无法修正。
    if _cjk_ratio(text) > 0.2:
        return False
    signals = sum(token in text for token in ("#include", "{", "}", ";", "<<", ">>", "//", "->", "="))
    signals += bool(re.search(r"\([^)]*\)", text))
    content_left = line.content_left if line.content_left is not None else line.left
    signals += content_left - page_left > char_width
    return signals >= 2


def _blocks(lines, page_left):
    if not lines:
        return [], []
    char_width = median(line.char_width for line in lines if line.text) if any(line.text for line in lines) else 1.0
    kinds = ["code" if line.text and _is_code(line, page_left, char_width) else "text" for line in lines]
    # A label can remain separated from deeply indented code. Keep it in the
    # same code block without widening the horizontal merge threshold.
    for index, line in enumerate(lines):
        if (kinds[index] == "text" and _is_code_label(line.text)
                and any(kinds[other] == "code"
                        and lines[other].left >= line.right
                        and _vertically_close(line, lines[other], min(line.height, lines[other].height))
                        for other in (index - 1, index + 1) if 0 <= other < len(lines))):
            kinds[index] = "code"
    # Explicit blank rows between code lines belong to that code block.
    for index, line in enumerate(lines):
        if not line.text:
            before = next((kinds[j] for j in range(index - 1, -1, -1) if lines[j].text), None)
            after = next((kinds[j] for j in range(index + 1, len(lines)) if lines[j].text), None)
            if before == after == "code":
                kinds[index] = "code"
    blocks, rendered = [], []
    start = 0
    while start < len(lines):
        end = start + 1
        while end < len(lines) and kinds[end] == kinds[start]:
            end += 1
        group = lines[start:end]
        texts = [line.text for line in group]
        if kinds[start] == "code":
            local_left = min(line.left for line in group if line.text)
            local_width = median(line.char_width for line in group if line.text)
            texts = [(" " * (4 * min(8, max(0, int((line.left - local_left) / (4 * local_width) + 0.5)))))
                      + line.text if line.text else "" for line in group]
        rendered.extend(texts)
        blocks.append({"type": kinds[start], "text": "\n".join(texts)})
        start = end
    return rendered, blocks


def build_layout(items, page_width=0, page_height=0):
    """Return every recognized line and text/code blocks in reading order.

    Unknown dimensions disable sidebar relocation rather than guessing a page
    width from cropped OCR bounds. Coordinates still suffice for line merging.
    """
    lines, bands = _merge_rows(items)
    if not lines:
        return {"lines": [], "blocks": [], "side_lines": []}
    page_left = min(line.left for line in lines)
    main, sidebar = _partition_sidebar(lines, bands, page_width)
    main_lines, main_blocks = _blocks(main, page_left)
    side_lines, side_blocks = _blocks(sidebar, page_left)
    return {"lines": main_lines + side_lines, "blocks": main_blocks + side_blocks,
            "side_lines": side_lines}
