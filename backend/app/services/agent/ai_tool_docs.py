"""Scoped catalog and excerpt tools over the active document index."""
from dataclasses import dataclass
from typing import Annotated

from pydantic import Field, model_validator
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, load_only

from ...models.curation_models import DocumentVersion, active_chunk
from ...models import Chapter, Chunk, Course, CourseLesson, Document, Subject
from ...schemas.ai_assistant import StrictArgs
from .ai_contract import CODE_FORBIDDEN, ToolError, ToolOutput, encode_size
from ..materials.documents import ANSWER_ROLES, is_answer_document
from ..materials.retrieval import _is_safe_chunk
from ..materials.search import contains_text

Identifier = Annotated[str, Field(min_length=1, max_length=64)]
Query = Annotated[str, Field(min_length=1, max_length=200)]
_HIDDEN_ROLES = (*ANSWER_ROLES, "exam", "answer_key_locked")
_MAX_SECTION_CHUNKS = 12


@dataclass(frozen=True)
class ChunkScope:
    """Server-owned filter for agent retrieval and direct document reads."""

    document_ids: tuple[str, ...] | None = None
    subject_id: str | None = None


class ListDocumentsArgs(StrictArgs):
    subject_id: Identifier | None = None
    query: Query | None = None
    offset: int = Field(0, ge=0, le=100_000)
    limit: int = Field(10, ge=1, le=20)


class ListCoursesArgs(StrictArgs):
    subject_id: Identifier | None = None
    query: Query | None = None
    limit: int = Field(5, ge=1, le=10)


class DocumentArgs(StrictArgs):
    document_id: Identifier


class GetDocumentOutlineArgs(DocumentArgs):
    offset: int = Field(0, ge=0, le=100_000)
    limit: int = Field(20, ge=1, le=40)


class ReadDocumentSectionArgs(DocumentArgs):
    start_ordinal: int = Field(ge=0, le=1_000_000)
    end_ordinal: int = Field(ge=0, le=1_000_000)

    @model_validator(mode="after")
    def _validate_range(self):
        if not 0 <= self.end_ordinal - self.start_ordinal < _MAX_SECTION_CHUNKS:
            raise ValueError(f"按升序读取，单次最多 {_MAX_SECTION_CHUNKS} 段")
        return self


def _clip(value: str | None, limit: int) -> str:
    text = value or ""
    return text if len(text) <= limit else text[:limit - 1] + "…"


def document_versions(db: Session, user_id: str, document_ids: set[str]) -> dict[str, str]:
    """Use the latest owned snapshot or the legacy document reference."""
    versions = {doc_id: f"document:{doc_id}" for doc_id in document_ids}
    if not versions:
        return versions
    rows = db.execute(
        select(DocumentVersion.document_id, DocumentVersion.id)
        .where(DocumentVersion.user_id == user_id, DocumentVersion.document_id.in_(document_ids))
        .order_by(DocumentVersion.document_id, DocumentVersion.created_at.desc(),
                  DocumentVersion.id.desc())
    )
    for doc_id, version_id in rows:
        if versions[doc_id] == f"document:{doc_id}":
            versions[doc_id] = version_id
    return versions


def document_scope(user_id: str, scope: ChunkScope | None = None):
    filters = [
        Document.user_id == user_id,
        Document.status == "ready",
        Document.superseded_by.is_(None),
        func.lower(func.trim(func.coalesce(Document.doc_role, ""))).not_in(_HIDDEN_ROLES),
    ]
    if scope and scope.subject_id is not None:
        filters.append(Document.subject_id == scope.subject_id)
    if scope and scope.document_ids is not None:
        filters.append(Document.id.in_(scope.document_ids))
    return filters


def _is_hidden(document: Document) -> bool:
    tags = {tag.strip().casefold() for tag in document.tags or ()}
    return bool(tags.intersection(_HIDDEN_ROLES)) or is_answer_document(document)


def visible_document(db: Session, user_id: str, document_id: str,
                     scope: ChunkScope | None = None) -> Document:
    document = db.scalar(select(Document).options(load_only(
        Document.title, Document.filename, Document.tags, Document.doc_role, Document.content_clean,
    )).where(Document.id == document_id, *document_scope(user_id, scope)))
    if document is None or _is_hidden(document):
        raise ToolError(CODE_FORBIDDEN, "未找到当前范围可读的资料")
    return document


def list_documents(db: Session, user_id: str, args: ListDocumentsArgs,
                   *, scope: ChunkScope | None = None) -> ToolOutput:
    if args.subject_id and db.scalar(select(Subject.id).where(
        Subject.id == args.subject_id, Subject.user_id == user_id
    )) is None:
        raise ToolError(CODE_FORBIDDEN, "未找到指定学科")
    statement = select(Document, Subject.name).options(load_only(
        Document.title, Document.filename, Document.tags, Document.doc_role, Document.content_clean,
        Document.subject_id,
    )).outerjoin(Subject, and_(Document.subject_id == Subject.id, Subject.user_id == user_id))
    statement = statement.where(*document_scope(user_id, scope))
    if args.subject_id:
        statement = statement.where(Document.subject_id == args.subject_id)
    if args.query:
        statement = statement.where(or_(contains_text(Document.title, args.query),
                                        contains_text(Document.filename, args.query)))
    rows = statement.order_by(Document.created_at.desc(), Document.id).execution_options(yield_per=20)
    items = []
    skipped = 0
    result = db.execute(rows)
    try:
        for doc, subject in result:
            if _is_hidden(doc):
                continue
            if skipped < args.offset:
                skipped += 1
                continue
            items.append({
                "document_id": doc.id, "title": _clip(doc.title, 160),
                "subject_id": doc.subject_id if subject is not None else None, "subject": subject,
                "doc_role": doc.doc_role, "tags": [_clip(tag, 48) for tag in (doc.tags or [])[:8]],
            })
            if len(items) > args.limit:
                break
    finally:
        result.close()
    more = len(items) > args.limit
    return ToolOutput({"items": items[:args.limit], "has_more": more,
                       "next_offset": args.offset + args.limit if more else None},
                      empty=not items, truncated=more)


def list_courses(db: Session, user_id: str, args: ListCoursesArgs,
                 *, scope: ChunkScope | None = None) -> ToolOutput:
    if args.subject_id and db.scalar(select(Subject.id).where(
        Subject.id == args.subject_id, Subject.user_id == user_id
    )) is None:
        raise ToolError(CODE_FORBIDDEN, "未找到指定学科")
    lesson_filter = (CourseLesson.user_id == user_id,)
    lesson_rows = select(CourseLesson).options(load_only(
        CourseLesson.title, CourseLesson.order_index,
    )).where(*lesson_filter)
    courses = select(Course).options(load_only(Course.title, Course.subject_id)).where(
        Course.user_id == user_id,
    )
    chapters = select(Chapter).where(Chapter.user_id == user_id)
    for subject_id in {args.subject_id, scope.subject_id if scope else None} - {None}:
        courses = courses.where(Course.subject_id == subject_id)
        chapters = chapters.where(Chapter.subject_id == subject_id)
    if scope and scope.document_ids is not None:
        # A subject-level catalog cannot expand an explicit document scope.
        source_ids = func.json_each(Course.source_document_ids).table_valued("value")
        visible_ids = select(Document.id).where(*document_scope(user_id, scope))
        courses = courses.where(select(1).select_from(source_ids).where(
            source_ids.c.value.in_(visible_ids),
        ).correlate(Course).exists())
        chapters = chapters.where(Chapter.id.in_(select(Document.chapter_id).where(
            *document_scope(user_id, scope),
        )))
    if args.query:
        matching_lessons = select(CourseLesson.course_id).where(
            *lesson_filter, contains_text(CourseLesson.title, args.query),
        )
        courses = courses.where(or_(contains_text(Course.title, args.query),
                                    Course.id.in_(matching_lessons)))
        chapters = chapters.where(contains_text(Chapter.name, args.query))
    course_rows = list(db.scalars(courses.order_by(Course.title, Course.id).limit(args.limit + 1)))
    chapter_rows = list(db.scalars(chapters.order_by(
        Chapter.subject_id, Chapter.order_index, Chapter.id,
    ).limit(args.limit + 1)))
    items = []
    truncated = len(course_rows) > args.limit or len(chapter_rows) > args.limit
    for course in course_rows[:args.limit]:
        lessons = lesson_rows.where(CourseLesson.course_id == course.id)
        if args.query and args.query.casefold() not in course.title.casefold():
            lessons = lessons.where(contains_text(CourseLesson.title, args.query))
        rows = list(db.scalars(lessons.order_by(
            CourseLesson.order_index, CourseLesson.id,
        ).limit(9)))
        items.append({
            "course_id": course.id, "title": _clip(course.title, 120), "subject_id": course.subject_id,
            "lessons": [{"lesson_id": row.id, "title": _clip(row.title, 120),
                         "order_index": row.order_index} for row in rows[:8]],
            "has_more_lessons": len(rows) > 8,
        })
        truncated |= len(rows) > 8
    return ToolOutput({
        "items": items, "chapters": [
            {"chapter_id": row.id, "subject_id": row.subject_id, "title": row.name,
             "order_index": row.order_index} for row in chapter_rows[:args.limit]
        ],
    }, empty=not (items or chapter_rows), truncated=truncated)


def _chunks(doc_id: str, user_id: str):
    return select(Chunk).options(load_only(
        Chunk.ordinal, Chunk.heading, Chunk.locator, Chunk.text, Chunk.section_id,
    )).where(
        Chunk.document_id == doc_id, Chunk.user_id == user_id, active_chunk(),
    ).order_by(Chunk.ordinal, Chunk.id)


def _chunk_metadata(chunk: Chunk) -> dict:
    return {"chunk_id": chunk.id, "ordinal": chunk.ordinal, "heading": chunk.heading,
            "locator": chunk.locator, "section_id": chunk.section_id, "source_ref": f"chunk:{chunk.id}"}


def get_document_outline(db: Session, user_id: str, args: GetDocumentOutlineArgs,
                         *, scope: ChunkScope | None = None) -> ToolOutput:
    doc = visible_document(db, user_id, args.document_id, scope)
    rows = _chunks(doc.id, user_id).offset(args.offset).limit(args.limit + 1)
    chunks = list(db.scalars(rows))
    more = len(chunks) > args.limit
    items = [_chunk_metadata(chunk) for chunk in chunks[:args.limit] if _is_safe_chunk(chunk, doc.title)]
    version = document_versions(db, user_id, {doc.id})[doc.id]
    return ToolOutput({"document_id": doc.id, "title": doc.title, "items": items,
                       "next_offset": args.offset + args.limit if more else None},
                      source_versions=(version,), empty=not items, truncated=more)


def read_document_section(db: Session, user_id: str, args: ReadDocumentSectionArgs,
                          *, scope: ChunkScope | None = None) -> ToolOutput:
    doc = visible_document(db, user_id, args.document_id, scope)
    version = document_versions(db, user_id, {doc.id})[doc.id]
    rows = _chunks(doc.id, user_id).where(
        Chunk.ordinal.between(args.start_ordinal, args.end_ordinal),
    ).limit(_MAX_SECTION_CHUNKS + 1)
    items = []
    remaining = 12 * 1024
    truncated = False
    for index, chunk in enumerate(db.scalars(rows)):
        if index == _MAX_SECTION_CHUNKS:
            truncated = True
            break
        if not _is_safe_chunk(chunk, doc.title):
            continue
        excerpt = {"doc_id": doc.id, "title": _clip(doc.title, 160), "version": version,
                   "text": _clip(chunk.text, 900), **_chunk_metadata(chunk)}
        remaining -= encode_size(excerpt) + 1
        if remaining < 0:
            truncated = True
            break
        items.append(excerpt)
        truncated |= len(chunk.text) > 900
    return ToolOutput({"document_id": doc.id, "items": items}, source_versions=(version,),
                      empty=not items, truncated=truncated)


TOOL_DEFINITIONS = (
    ("list_documents", "列出当前范围可见的资料、学科与用途标签", ListDocumentsArgs, list_documents),
    ("list_courses", "按课程、章节或讲次标题检索已保存的目录", ListCoursesArgs, list_courses),
    ("get_document_outline", "读取资料的标题、段落序号与定位信息", GetDocumentOutlineArgs,
     get_document_outline),
    ("read_document_section", "按起止段落序号（含两端）精读可引用的资料原文",
     ReadDocumentSectionArgs, read_document_section),
)
