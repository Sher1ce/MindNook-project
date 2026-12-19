"""Recoverable upload classification and read-only course recommendations."""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
from contextvars import Context, copy_context
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic

from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import SQLAlchemyError

from ...config import get_settings
from ...models import Chapter, Document, KnowledgePoint, Subject, now
from ...models.auth_models import AuthAccount
from ..knowledge.knowledge import link_document
from ..platform.auth_context import bind_user_context, bound_user_id
from ..platform.heavy_work import HeavyWorkBusy, OCR_CONCURRENCY, RETRY_AFTER_SECONDS
from ..platform.user_llm_secrets import bind_worker_llm_context
from . import documents, pdf_split
from .classify import candidate_catalog, classification_out, classify
from .document_scope import scopes_for_documents

logger = logging.getLogger(__name__)
_EXECUTOR = ThreadPoolExecutor(max_workers=OCR_CONCURRENCY, thread_name_prefix="doc-ingest")
_PENDING: dict[str, Context | None] = {}
_QUEUE_LOCK = Lock()
_paused = False
_running: set[str] = set()
_retry_at = 0.0
_LOCAL_TYPES = {"pdf", "text", "txt", "md", "docx"}


def classification_mode(document: Document, requested: bool | None) -> str | None:
    if requested is True:
        return "model"
    if requested is None and document.source_type in _LOCAL_TYPES:
        return "local"
    return None


def save_split_upload(session, content: bytes | Path, filename: str, *, tags: list[str], subject_id: str | None,
                      chapter_id: str | None, auto_classify: bool | None, ai_enhance: bool = False) -> tuple[list[Document], int]:
    """Stage all volumes before taking the database write lock, then save them as one batch."""
    staged = []
    created = []
    saved = []
    total_pages = 0
    with TemporaryDirectory(prefix="study-pdf-split-") as directory:
        with closing(pdf_split.split_pdf_bytes(content, filename)) as parts:
            for part in parts:
                path = Path(directory) / f"{len(staged) + 1}.pdf"
                path.write_bytes(part.content)
                staged.append((part.filename, path))
                total_pages += part.page_count
                del part
        try:
            with documents.document_write(session):
                for name, path in staged:
                    document = documents.new_document(
                        session, title=Path(name).stem, filename=name, source_type="pdf", tags=tags,
                        subject_id=subject_id, chapter_id=chapter_id,
                    )
                    document.ingest_classification_mode = classification_mode(document, auto_classify)
                    document.ingest_ai_enhance = ai_enhance
                    created.append(document)
                    saved.append(documents.save_for_background_index(
                        session, document, path, ".pdf", commit=False,
                    ))
        except Exception:
            for document in created:
                if path := documents.raw_path(document):
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        logger.warning("split_upload_cleanup_failed document_id=%s", document.id, exc_info=True)
            raise
    return saved, total_pages


def _suggestion(session, document, mode, *, worker):
    subject_id = document.subject_id
    chapter_id = document.chapter_id
    text = (document.content_clean or "")[:4096]
    title = document.title[:300]
    local_only = mode == "local" or chapter_id is not None or documents.is_answer_document(document)
    if not local_only and get_settings().auth_enabled:
        account = session.get(AuthAccount, document.user_id)
        local_only = account is None or not account.is_active
    local = None
    if local_only or document.source_type in _LOCAL_TYPES:
        local = classify(session, document.user_id, text, "document", subject_id=subject_id, local_title=title)
        if local_only or (local["subject_id"] and (subject_id is None or local["chapter_id"])):
            if chapter_id is not None:
                local["chapter_id"] = chapter_id
            return local, True
    context = bind_worker_llm_context(session, document.user_id) if worker else nullcontext()
    with context:
        result = classify(session, document.user_id, f"{title}\n{text}", "document",
                          subject_id=subject_id, bounded=True)
    if result.get("degraded") and local and local["subject_id"]:
        return local, True
    return result, False


def finish_classification(session, document, *, worker=False):
    from ..automation import chapter as propose_chapter
    mode = document.ingest_classification_mode
    if document.status != "ready" or mode is None:
        if propose_chapter(session, document):
            session.commit()
        return document
    identifier, user_id = document.id, document.user_id
    result, local_only = _suggestion(session, document, mode, worker=worker)
    session.rollback()
    with documents.document_write(session):
        current = session.scalar(select(Document).where(
            Document.id == identifier, Document.user_id == user_id
        ).with_for_update().execution_options(populate_existing=True))
        if current is None:
            raise HTTPException(404, "未找到指定记录")
        if current.ingest_classification_mode != mode or current.status != "ready":
            return current
        subject_id, chapter_id = result["subject_id"], result["chapter_id"]
        subject = session.get(Subject, subject_id) if subject_id else None
        usable = subject is not None and subject.user_id == user_id and current.subject_id in (None, subject_id)
        chapter = session.get(Chapter, chapter_id) if chapter_id and usable else None
        chapter_id = chapter.id if chapter and chapter.user_id == user_id and chapter.subject_id == subject_id else None
        auto = False
        if usable and not result["needs_confirmation"]:
            auto = current.subject_id is None or (not local_only and current.chapter_id is None and chapter_id is not None)
            current.subject_id = subject_id
            if not local_only and current.chapter_id is None:
                current.chapter_id = chapter_id
            for point_id in result["knowledge_point_ids"]:
                point = session.get(KnowledgePoint, point_id)
                if point and point.user_id == user_id and point.subject_id == subject_id:
                    link_document(point, current.id)
                    auto = True
        current.ingest_classification_mode = None
        current.ingest_classification = None if mode == "local" and not result["candidates"]["subjects"] else {
            "subject_id": subject_id if usable else None,
            "chapter_id": chapter_id,
            "knowledge_point_ids": result["knowledge_point_ids"] if usable else [],
            "confidence": result["confidence"] if usable else 0.0,
            "needs_confirmation": result["needs_confirmation"] or not usable,
            "reason": result["reason"],
            "auto": auto,
            "degraded": bool(result.get("degraded")),
        }
        propose_chapter(session, current)
    return current


def classification_result(session, document):
    stored = document.ingest_classification
    if not stored:
        return None
    catalog = candidate_catalog(session, document.user_id, document.subject_id)
    subjects = {row["id"]: row for row in catalog["subjects"]}
    chapters = {row["id"]: row for row in catalog["chapters"]}
    subject = subjects.get(stored["subject_id"])
    chapter = chapters.get(stored["chapter_id"])
    chapter = chapter if chapter and subject and chapter["subject_id"] == subject["id"] else None
    points = {row["id"] for row in catalog["knowledge_points"] if subject and row["subject_id"] == subject["id"]}
    public = {**stored, "candidates": catalog,
              "subject_id": subject["id"] if subject else None,
              "subject_name": subject["name"] if subject else None,
              "chapter_id": chapter["id"] if chapter else None,
              "chapter_name": chapter["name"] if chapter else None,
              "knowledge_point_ids": [key for key in stored["knowledge_point_ids"] if key in points]}
    if not subject:
        public.update(auto=False, confidence=0.0, needs_confirmation=True)
    scope_subject_id = document.subject_id or public["subject_id"]
    recommendation = None
    if scope_subject_id in subjects:
        candidate = Document(id=document.id, title=document.title, filename=document.filename,
                             subject_id=scope_subject_id, chapter_id=document.chapter_id or public["chapter_id"])
        scope = scopes_for_documents(session, document.user_id, [candidate],
                                     subject_id=scope_subject_id, recommend=True)[0]
        if scope["course_id"] and scope["reason"] != "ambiguous":
            recommendation = scope
    return {**classification_out(public, public["auto"]), "course_recommendation": recommendation}


def ingestion_out(session, document):
    identifier = document.id
    try:
        document = finish_classification(session, document)
    except SQLAlchemyError:
        session.rollback()
        logger.warning("upload_classification_write_failed document_id=%s", identifier)
    return documents.document_out(session, document).model_copy(
        update={"classification": classification_result(session, document)})


def _run_background_index(document_id: str, ai_enhance: bool = False) -> bool:
    from ... import db as app_db

    with app_db.SessionLocal() as session:
        document = session.get(Document, document_id)
        if document is None or document.status not in {"processing", "ready"}:
            return True
        owner = document.user_id
        same_user = bound_user_id() == owner
        with (nullcontext() if same_user else bind_user_context(owner)):
            try:
                if document.status == "processing":
                    enhance = document.ingest_ai_enhance
                    if enhance is None:
                        enhance = ai_enhance and same_user
                    with bind_worker_llm_context(session, owner) if enhance else nullcontext():
                        document = documents.index_document(session, document, ai_enhance=enhance)
                finish_classification(session, document, worker=True)
            except HeavyWorkBusy:
                return False  # Leave the committed processing row and file available for retry.
            except Exception as exc:
                logger.warning("background_index_failed document_id=%s error=%s", document_id, type(exc).__name__)
                session.rollback()
                document = session.get(Document, document_id)
                if document is not None and document.status == "processing":
                    document.status = "failed"
                    document.error = documents.parse_failure(exc)
                    document.updated_at = now()
                    session.commit()
    return True


def _dispatch(identifier, context):
    global _retry_at
    try:
        finished = (_run_background_index(identifier) if context is None else
                    context.run(_run_background_index, identifier, True))
    except Exception:
        logger.exception("background_index_dispatch_failed document_id=%s", identifier)
        finished = False
    with _QUEUE_LOCK:
        _running.remove(identifier)
        if finished:
            _PENDING.pop(identifier, None)
        else:
            _retry_at = monotonic() + RETRY_AFTER_SECONDS
    _schedule_background_index()


def _schedule_background_index() -> None:
    with _QUEUE_LOCK:
        if _paused or monotonic() < _retry_at:
            return
        for identifier, context in _PENDING.items():
            if len(_running) >= OCR_CONCURRENCY:
                break
            if identifier in _running:
                continue
            _running.add(identifier)
            try:
                _EXECUTOR.submit(_dispatch, identifier, context)
            except RuntimeError:
                _running.remove(identifier)
                logger.exception("background_index_executor_unavailable")
                break


def enqueue_background_index(document_id: str, *, ai_enhance: bool = False) -> None:
    with _QUEUE_LOCK:
        _PENDING.setdefault(document_id, copy_context() if ai_enhance else None)
    _schedule_background_index()


async def retry_background_index() -> None:
    while True:
        await asyncio.sleep(RETRY_AFTER_SECONDS)
        _schedule_background_index()


def set_background_index_paused(paused: bool) -> None:
    global _paused
    with _QUEUE_LOCK:
        _paused = paused


def recover_processing_documents() -> int:
    from ... import db as app_db

    identifiers = []
    with app_db.SessionLocal.begin() as session:
        rows = session.scalars(select(Document).where(or_(
            Document.status == "processing",
            and_(Document.status == "ready", Document.ingest_classification_mode.is_not(None)),
        )))
        for document in rows:
            if document.status == "ready" or documents._stored_upload_path(document) is not None:
                identifiers.append(document.id)
            else:
                document.status = "failed"
                document.error = "原文件缺失，请重新上传"
                document.updated_at = now()
    for identifier in identifiers:
        enqueue_background_index(identifier)
    return len(identifiers)


def waiting_documents():
    with _QUEUE_LOCK:
        return set(_PENDING).difference(_running)


def queue_snapshot(session, user_id):
    from sqlalchemy.orm import load_only

    query = select(Document).options(load_only(
        Document.id, Document.user_id, Document.title, Document.filename, Document.file_path,
        Document.status, Document.error, Document.updated_at,
    )).where(Document.user_id == user_id, Document.superseded_by.is_(None))
    with _QUEUE_LOCK:
        waiting = [key for key in _PENDING if key not in _running]
        active = _running.copy()
    recent = query.order_by(Document.updated_at.desc(), Document.id)
    rows = list(session.scalars(recent.where(or_(Document.status.in_(("processing", "failed")),
                                                Document.error.is_not(None)))))
    rows.extend(session.scalars(recent.where(Document.status == "ready", Document.error.is_(None)).limit(50)))
    owned = {row.id for row in rows}
    positions = {key: n for n, key in enumerate((key for key in waiting if key in owned), 1)}
    items = []
    for row in rows:
        path = documents._stored_upload_path(row)
        try:
            size = path.stat().st_size if path else None
        except OSError:
            size = None
        position = positions.get(row.id)
        status = "failed" if row.error else row.status
        if position or row.id in active:
            status = "queued" if position else "processing"
        items.append(dict(document_id=row.id, title=row.title, filename=row.filename,
                          size_bytes=size, status=status, position=position,
                          error=row.error, updated_at=row.updated_at))
    items.sort(key=lambda item: (0 if item["status"] == "processing" else 1 if item["position"] else 2,
                                 item["position"] or 0))
    return {"items": items, "concurrency": OCR_CONCURRENCY}


def reorder_queue(session, user_id, identifiers):
    with _QUEUE_LOCK:
        owned = set(session.scalars(select(Document.id).where(
            Document.user_id == user_id, Document.status == "processing")))
        waiting = [key for key in _PENDING if key in owned and key not in _running]
        selected = set(identifiers)
        if not selected.issubset(waiting):
            raise HTTPException(409, "队列已变化，请刷新后重试")
        order = iter(identifiers + [key for key in waiting if key not in selected])
        slots = set(waiting)
        keys = [next(order) if key in slots else key for key in _PENDING]
        reordered = {key: _PENDING[key] for key in keys}
        _PENDING.clear()
        _PENDING.update(reordered)


def delete_queued_documents(session, identifiers):
    from .document_deletion import delete_records

    with _QUEUE_LOCK:
        records = [documents.owned(session, Document, key) for key in identifiers]
        if any(row.id in _running or (row.status == "processing" and row.id not in _PENDING)
               for row in records):
            raise HTTPException(409, "正在解析的文档无法删除，请稍后重试")
        delete_records(session, records)
        for key in identifiers:
            _PENDING.pop(key, None)


def merge_uploads(session, identifiers, title):
    from shutil import copyfileobj
    from ..platform import limits
    from ..platform.heavy_work import PDF_WORK, heavy_work_slot

    rows = [documents.owned(session, Document, key) for key in identifiers]
    types = {row.source_type for row in rows}
    if types == {"pdf"}:
        suffix = ".pdf"
    elif types <= {"txt", "md", "text"}:
        suffix = ".md"
    else:
        raise HTTPException(422, "请选择同组 PDF 或纯文本、Markdown 文件")
    paths = [documents._stored_upload_path(row) for row in rows]
    if None in paths:
        raise HTTPException(422, "部分原文件缺失，请重新上传")
    limits.check_bytes(sum(path.stat().st_size for path in paths))
    with TemporaryDirectory(prefix="study-merge-") as directory:
        output = Path(directory) / ("merged" + suffix)
        if suffix == ".pdf":
            with heavy_work_slot(PDF_WORK):
                pdf_split.merge_files(paths, output)
        else:
            with output.open("wb") as target:
                for row, path in zip(rows, paths):
                    target.write(f"\n\n# {row.title}\n\n".encode())
                    with path.open("rb") as source:
                        copyfileobj(source, target, 256 * 1024)
        document = documents.new_document(session, title=title, filename=title + suffix,
                                          source_type=suffix[1:])
        saved = documents.save_for_background_index(session, document, output, suffix)
    if saved.status == "processing":
        enqueue_background_index(saved.id)
    return saved


def queue_reparse(session, document):
    with _QUEUE_LOCK:
        if document.id in _PENDING:
            raise HTTPException(409, "文档正在处理中，请稍后重试")
        with documents.document_write(session):
            session.refresh(document, with_for_update=True)
            if document.status == "processing":
                raise HTTPException(409, "文档正在处理中，请稍后重试")
            document.status = "processing"
            document.error = None
            document.updated_at = now()
        _PENDING[document.id] = None
    _schedule_background_index()
