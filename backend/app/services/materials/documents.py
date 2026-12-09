import logging
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from contextvars import copy_context
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ...models.curation_models import CurationRetiredChunk, active_chunk
from ...config import ROOT_DIR, get_settings
from ...models import ArchiveJob, Chapter, Chunk, Course, CourseLesson, Document, PaperComparison, Subject, new_id, now
from ...schemas import DocumentOut, DocumentPatch
from ..platform.auth_context import bind_user_context, bound_user_id, current_user_id, safe_user_slug
from . import embeddings, text_clean
from ..platform.limits import check_bytes
from .chunking import chunk_pages
from .parsing import ParsedPage, ParseError, parse_file
from .pdf_quality import filter_actionable_warnings, summarize_document_warnings

STORAGE_ROOT = ROOT_DIR

logger = logging.getLogger(__name__)
ANSWER_ROLES = ("answer", "answers", "answer_key", "answer-key", "solution", "solutions")
_ANSWER_NAME = re.compile(r"答案|解答|answer[\s_-]*key|solutions?\s*(?:\.|$)", re.I)
_ANSWER_HEADING = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:参考答案|标准答案|答案(?:与解析)?|习题解答|answer[\s_-]*key)"
    r"\s*(?:[:：]|$)", re.I | re.M,
)


def is_answer_document(document: Document, *, title: str | None = None,
                       role: str | None = None, tags: list[str] | None = None) -> bool:
    metadata = " ".join((title if title is not None else document.title,
                         document.filename or "", " ".join(tags if tags is not None else document.tags or [])))
    return ((role if role is not None else document.doc_role) in ANSWER_ROLES
            or bool(_ANSWER_NAME.search(metadata))
            or bool(_ANSWER_HEADING.search(document.content_clean or "")))


def preserve_answer_role(document: Document) -> None:
    if is_answer_document(document) and document.doc_role not in ANSWER_ROLES:
        document.doc_role = "answer"


@contextmanager
def document_write(session: Session):
    """Acquire the SQLite write lock before validating document state."""
    try:
        if session.get_bind().dialect.name == "sqlite":
            session.execute(text("BEGIN IMMEDIATE"))
        yield
        session.commit()
    except Exception:
        session.rollback()
        raise


def owned_document(session: Session, user_id: str, document_id: str, *, lock=False) -> Document:
    query = select(Document).where(Document.id == document_id, Document.user_id == user_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    document = session.scalar(query)
    if document is None:
        raise HTTPException(404, "未找到指定记录")
    return document


def has_folded_relation(session: Session, document: Document) -> bool:
    return document.superseded_by is not None or bool(session.scalar(
        select(Document.id).where(Document.superseded_by == document.id).limit(1)))


@dataclass
class PreparedIndex:
    """清洗层准备好的索引原料：片段/向量来自净化后的分页正文。

    ``content_clean`` 与 ``clean_stats`` 随同一次解析落库，保证切片、检索与详情页
    读的是同一份清洗结果；``source_chars`` 保留原始层字符数（document.char_count
    语义不变）。
    ``pages`` 保留原始分页，用于统计清洗后可能被丢弃的异常页。
    """

    pages: list[ParsedPage]
    pieces: list
    vectors: list
    content_clean: str
    clean_stats: dict
    source_chars: int


def owned(session: Session, model, identifier: str):
    result = session.scalar(select(model).where(
        model.id == identifier, model.user_id == current_user_id()
    ))
    if result is None:
        raise HTTPException(404, "未找到指定记录")
    return result


def validate_documents(session: Session, identifiers: list[str]) -> None:
    for identifier in set(identifiers):
        owned(session, Document, identifier)


def document_out(session: Session, document: Document) -> DocumentOut:
    return documents_out(session, [document])[0]


def history_state(session, document):
    if document.source_type == "text":
        comparison = session.scalar(select(PaperComparison).where(
            PaperComparison.note_document_id == document.id, PaperComparison.user_id == document.user_id))
        if comparison:
            from .paper_compare import comparison_out
            result = comparison_out(session, comparison)
            return {"stale": any(ref["stale"] for ref in result["papers"]),
                    "warnings": [warning for warning in result["warnings"] if "stale：" in warning]}
    if document.source_type != "archive":
        return {}
    from .archive import STALE_WARNING, is_stale
    job = session.scalar(select(ArchiveJob).where(
        ArchiveJob.document_id == document.id, ArchiveJob.user_id == document.user_id,
        ArchiveJob.status == "ready"))
    stale = job is None or is_stale(session, job)
    return {"stale": stale, "warnings": [STALE_WARNING] if stale else []}


def documents_out(session: Session, documents) -> list[DocumentOut]:
    if not documents:
        return []
    identifiers = [document.id for document in documents]
    # Identify saved comparison notes in the existing chunk-count query so regular
    # document lists retain their fixed query count, including notes without chunks.
    folded = Document.__table__.alias("folded")
    folded_count = select(func.count()).where(
        folded.c.superseded_by == Document.id, folded.c.user_id == Document.user_id,
    ).correlate(Document).scalar_subquery()
    chunk_counts = session.execute(select(
        Document.id, func.count(Chunk.id.distinct()), func.max(PaperComparison.id), folded_count,
    ).select_from(Document).outerjoin(Chunk, (Chunk.document_id == Document.id) & (Chunk.user_id == Document.user_id) & active_chunk())
        .outerjoin(PaperComparison, (PaperComparison.note_document_id == Document.id)
                   & (PaperComparison.user_id == Document.user_id))
        .where(Document.id.in_(identifiers), Document.user_id == documents[0].user_id)
        .group_by(Document.id)).all()
    counts = {identifier: (count, folded) for identifier, count, _, folded in chunk_counts}
    comparison_notes = {identifier for identifier, _, comparison_id, _ in chunk_counts if comparison_id}
    subjects = dict(session.execute(select(Subject.id, Subject.name).where(
        Subject.id.in_({doc.subject_id for doc in documents}), Subject.user_id == documents[0].user_id,
    )).all())
    chapters = dict(session.execute(select(Chapter.id, Chapter.name).where(
        Chapter.id.in_({doc.chapter_id for doc in documents}), Chapter.user_id == documents[0].user_id,
    )).all())
    states = {document.id: history_state(session, document)
              if document.source_type == "archive" or document.id in comparison_notes else {}
              for document in documents}
    return [DocumentOut(
        **{key: getattr(document, key) for key in DocumentOut.model_fields
           if key not in {"chunk_count", "folded_count", "subject_name", "raw_available", "chapter_name",
                          "classification", "stale", "warnings"}},
        **{**states[document.id],
           "warnings": filter_actionable_warnings((document.warnings or []) +
               states[document.id].get("warnings", []))},
        chapter_name=chapters.get(document.chapter_id),
        raw_available=raw_path(document) is not None,
        subject_name=subjects.get(document.subject_id), chunk_count=counts[document.id][0],
        folded_count=counts[document.id][1],
    ) for document in documents]


def visible_document_scopes(db: Session, user_id: str, subject_id: str | None, limit: int):
    from .document_scope import scope_of

    documents = select(Document).where(Document.user_id == user_id, Document.superseded_by.is_(None))
    courses = select(Course).where(Course.user_id == user_id)
    if subject_id is not None:
        documents = documents.where(Document.subject_id == subject_id)
        courses = courses.where(Course.subject_id == subject_id)
    rows = db.scalars(documents.order_by(Document.created_at.desc(), Document.id.desc()).limit(limit)).all()
    if not rows:
        return []
    course_rows = db.scalars(courses.order_by(Course.created_at, Course.id)).all()
    lessons_by_course = defaultdict(list)
    if course_rows:
        for lesson in db.scalars(select(CourseLesson).where(
                CourseLesson.course_id.in_([course.id for course in course_rows])
        ).order_by(CourseLesson.order_index, CourseLesson.id)):
            lessons_by_course[lesson.course_id].append(lesson)
    chapter_ids = {row.chapter_id for row in rows if row.chapter_id}
    chapters = {chapter.id: chapter for chapter in db.scalars(select(Chapter).where(
        Chapter.id.in_(chapter_ids), Chapter.user_id == user_id))} if chapter_ids else {}
    return [scope_of(row, course_rows, lessons_by_course, chapters) for row in rows]


def search_visible_content(db: Session, user_id: str, query: str, subject_id: str | None, limit: int):
    from . import content_search
    from .retrieval import retrieve
    from .search import contains_text

    def search_rows():
        cleaned = " ".join(re.findall(r"[^\W_]+", query))
        if len(cleaned) >= content_search.FTS_MIN_QUERY and content_search.fts_ready(db):
            try:
                hits = retrieve(db, query, k=min(max(limit * 4, 8), 60), user_id=user_id,
                                subject_id=subject_id, include_answer_keys=True)
                meta = content_search._document_meta(db, user_id, {hit.chunk.document_id for hit in hits})
                results = content_search._group([
                    row(hit.chunk, *meta.get(hit.chunk.document_id, (hit.document_title, None)), hit.score)
                    for hit in hits
                ], limit, "fts")
                if results:
                    return results
            except SQLAlchemyError:
                logger.warning("正文搜索 FTS 读取失败，降级 LIKE")
        statement = select(Chunk, Document.title, Subject.name).join(
            Document, Document.id == Chunk.document_id
        ).outerjoin(
            Subject, (Subject.id == Document.subject_id) & (Subject.user_id == user_id)
        ).where(Chunk.user_id == user_id, Document.user_id == user_id,
                Document.status == "ready", Document.superseded_by.is_(None), active_chunk(),
                or_(contains_text(Chunk.text, query), contains_text(Chunk.heading, query)))
        if subject_id is not None:
            statement = statement.where(Document.subject_id == subject_id)
        statement = statement.order_by(Document.created_at.desc(), Chunk.ordinal, Chunk.id)
        return content_search._group([
            row(chunk, title, subject, content_search.LIKE_SCORE)
            for chunk, title, subject in db.execute(statement.limit(min(max(limit * 4, 8), 80)))
        ], limit, "like")

    def row(chunk, title, subject, score):
        return {"chunk_id": chunk.id, "document_id": chunk.document_id, "text": chunk.text,
                "locator": chunk.locator, "title": title, "subject": subject, "score": score}

    try:
        return search_rows()
    except SQLAlchemyError:
        logger.warning("正文搜索 LIKE 读取失败", exc_info=True)
        return []


def _stored_upload_path(document: Document) -> Path | None:
    if not document.file_path:
        return None
    storage = STORAGE_ROOT.resolve()
    uploads = (storage / "data").resolve() / "uploads"
    try:
        path = (storage / document.file_path).resolve()
        if uploads.resolve() != uploads or not path.is_relative_to(uploads) or not path.is_file():
            return None
        if get_settings().auth_enabled:
            owner_root = uploads / safe_user_slug(document.user_id)
            legacy_file = path.parent == uploads and path.stem == document.id
            if not (path.parent == owner_root or legacy_file) or path.stat().st_nlink != 1:
                return None
        return path
    except (OSError, RuntimeError, ValueError):
        return None


def raw_path(document: Document) -> Path | None:
    return None if document.source_type in {"text", "url"} else _stored_upload_path(document)


def clear_chunks(session: Session, document_id: str) -> None:
    session.execute(text("DELETE FROM chunk_fts WHERE document_id=:id"), {"id": document_id})
    session.execute(delete(Chunk).where(Chunk.document_id == document_id))


def raw_pages(session: Session, document: Document, ai_enhance: bool = False) -> list[ParsedPage]:
    """读取原始层（永久保留）：归档正文或原件；清洗层缺失时索引回退到这里。"""
    if document.source_type == "archive":
        result = session.scalar(select(ArchiveJob.result).where(
            ArchiveJob.document_id == document.id, ArchiveJob.user_id == document.user_id,
            ArchiveJob.status == "ready",
        ))
        if not result or not result.get("markdown"):
            raise ParseError("归档正文不存在")
        return [ParsedPage(result["markdown"], "归档正文")]
    path = _stored_upload_path(document)
    if path is None:
        raise ParseError("原始文件缺失，无法重新解析")
    if ai_enhance:
        return parse_file(path, document.source_type, ai_enhance=True)
    return parse_file(path, document.source_type)


def prepare_index(pages: list[ParsedPage]) -> PreparedIndex:
    """原始层分页 → 清洗层 → 切片/向量；索引只基于清洗后的正文。"""
    source_chars = sum(len(page.text) for page in pages)
    clean_pages, clean_stats = text_clean.clean_pages(pages)
    pieces = chunk_pages(clean_pages)
    if not pieces:
        raise ParseError("未提取到有效文字")
    vectors = embeddings.embed([piece.text for piece in pieces])
    if vectors and len(vectors) != len(pieces):
        raise ParseError("向量数量与文档片段不匹配")
    content_clean = "\n\n".join(page.text for page in clean_pages)
    return PreparedIndex(pages, pieces, vectors, content_clean, clean_stats, source_chars)


def index_document(session: Session, document: Document, *, commit: bool = True,
                   prepared=None, replace: bool = False, ai_enhance: bool = False) -> Document:
    """重建文档索引。

    replace=False（默认/既有行为）：旧片段退休保留（引用可回溯），活动片段替换；
    replace=True（清洗层重索引）：先硬删除该文档全部旧片段与 FTS（含历史退休行），
    再写入新片段，保证 (document_id, ordinal) 全表唯一、重复重索引不增行。
    """
    identifier = document.id
    previous_status = document.status
    try:
        if prepared is None:
            pages = raw_pages(session, document, ai_enhance=ai_enhance)
        prepared = prepared if prepared is not None else prepare_index(pages)
        pages, pieces, vectors = prepared.pages, prepared.pieces, prepared.vectors
        # 清洗结果与片段同事务落库：老数据 content_clean 为空时，上面的 raw_pages
        # 已回退原始层重新解析，因此升级后首次重索引即可补齐。
        document.content_clean = prepared.content_clean
        document.clean_stats = prepared.clean_stats
        from . import curation_changes
        if curation_changes.preserve_curated_reindex(session, document, pieces):
            if commit:
                session.commit()
            else:
                session.flush()
            return document
        if replace:
            # 硬替换：先删旧片段（含历史退休行）再写，避免 retired+active 同 ordinal 重复。
            # 版本快照先留存审计；chunks 无其它业务外键，chunk_fts 需手动同步删除。
            if session.scalar(select(func.count()).select_from(Chunk).where(
                    Chunk.document_id == document.id)):
                curation_changes.save_version(session, document, "reindex")
            session.execute(delete(CurationRetiredChunk).where(
                CurationRetiredChunk.chunk_id.in_(select(Chunk.id).where(
                    Chunk.document_id == document.id))))
            session.execute(delete(Chunk).where(Chunk.document_id == document.id))
        else:
            curation_changes.retire_chunks(session, document.id)
        if replace:
            session.execute(text("DELETE FROM chunk_fts WHERE document_id=:id"),
                            {"id": document.id})
        for index, piece in enumerate(pieces):
            chunk = Chunk(
                id=new_id(), user_id=document.user_id, document_id=document.id,
                ordinal=piece.ordinal, text=piece.text, heading=piece.heading, locator=piece.locator,
                embedding=vectors[index] if vectors else None,
                section_id=piece.section_id, source=piece.source,
            )
            session.add(chunk)
            session.execute(text(
                "INSERT INTO chunk_fts(text, heading, locator, chunk_id, document_id) "
                "VALUES (:text, :heading, :locator, :chunk_id, :document_id)"
            ), {"text": chunk.text, "heading": chunk.heading, "locator": chunk.locator,
                "chunk_id": chunk.id, "document_id": document.id})
        # 字符数保持原始层口径（不改现有字段语义）；清洗前后对比见 clean_stats。
        document.char_count = prepared.source_chars
        document.warnings = summarize_document_warnings(pages)
        document.status = "ready"
        document.error = None
        document.updated_at = now()
        if previous_status == "ready":
            from .document_profiles import bump_wisdom_revision
            bump_wisdom_revision(session, document.id, user_id=document.user_id)
        if commit:
            session.commit()
        else:
            session.flush()
    except Exception as exc:
        logger.warning("document_index_failed document_id=%s source_type=%s commit=%s error=%s",
                       identifier, document.source_type, commit, type(exc).__name__)
        if not commit:
            raise
        session.rollback()
        document = owned(session, Document, identifier)
        # 替换片段和 FTS 的事务已回滚，保留仍可用的旧索引与状态。
        document.status = previous_status if previous_status == "ready" else "failed"
        document.error = str(exc) if isinstance(exc, ParseError) else "文档索引失败，请检查文件后重试"
        document.updated_at = now()
        session.commit()
    return document


def validate_subject(session: Session, subject_id: str | None) -> None:
    if subject_id is not None and session.scalar(select(Subject.id).where(
        Subject.id == subject_id, Subject.user_id == current_user_id()
    )) is None:
        raise HTTPException(400, "学科不存在")


def patch_document(session: Session, user_id: str, document_id: str, body: DocumentPatch) -> Document:
    from .chapters import validate_chapter

    with document_write(session):
        document = owned_document(session, user_id, document_id, lock=True)
        subject_id, chapter_id = document.subject_id, document.chapter_id
        if "subject_id" in body.model_fields_set:
            subject_id = body.subject_id
            validate_subject(session, subject_id)
            if "chapter_id" not in body.model_fields_set and chapter_id:
                chapter = validate_chapter(session, chapter_id)
                if chapter.subject_id != subject_id:
                    chapter_id = None
        if "chapter_id" in body.model_fields_set:
            chapter = validate_chapter(session, body.chapter_id, subject_id)
            chapter_id = body.chapter_id
            if chapter:
                subject_id = chapter.subject_id
        title = body.title if body.title is not None else document.title
        is_answer = is_answer_document(document)
        new_answer = is_answer_document(document, title=title, tags=body.tags)
        if (subject_id != document.subject_id or (new_answer and not is_answer)) and has_folded_relation(
                session, document):
            raise HTTPException(409, "请先展开相关资料，再改变学科或答案资料归属")
        if is_answer and not new_answer:
            preserve_answer_role(document)
        scope_changed = (subject_id != document.subject_id) or (chapter_id != document.chapter_id)
        document.subject_id, document.chapter_id = subject_id, chapter_id
        for key, value in body.model_dump(exclude_none=True, exclude={"subject_id", "chapter_id"}).items():
            setattr(document, key, value)
        if scope_changed:
            from .document_profiles import bump_wisdom_revision
            bump_wisdom_revision(session, document.id, user_id=document.user_id)
    return document


def new_document(session: Session, *, title: str, source_type: str,
                 filename: str | None = None, source_url: str | None = None,
                 tags: list[str] | None = None, subject_id: str | None = None,
                 chapter_id: str | None = None) -> Document:
    validate_subject(session, subject_id)
    from .chapters import validate_chapter
    chapter = validate_chapter(session, chapter_id, subject_id)
    if chapter:
        subject_id = chapter.subject_id
    document = Document(
        id=new_id(), user_id=current_user_id(),
        title=title, source_type=source_type, filename=filename,
        source_url=source_url, tags=tags or [], subject_id=subject_id, chapter_id=chapter_id,
    )
    return document


_INGEST_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="doc-ingest")


def _persist_upload_file(session: Session, document: Document, content: bytes, suffix: str, *, commit: bool) -> bool:
    check_bytes(len(content))
    relative = Path("data") / "uploads"
    cloud = get_settings().auth_enabled
    if cloud:
        relative /= safe_user_slug(document.user_id)
    relative /= f"{document.id}{suffix}"
    try:
        path = STORAGE_ROOT / relative
        if cloud:
            uploads = (STORAGE_ROOT.resolve() / "data").resolve() / "uploads"
            expected = uploads / safe_user_slug(document.user_id) / relative.name
            if path.resolve() != expected:
                raise OSError("无效的上传文件路径")
        path.parent.mkdir(parents=True, exist_ok=True)
        if cloud:
            with path.open("xb") as handle:
                handle.write(content)
        else:
            path.write_bytes(content)
        document.file_path = relative.as_posix()
        session.add(document)
        if commit:
            session.commit()
        else:
            session.flush()
        return True
    except OSError as exc:
        logger.warning("document_save_failed document_id=%s error=%s", document.id, type(exc).__name__)
        if not commit:
            raise
        document.status = "failed"
        document.error = "文件保存失败，请检查磁盘空间与目录权限"
        session.add(document)
        session.commit()
        return False


def save_and_index(session: Session, document: Document, content: bytes, suffix: str,
                   *, commit: bool = True, prepared=None, ai_enhance: bool = False) -> Document:
    if not _persist_upload_file(session, document, content, suffix, commit=commit):
        return document
    return index_document(session, document, commit=commit, prepared=prepared, ai_enhance=ai_enhance)


def save_for_background_index(session: Session, document: Document, content: bytes, suffix: str) -> Document:
    """落盘文件并将文档标记为 processing，立即返回供后台串行线程池解析。"""
    document.status = "processing"
    document.error = None
    _persist_upload_file(session, document, content, suffix, commit=True)
    return document


def _apply_auto_classification(session: Session, document: Document) -> tuple[dict, bool]:
    from .classify import classify

    text_content = "\n".join(session.scalars(select(Chunk.text).where(
        Chunk.document_id == document.id, active_chunk()).order_by(Chunk.ordinal).limit(8)))
    result = classify(session, document.user_id, document.title + "\n" + text_content, "document")
    auto = result.get("confidence", 0) >= 0.75 and bool(result.get("subject_id"))
    auto = auto and document.subject_id in (None, result.get("subject_id"))
    auto = auto and document.chapter_id in (None, result.get("chapter_id"))
    if auto:
        document.subject_id = result["subject_id"]
        document.chapter_id = result.get("chapter_id")
        from ...models import KnowledgePoint
        from ..knowledge.knowledge import link_document
        for identifier in result.get("knowledge_point_ids", []):
            point = session.get(KnowledgePoint, identifier)
            if point and point.user_id == document.user_id and point.subject_id == document.subject_id:
                link_document(point, document.id)
        session.commit()
    return result, auto


def _run_background_index(document_id: str, auto_classify: bool, ai_enhance: bool = False) -> None:
    from ... import db as app_db

    with app_db.SessionLocal() as session:
        document = session.get(Document, document_id)
        if document is None or document.status != "processing":
            return
        same_user = ai_enhance and bound_user_id() == document.user_id
        with (nullcontext() if same_user else bind_user_context(document.user_id)):
            try:
                indexed = index_document(session, document, commit=True, ai_enhance=ai_enhance)
                if auto_classify and indexed.status == "ready":
                    _apply_auto_classification(session, indexed)
            except Exception as exc:
                logger.warning("background_index_failed document_id=%s error=%s", document_id, type(exc).__name__)
                session.rollback()
                doc = session.get(Document, document_id)
                if doc is not None and doc.status == "processing":
                    doc.status = "failed"
                    doc.error = str(exc) if isinstance(exc, ParseError) else "后台文档索引失败，请重试"
                    doc.updated_at = now()
                    session.commit()


def enqueue_background_index(document_id: str, *, auto_classify: bool = False, ai_enhance: bool = False) -> None:
    if ai_enhance:
        # Vision settings are resolved from the submitting user's request context.
        _INGEST_EXECUTOR.submit(copy_context().run, _run_background_index, document_id, auto_classify, True)
    else:
        _INGEST_EXECUTOR.submit(_run_background_index, document_id, auto_classify)


def recover_processing_documents() -> int:
    """应用启动时恢复上次中断的 processing 文档：有原件重新入队，无原件标失败。"""
    from ... import db as app_db

    recovered = 0
    with app_db.SessionLocal() as session:
        pending = list(session.scalars(select(Document).where(Document.status == "processing")))
        changed = False
        for doc in pending:
            if _stored_upload_path(doc) is not None:
                enqueue_background_index(doc.id, auto_classify=False)
                recovered += 1
            else:
                doc.status = "failed"
                doc.error = "原文件缺失，请重新上传"
                doc.updated_at = now()
                changed = True
        if changed:
            session.commit()
    return recovered


def ingestion_out(session, document, auto_classify=False):
    from .classify import classification_out

    result = None
    if auto_classify and document.status == "ready":
        raw_result, auto = _apply_auto_classification(session, document)
        result = classification_out(raw_result, auto)
    return document_out(session, document).model_copy(update={"classification": result})
