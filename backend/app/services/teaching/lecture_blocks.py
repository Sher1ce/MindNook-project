"""Publish and read typed blocks from validated v4 Markdown."""

import re

from sqlalchemy import func, select

from ...models import LectureBlock
from ...schemas.course_generation import CourseLectureBlockOut

SECTION_KINDS = {
    "核心概念": "concept_explain",
    "完整示例": "worked_example",
    "易错点": "pitfall_warning",
    "独立练习": "micro_check",
}
HEADING = re.compile(r"^ {0,3}##[ \t]+(.+?)\s*$")
FENCE = re.compile(r"^ {0,3}([\x60]{3,}|~{3,})(.*)$")


def split_blocks(markdown):
    sections = []
    lines = []
    title = None
    fence = None
    for line in markdown.splitlines():
        marker = FENCE.fullmatch(line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = None
        elif marker:
            fence = marker[1]
        elif (heading := HEADING.fullmatch(line)) and heading[1] in SECTION_KINDS:
            if title is not None:
                sections.append((title, "\n".join(lines).strip()))
                lines = []
            title = heading[1]
            continue
        lines.append(line)
    if title is not None:
        sections.append((title, "\n".join(lines).strip()))
    # A legacy/unknown shape stays readable through the complete Markdown projection.
    if fence or tuple(title for title, _ in sections) != tuple(SECTION_KINDS):
        return []
    return sections


def publish_blocks(db, course, lesson, markdown):
    sections = split_blocks(markdown)
    if not sections:
        return
    last_index = db.scalar(select(func.max(LectureBlock.order_index)).where(LectureBlock.lesson_id == lesson.id))
    first_index = 0 if last_index is None else last_index + 1
    for index, (title, content) in enumerate(sections, first_index):
        db.add(LectureBlock(
            course_id=course.id, lesson_id=lesson.id, order_index=index,
            block_kind=SECTION_KINDS[title], title=title, content_md=content,
            source_doc_ids=list(course.source_document_ids or []),
        ))


def read_blocks(db, course, lesson):
    rows = db.scalars(select(LectureBlock).where(
        LectureBlock.course_id == course.id, LectureBlock.lesson_id == lesson.id,
        LectureBlock.block_kind.in_(SECTION_KINDS.values()),
    ).order_by(LectureBlock.order_index))
    rows = list(rows)
    if split_blocks(lesson.content_md or "") != [(row.title, row.content_md) for row in rows]:
        return []
    return [CourseLectureBlockOut(
        id=row.id, block_kind=row.block_kind, title=row.title, content_md=row.content_md,
        order_index=row.order_index, version=row.version,
    ) for row in rows]
