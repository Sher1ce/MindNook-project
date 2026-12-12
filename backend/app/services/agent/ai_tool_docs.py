"""Scoped catalog and excerpt tools over the active document index."""
from dataclasses import dataclass
import re
from time import monotonic
from typing import Annotated

from fastapi import HTTPException
from pydantic import Field, model_validator
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, load_only

from ...models.curation_models import DocumentVersion, active_chunk
from ...models import Chapter, Chunk, Course, CourseLesson, Document, Subject
from ...schemas.ai_assistant import StrictArgs
from ...schemas.teaching import CourseGenerateIn
from . import websearch
from .ai_contract import CODE_FORBIDDEN, CODE_INVALID_ARGS, CODE_TIMEOUT, CODE_UNAVAILABLE, ToolError, ToolOutput, encode_size
from ..materials import documents
from ..materials.documents import ANSWER_ROLES, is_answer_document
from ..materials.parsing import ParseError
from ..materials.retrieval import _is_safe_chunk
from ..materials.search import contains_text
from ..platform.auth_context import current_user_id
from ..teaching import courses, lesson_refiner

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


class SaveTextToLibraryArgs(StrictArgs):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    content: Annotated[str, Field(min_length=1, max_length=40_000)]
    tags: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(default_factory=list, max_length=20)
    subject_id: Identifier | None = None


class CreateStudyCourseArgs(StrictArgs):
    title: Query
    goal: Annotated[str, Field(min_length=1, max_length=500)]
    document_ids: list[Identifier] = Field(default_factory=list, max_length=20)


class CourseOutlineLesson(StrictArgs):
    lesson_id: Identifier | None = None
    title: Query
    objectives: list[Query] | None = Field(default=None, max_length=10)


class UpdateCourseOutlineArgs(StrictArgs):
    course_id: Identifier
    lessons: list[CourseOutlineLesson] = Field(min_length=1, max_length=20)


class UpsertLessonContentArgs(StrictArgs):
    course_id: Identifier
    lesson_id: Identifier
    content_md: str = Field(min_length=1, max_length=12_000)
    title: Query | None = None
    objectives: list[Query] | None = Field(default=None, max_length=10)


def update_course_outline(db: Session, user_id: str, args: UpdateCourseOutlineArgs,
                          *, deadline: float | None = None) -> ToolOutput:
    lessons = [item.model_dump(exclude_none=True) for item in args.lessons]
    return ToolOutput(lesson_refiner.update_course_outline_for_user(
        db, user_id, args.course_id, lessons, deadline=deadline,
    ))


def upsert_lesson_content(db: Session, user_id: str, args: UpsertLessonContentArgs,
                          *, deadline: float | None = None) -> ToolOutput:
    return ToolOutput(lesson_refiner.upsert_lesson_content_for_user(
        db, user_id, **args.model_dump(), deadline=deadline,
    ))


def requests_course_create(question: str) -> bool:
    if re.search(r"(?:如何|怎么|怎样|能否解释|不要|别|暂不).{0,12}(?:建课|创建|生成|make|create)|"
                 r"\b(?:how (?:do|to)|(?:do not|don't))\b", question, re.IGNORECASE):
        return False
    return bool(re.search(
        r"建课|(?:创建|生成|重新生成|建一[门个]|开一[门个]|做一[门个]).{0,24}(?:课程|课)"
        r"|(?:课程|课).{0,16}(?:创建|生成|重新生成|重建)|"
        r"\b(?:create|build|generate|make|regenerate)\b.{0,35}\bcourse\b", question, re.IGNORECASE,
    ))


def requests_course_retry(question: str, messages: list[dict]) -> bool:
    q = question.strip().rstrip("。！!").strip()
    if re.search(r"[？?]|如何|怎么|怎样|(?:不要|别|暂不|不用|取消|算了).{0,8}(?:建课|创建|生成|课程)", q):
        return False
    recent = " ".join(
        m.get("content", "") for m in messages[-6:] if isinstance(m.get("content"), str)
    )
    if not re.search(r"建课|建一[门个].{0,8}课|生成.{0,12}课程|课程链接|create_study_course", recent):
        return False
    if re.search(r"重新生成|再次生成|再试一次|重试", q):
        return True
    previous = next((m["content"] for m in reversed(messages[-4:])
                     if m.get("role") == "assistant" and isinstance(m.get("content"), str)), "")
    if not re.search(r"建课|生成.{0,12}课程|选一个|哪[个条门]", previous):
        return False
    if re.fullmatch(r"好[的呀啊]?|可以|就(?:选)?这个|开始吧?|生成吧|建吧", q):
        return True
    return bool(re.search(r"选|方案|方向|模块", previous)) and (
        bool(re.fullmatch(r"(?:就选|选)?第[一二三四五六七八九十\d]+[个条门项种]", q))
        or (2 <= len(q) <= 60 and q in previous and re.search(r"算了|取消|不用|不要|不选|不建|暂不", q) is None)
    )


def create_study_course(db: Session, user_id: str, args: CreateStudyCourseArgs, *,
                        scope: ChunkScope | None = None, deadline: float | None = None) -> ToolOutput:
    if user_id != current_user_id():
        raise ToolError(CODE_FORBIDDEN, "只能在自己的工作区创建课程")
    if not args.title.strip() or not args.goal.strip():
        raise ToolError(CODE_INVALID_ARGS, "课程标题和学习目标不能为空")
    for document_id in set(args.document_ids):
        visible_document(db, user_id, document_id, scope)
    try:
        course = courses.generate_course(db, CourseGenerateIn(
            goal=args.goal, document_ids=args.document_ids,
        ), title=args.title, deadline=deadline)
    except TimeoutError as exc:
        raise ToolError(CODE_TIMEOUT, "课程生成超时，请重试") from exc
    except HTTPException as exc:
        if exc.status_code == 403:
            raise ToolError(CODE_FORBIDDEN, str(exc.detail)) from exc
        raise
    meta = course.bootstrap_meta or {}
    degraded = bool(meta.get("degraded"))
    partial_fallback = bool(meta.get("partial_fallback"))
    fallback = {}
    if partial_fallback:
        fallback = {
            "warning": "课程大纲已生成，仍有课时的讲义待补全。可进入对应课时点击「AI 重写本节」。",
            "degraded_reason": "partial_lesson_fallback", "retryable": True,
        }
    elif degraded:
        fallback = {
            "warning": "课程内容待补全，请稍后重试生成。",
            "degraded_reason": "llm_generation_fallback", "retryable": True,
        }
    lesson_titles = list(db.scalars(
        select(CourseLesson.title).where(CourseLesson.course_id == course.id).order_by(CourseLesson.order_index)
    ))
    return ToolOutput({
        "course_id": course.id, "title": course.title, "url": f"/courses/{course.id}",
        "lesson_titles": lesson_titles, "degraded": degraded, "partial_fallback": partial_fallback,
        **fallback,
    })


def requests_library_save(question: str) -> bool:
    return bool(re.search(
        r"入库|(?:资料库|Library).{0,40}(?:保存|存入|添加|收录|save|add)"
        r"|(?:保存|存(?:进|到|入)?|写入|添加|收录|整理|导入|导出|save|add|import).{0,40}(?:资料库|Library)",
        question, re.IGNORECASE | re.DOTALL,
    ))


def save_text_to_library(db: Session, user_id: str, args: SaveTextToLibraryArgs,
                         *, deadline: float | None = None) -> ToolOutput:
    if user_id != current_user_id():
        raise ToolError(CODE_FORBIDDEN, "只能保存到自己的资料库")
    title, content = args.title.strip(), args.content.strip()
    if not title or not content:
        raise ToolError(CODE_INVALID_ARGS, "标题和正文不能为空")
    document = documents.new_document(
        db, title=title, source_type="text", tags=args.tags, subject_id=args.subject_id,
    )
    try:
        documents.save_and_index(db, document, content.encode("utf-8"), ".txt", commit=False)
        chunk_count = db.scalar(select(func.count()).select_from(Chunk).where(
            Chunk.user_id == user_id, Chunk.document_id == document.id, active_chunk(),
        ))
        if deadline is not None and monotonic() >= deadline:
            raise ToolError(CODE_TIMEOUT, "资料入库超时，请重试")
        db.commit()
    except Exception as exc:
        file_path = document.file_path
        db.rollback()
        if file_path:
            (documents.STORAGE_ROOT / file_path).unlink(missing_ok=True)
        if isinstance(exc, ParseError):
            raise ToolError(CODE_INVALID_ARGS, str(exc)) from exc
        raise
    return ToolOutput({"document_id": document.id, "title": title, "chunk_count": chunk_count})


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


class WebSearchArgs(StrictArgs):
    query: Query
    max_results: int = Field(default=5, ge=1, le=8)


def web_search_tool(db: Session, user_id: str, args: WebSearchArgs,
                    *, deadline: float | None = None) -> ToolOutput:
    timeout = min(12.0, deadline - monotonic()) if deadline is not None else 12.0
    if timeout <= 0:
        raise ToolError(CODE_TIMEOUT, "联网搜索已超过本轮工具预算")
    try:
        results = websearch.search_for_chat(args.query, max_results=args.max_results, timeout=timeout)
    except websearch.WebSearchError as exc:
        if exc.timed_out:
            raise ToolError(CODE_TIMEOUT, "联网搜索超时，可重试") from None
        if isinstance(exc.__cause__, websearch.SearchNotConfigured):
            raise ToolError(CODE_UNAVAILABLE, "未配置联网搜索服务") from None
        raise ToolError(CODE_UNAVAILABLE, "联网搜索暂不可用") from None
    except websearch.SearchNotConfigured:
        raise ToolError(CODE_UNAVAILABLE, "未配置联网搜索服务") from None
    if not results:
        return ToolOutput({"items": [], "total_returned": 0, "reason": "no_results"}, empty=True)
    items = [
        {"ref": f"W{i}", "title": item.get("title", ""), "url": item.get("url", ""),
         "snippet": item.get("snippet", "")}
        for i, item in enumerate(results, 1)
    ]
    return ToolOutput({"items": items, "total_returned": len(results)})


TOOL_DEFINITIONS = (
    ("web_search", "搜索公开网页，返回引用编号、链接和不可信摘要。查询仅包含公开检索词", WebSearchArgs, web_search_tool),
    ("list_documents", "列出当前范围可见的资料、学科与用途标签", ListDocumentsArgs, list_documents),
    ("list_courses", "按课程、章节或讲次标题检索已保存的目录", ListCoursesArgs, list_courses),
    ("get_document_outline", "读取资料的标题、段落序号与定位信息", GetDocumentOutlineArgs,
     get_document_outline),
    ("read_document_section", "按起止段落序号（含两端）精读可引用的资料原文",
     ReadDocumentSectionArgs, read_document_section),
)

SAVE_TOOL_DEFINITION = (
    "save_text_to_library", "用户明确要求时保存文本到资料库并建索引，成功后返回资料 ID",
    SaveTextToLibraryArgs, save_text_to_library,
)

COURSE_TOOL_DEFINITION = (
    "create_study_course", "用户明确要求时创建学习课程。可不传资料 ID，成功返回课程链接",
    CreateStudyCourseArgs, create_study_course,
)

COURSE_EDIT_TOOL_DEFINITIONS = (
    ("update_course_outline", "应用户明确要求替换课程大纲。按顺序传入完整课时列表，保留的课时提供 lesson_id",
     UpdateCourseOutlineArgs, update_course_outline),
    ("upsert_lesson_content", "应用户明确要求写入已有课时的 Markdown 讲义，可同时更新标题与目标",
     UpsertLessonContentArgs, upsert_lesson_content),
)
