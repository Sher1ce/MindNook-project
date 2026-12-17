import logging
import re
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from hashlib import file_digest, sha256
from pathlib import Path
from shutil import copyfileobj

from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ...models.curation_models import CurationRetiredChunk, active_chunk
from ...config import ROOT_DIR, get_settings
from ...models import ArchiveJob, Chapter, Chunk, Document, PaperComparison, Subject, new_id, now
from ...schemas import DocumentOut, DocumentPatch
from ..platform.auth_context import current_user_id, safe_user_slug
from ..platform.heavy_work import HeavyWorkBusy, PDF_WORK, heavy_work_slot
from . import embeddings, text_clean, parsing
from ..platform.limits import check_bytes
from .chunking import chunk_pages, index_text
from .parsing import ParsedPage, ParseError, parse_failure, parse_file
from .pdf_quality import filter_actionable_warnings, summarize_document_warnings

STORAGE_ROOT = ROOT_DIR

logger = logging.getLogger(__name__)
ANSWER_ROLES = ("answer", "answers", "answer_key", "answer-key", "solution", "solutions")
_PDF_TYPES = {"pdf", "arxiv", "image", "pptx"}
ANSWER_NAME = re.compile(r"答案|解答|answer[\s_-]*key|solutions?\s*(?:\.|$)", re.I)
ANSWER_HEADING = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:(?:参考|标准)?答案(?:与解析)?|习题解答|解答|解析|answer[\s_-]*key|solutions?|rubric)"
    r"\s*(?:[:：]|$)", re.I | re.M,
)


def is_answer_document(document: Document, *, title: str | None = None, role: str | None = None,
                       tags: list[str] | None = None, metadata_only: bool = False) -> bool:
    metadata = (title if title is not None else document.title, document.filename or "",
                *(tags if tags is not None else document.tags or []))
    return ((role if role is not None else document.doc_role) in ANSWER_ROLES
            or any(isinstance(value, str) and (value in ANSWER_ROLES or ANSWER_NAME.search(value)) for value in metadata)
            or (not metadata_only and bool(ANSWER_HEADING.search(document.content_clean or ""))))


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
    """原始分页、净化后的正文、片段及向量。"""

    pages: list[ParsedPage]
    pieces: list
    vectors: list
    content_clean: str
    clean_stats: dict
    source_chars: int
    indexed_pages: int = 0


def owned(session: Session, model, identifier: str):
    result = session.scalar(select(model).where(
        model.id == identifier, model.user_id == current_user_id()
    ))
    if result is None or getattr(result, "deleted_at", None) is not None:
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
           if key not in parsing.OCR_STATE_FIELDS and key not in {
               "chunk_count", "folded_count", "subject_name", "raw_available", "chapter_name",
               "classification", "stale", "status", "warnings"}},
        **(document.ocr_state or {}),
        **{**states[document.id],
           "warnings": filter_actionable_warnings((document.warnings or []) +
               states[document.id].get("warnings", []))},
        chapter_name=chapters.get(document.chapter_id),
        raw_available=raw_path(document) is not None,
        subject_name=subjects.get(document.subject_id), chunk_count=counts[document.id][0],
        folded_count=counts[document.id][1],
        status="processing" if document.status == "ready" and document.ingest_classification_mode else document.status,
    ) for document in documents]


def visible_document_scopes(db: Session, user_id: str, subject_id: str | None, limit: int):
    from .document_scope import resolve_scopes

    return resolve_scopes(db, user_id, subject_id=subject_id, limit=limit, visible_only=True)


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
    _clear_fts(session, document_id)
    session.execute(delete(Chunk).where(Chunk.document_id == document_id))


def _clear_fts(session: Session, document_id: str) -> None:
    session.execute(text("DELETE FROM chunk_fts WHERE document_id=:id OR "
                         "chunk_id IN (SELECT id FROM chunks WHERE document_id=:id)"), {"id": document_id})


def _chunk_index_state(chunk):
    return (chunk.ordinal, chunk.text, chunk.heading, chunk.locator, chunk.section_id, chunk.source)


def _repair_fts(session: Session, document_id: str, chunks) -> None:
    from .curation_changes import _fts, indexed_text

    actual = list(session.execute(text(
        "SELECT chunk_id, text, heading, locator, document_id FROM chunk_fts WHERE document_id=:id OR "
        "chunk_id IN (SELECT id FROM chunks WHERE document_id=:id)"
    ), {"id": document_id}))
    expected = {(chunk.id, indexed_text(session, chunk), chunk.heading, chunk.locator, document_id) for chunk in chunks}
    if set(actual) != expected or len(actual) != len(expected):
        _clear_fts(session, document_id)
        for chunk in chunks:
            _fts(session, chunk)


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


def prepare_index(pages: list[ParsedPage], title="", subject="") -> PreparedIndex:
    """原始层分页 → 清洗层 → 切片/向量；索引只基于清洗后的正文。"""
    source_chars = sum(len(page.text) for page in pages)
    clean_pages, clean_stats = text_clean.clean_pages(pages)
    pieces = chunk_pages(clean_pages)
    if not pieces:
        if any(page.source == "ocr_pending" for page in pages):
            raise ParseError("OCR 超时或达到识别页数上限，请拆卷后重试")
        raise ParseError("未提取到有效文字")
    vectors = embeddings.embed([index_text(piece, title, subject) for piece in pieces]) or []
    if vectors and len(vectors) != len(pieces):
        raise ParseError("向量数量与文档片段不匹配")
    content_clean = "\n\n".join(page.text for page in clean_pages)
    indexed = sum(page.source != "ocr_pending" for page in clean_pages)
    return PreparedIndex(pages, pieces, vectors, content_clean, clean_stats, source_chars, indexed)


def index_document(session: Session, document: Document, *, commit: bool = True,
                   prepared=None, replace: bool = False, ai_enhance: bool = False) -> Document:
    """重建文档索引。

    replace=False（默认/既有行为）：旧片段退休保留（引用可回溯），活动片段替换；
    replace=True（清洗层重索引）：先硬删除该文档全部旧片段与 FTS（含历史退休行），
    再写入新片段，保证 (document_id, ordinal) 全表唯一、重复重索引不增行。
    """
    slot = heavy_work_slot(PDF_WORK) if prepared is None and document.source_type in _PDF_TYPES else nullcontext()
    with slot:
        return _index_document(session, document, commit=commit, prepared=prepared,
                               replace=replace, ai_enhance=ai_enhance)


def _index_document(session: Session, document: Document, *, commit: bool, prepared,
                    replace: bool, ai_enhance: bool) -> Document:
    identifier = document.id
    owner = document.user_id
    pages = []
    previous_status = document.status
    if previous_status == "processing" and document.char_count:
        previous_status = "ready"
    try:
        upload_hash = document.upload_hash
        if prepared is None:
            pages = raw_pages(session, document, ai_enhance=ai_enhance)
            if previous_status == "ready" or not upload_hash:
                upload = _stored_upload_path(document)
                if upload is not None:
                    upload_hash = _hash_file(upload)
        prepared = prepared if prepared is not None else prepare_index(pages, document.title, session.scalar(select(Subject.name).where(Subject.id == document.subject_id)))
        pages, pieces, vectors = prepared.pages, prepared.pieces, prepared.vectors
        if commit and session.get_bind().dialect.name == "sqlite":
            session.execute(text("BEGIN IMMEDIATE"))
        document = owned_document(session, owner, identifier, lock=True)
        if document.status != "processing":
            previous_status = document.status
        changed = _replace_live_chunks(session, document, pieces, vectors, replace=replace)
        # 清洗结果与片段同事务落库：老数据 content_clean 为空时，上面的 raw_pages
        # 已回退原始层重新解析，因此升级后首次重索引即可补齐。
        document.content_clean = prepared.content_clean
        document.clean_stats = prepared.clean_stats
        document.upload_hash = upload_hash
        # 字符数保持原始层口径（不改现有字段语义）；清洗前后对比见 clean_stats。
        document.char_count = prepared.source_chars
        parsing.record_ocr(document, pages, prepared.indexed_pages)
        document.warnings = summarize_document_warnings(pages)
        document.status = "ready"
        document.error = None
        document.updated_at = now()
        if previous_status == "ready" and changed:
            from .document_profiles import bump_wisdom_revision
            bump_wisdom_revision(session, document.id, user_id=document.user_id)
        if commit:
            session.commit()
        else:
            session.flush()
    except HeavyWorkBusy:
        session.rollback()
        raise
    except Exception as exc:
        logger.warning("document_index_failed document_id=%s source_type=%s commit=%s error=%s",
                       identifier, document.source_type, commit, type(exc).__name__)
        if not commit:
            raise
        session.rollback()
        document = owned_document(session, owner, identifier)
        # 替换片段和 FTS 的事务已回滚，保留仍可用的旧索引与状态。
        document.status = previous_status if previous_status == "ready" else "failed"
        if previous_status != "ready" and any(p.source == "ocr_pending" for p in pages):
            parsing.record_ocr(document, pages, 0)
        document.error = parse_failure(exc)
        document.updated_at = now()
        session.commit()
    return document


def _replace_live_chunks(session: Session, document: Document, pieces, vectors, *, replace: bool) -> bool:
    from . import curation_changes

    active = list(session.scalars(select(Chunk).where(
        Chunk.document_id == document.id, Chunk.user_id == document.user_id, active_chunk(),
    ).order_by(Chunk.ordinal, Chunk.id)))
    if curation_changes.preserve_curated_reindex(session, document, pieces):
        _repair_fts(session, document.id, active)
        return False
    if not replace and list(map(_chunk_index_state, active)) == list(map(_chunk_index_state, pieces)):
        for index, chunk in enumerate(active):
            chunk.embedding = vectors[index] if vectors else None
        _repair_fts(session, document.id, active)
        return False

    # Clear stale FTS rows before altering chunks, including rows with an inconsistent document_id.
    _clear_fts(session, document.id)
    if replace:
        if active:
            curation_changes.save_version(session, document, "reindex")
        session.execute(delete(CurationRetiredChunk).where(
            CurationRetiredChunk.chunk_id.in_(select(Chunk.id).where(Chunk.document_id == document.id))))
        session.execute(delete(Chunk).where(Chunk.document_id == document.id))
    else:
        curation_changes.retire_chunks(session, document.id)
    for index, piece in enumerate(pieces):
        chunk = Chunk(
            id=new_id(), user_id=document.user_id, document_id=document.id,
            ordinal=piece.ordinal, text=piece.text, heading=piece.heading, locator=piece.locator,
            embedding=vectors[index] if vectors else None, section_id=piece.section_id, source=piece.source,
        )
        session.add(chunk)
        curation_changes._fts(session, chunk)
    return True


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
        if body.model_fields_set & {"subject_id", "chapter_id"}:
            document.ingest_classification_mode = None
            document.ingest_classification = None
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


def _persist_upload_file(session: Session, document: Document, content: bytes | Path, suffix: str, *, commit: bool) -> bool:
    size = content.stat().st_size if isinstance(content, Path) else len(content)
    check_bytes(size)
    relative = Path("data") / "uploads"
    cloud = get_settings().auth_enabled
    if cloud:
        relative /= safe_user_slug(document.user_id)
    relative /= f"{document.id}{suffix}"
    created = False
    try:
        path = STORAGE_ROOT / relative
        if cloud:
            uploads = (STORAGE_ROOT.resolve() / "data").resolve() / "uploads"
            expected = uploads / safe_user_slug(document.user_id) / relative.name
            if path.resolve() != expected:
                raise OSError("无效的上传文件路径")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb" if cloud else "wb") as handle:
            created = True
            if isinstance(content, Path):
                with content.open("rb") as source:
                    copyfileobj(source, handle, 256 * 1024)
            else:
                handle.write(content)
        document.file_path = relative.as_posix()
        session.add(document)
        if commit:
            session.commit()
        else:
            session.flush()
        return True
    except OSError as exc:
        logger.warning("document_save_failed document_id=%s error=%s", document.id, type(exc).__name__)
        if created:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                logger.warning("partial_upload_cleanup_failed document_id=%s", document.id, exc_info=True)
        if not commit:
            raise
        document.status = "failed"
        document.error = "文件保存失败，请检查磁盘空间与目录权限"
        session.add(document)
        session.commit()
        return False


def _hash_file(path: Path) -> str:
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def _same_upload(document: Document, size: int, digest: str) -> bool:
    path = _stored_upload_path(document)
    try:
        return path is not None and path.stat().st_size == size and _hash_file(path) == digest
    except OSError:
        return False


def _save_upload(session: Session, document: Document, content: bytes | Path, suffix: str, *, commit: bool = True) -> Document:
    """Reserve a raw upload once per owner, even while its index is being prepared."""
    size = content.stat().st_size if isinstance(content, Path) else len(content)
    check_bytes(size)
    document.upload_hash = _hash_file(content) if isinstance(content, Path) else sha256(content).hexdigest()
    with (document_write(session) if commit else nullcontext()):
        matches = session.scalars(select(Document).where(
            Document.user_id == document.user_id,
            or_(Document.upload_hash == document.upload_hash, Document.upload_hash.is_(None)),
            Document.status.in_(("ready", "processing")), Document.superseded_by.is_(None),
            Document.file_path.is_not(None),
        ).order_by(Document.status.desc(), Document.upload_hash.desc(), Document.created_at, Document.id))
        for match in matches:
            if not _same_upload(match, size, document.upload_hash):
                continue
            if ((document.subject_id and match.subject_id != document.subject_id)
                    or (document.chapter_id and match.chapter_id != document.chapter_id)
                    or (is_answer_document(document, metadata_only=True)
                        != is_answer_document(match, metadata_only=True))):
                raise HTTPException(409, "相同内容已入库，请在原资料中调整学科、章节或答案归属")
            match.upload_hash = document.upload_hash
            return match
        _persist_upload_file(session, document, content, suffix, commit=False)
    return document


def save_and_index(session: Session, document: Document, content: bytes | Path, suffix: str,
                   *, commit: bool = True, prepared=None, ai_enhance: bool = False,
                   deduplicate: bool = False) -> Document:
    slot = heavy_work_slot(PDF_WORK) if prepared is None and document.source_type in _PDF_TYPES else nullcontext()
    with slot:
        if deduplicate:
            try:
                saved = _save_upload(session, document, content, suffix)
            except OSError as exc:
                raise HTTPException(500, "文件保存失败，请检查磁盘空间与目录权限") from exc
            if saved is not document:
                return saved
        elif not _persist_upload_file(session, document, content, suffix, commit=commit):
            return document
        return index_document(session, document, commit=commit, prepared=prepared, ai_enhance=ai_enhance)


def save_for_background_index(session: Session, document: Document, content: bytes | Path, suffix: str,
                              *, commit: bool = True) -> Document:
    """落盘文件并将文档标记为 processing，立即返回供后台串行线程池解析。"""
    document.status = "processing"
    document.error = None
    try:
        return _save_upload(session, document, content, suffix, commit=commit)
    except OSError as exc:
        raise HTTPException(500, "文件保存失败，请检查磁盘空间与目录权限") from exc
