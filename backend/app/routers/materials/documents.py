from typing import Annotated
from contextlib import contextmanager, nullcontext
from tempfile import TemporaryDirectory
from pathlib import Path
from time import perf_counter
from mimetypes import guess_type

import httpx
from bs4 import BeautifulSoup
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, PositiveInt
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ...models.curation_models import DocumentVersion, active_chunk
from ...schemas.curation_schemas import DocumentVersionDetail, DocumentVersionList
from ...db import get_db
from ...models import Chunk, Document, Subject
from ...schemas import (
    ArxivIn, AutoOrganizeApplyIn, AutoOrganizeApplyOut, AutoOrganizePreviewIn, AutoOrganizePreviewOut,
    DocumentAssistantAnalyzeOut, DocumentAssistantApplyIn, DocumentAssistantApplyOut,
    DocumentDetail, DocumentMergeIn, DocumentMergeOut, DocumentOut, DocumentPatch,
    DocumentSplitUploadOut, DocumentSummaryOut, DocumentUploadInspectionOut, DuplicateCandidatesOut,
    OK, SummarizeOut, TextIn, URLIn,
)
from ...services.materials import document_assistant, document_ingest, document_organizer, document_repair
from ...services.materials import documents as service
from ...services.materials import ocr, pdf_split
from ...services.platform import limits
from ...services.platform.auth_context import current_user_id
from ...services.platform.heavy_work import PDF_WORK, heavy_work_slot
from ...services.materials.downloads import download
from ...services.knowledge.knowledge import point_out, points_for_document
from ...services.materials.parsing import ParseError, parse_pptx
from ...services.materials.summarize import summarize_document

router = APIRouter(prefix="/documents", tags=["文档"])


class OCRRetryIn(BaseModel, extra="forbid"):
    pages: list[Annotated[PositiveInt, Field(strict=True)]] | None = Field(None, min_length=1, max_length=limits.MAX_PDF_PAGES)


@router.post("/{doc_id}/ocr/retry", response_model=DocumentOut)
def retry_ocr(doc_id: str, body: OCRRetryIn | None = None, db: Session = Depends(get_db)):
    from ...services.materials.parsing import retry_pending

    document = service.owned_document(db, current_user_id(), doc_id)
    return service.document_out(db, retry_pending(db, document, body.pages if body else None))


class RepairWeakPagesIn(BaseModel):
    page_numbers: list[int] | None = None
    max_pages: int = Field(10, ge=1, le=20)
    use_vision: bool = False


@router.get("", response_model=list[DocumentOut])
def list_documents(q: str = "", tag: str = "", subject_id: str | None = None,
                   limit: int = Query(100, ge=1, le=500),
                   include_superseded: bool = False,
                   db: Session = Depends(get_db)):
    query = select(Document).where(
        Document.user_id == current_user_id()
    )
    if not include_superseded:
        query = query.where(Document.superseded_by.is_(None))
    if subject_id is not None:
        query = query.where(Document.subject_id == (None if subject_id == "none" else subject_id))
    if q:
        query = query.where(func.instr(func.casefold(Document.title), q.casefold()) > 0)
    if tag:
        query = query.where(text("EXISTS (SELECT 1 FROM json_each(documents.tags) WHERE value=:tag)")).params(tag=tag)
    rows = db.scalars(query.order_by(Document.created_at.desc(), Document.id.desc()).limit(limit)).all()
    return service.documents_out(db, rows)


@router.post("/upload", response_model=DocumentOut)
def upload_document(file: UploadFile = File(...), tags: str = Form(""),
                    subject_id: str | None = Form(None),
                    chapter_id: str | None = Form(None), auto_classify: bool | None = Form(None),
                    background: bool = Form(False),
                    db: Session = Depends(get_db), ai_enhance: bool = Form(False)):
    filename = (file.filename or "上传文件").replace("\\", "/").rsplit("/", 1)[-1]
    suffix = Path(filename).suffix.lower()
    if suffix == ".ppt":
        raise HTTPException(400, "不支持旧版 .ppt 文件，请用 PowerPoint 或 WPS 另存为 .pptx 或 .pdf 后上传。")
    image = ocr.is_image(filename)
    if not image and suffix not in {".pdf", ".docx", ".pptx", ".md", ".txt", ".html", ".htm"}:
        raise HTTPException(422, "仅支持 PDF、DOCX、PPTX、Markdown、TXT 和 HTML 文件")
    slot = heavy_work_slot(PDF_WORK) if suffix == ".pdf" and not background else nullcontext()
    with _stage_upload(file, ocr.MAX_IMAGE_BYTES if image else limits.MAX_DOCUMENT_BYTES, image=image) as path, slot:
        document = _ingest_upload(db, path, filename, suffix, image=image, tags=tags, subject_id=subject_id,
                                  chapter_id=chapter_id, auto_classify=auto_classify, background=background,
                                  ai_enhance=ai_enhance)
    if background:
        return service.document_out(db, document)
    return document_ingest.ingestion_out(db, document)


@contextmanager
def _stage_upload(file: UploadFile, limit: int, *, image: bool = False):
    with TemporaryDirectory(prefix="study-upload-") as directory:
        path = Path(directory) / "upload"
        size = 0
        with path.open("wb") as target:
            while block := file.file.read(256 * 1024):
                size += len(block)
                if size > limit:
                    if image:
                        raise HTTPException(413, "图片超过 10MB，请压缩后再上传")
                    raise HTTPException(413, f"文件超过 {limit // 1048576}MB，请拆分或压缩后上传")
                target.write(block)
        yield path


@router.post("/inspect-upload", response_model=DocumentUploadInspectionOut)
def inspect_upload(file: UploadFile = File(...)):
    filename = (file.filename or "上传文件").replace("\\", "/").rsplit("/", 1)[-1]
    if Path(filename).suffix.lower() != ".pdf":
        with _stage_upload(file, limits.MAX_SPLIT_UPLOAD_BYTES) as path:
            return pdf_split.inspect_upload_size(filename, path.stat().st_size)
    try:
        with _stage_upload(file, limits.MAX_SPLIT_UPLOAD_BYTES) as path, heavy_work_slot(PDF_WORK):
            return pdf_split.inspect_pdf_upload(
                path, filename, limits.MAX_DOCUMENT_BYTES, limits.MAX_PDF_PAGES,
            )
    except pdf_split.PdfUploadError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/upload-split", response_model=DocumentSplitUploadOut)
def upload_split_document(file: UploadFile = File(...), tags: str = Form(""),
                          subject_id: str | None = Form(None), chapter_id: str | None = Form(None),
                          auto_classify: bool | None = Form(None), ai_enhance: bool = Form(False),
                          db: Session = Depends(get_db)):
    filename = (file.filename or "上传文件").replace("\\", "/").rsplit("/", 1)[-1]
    if Path(filename).suffix.lower() != ".pdf":
        raise HTTPException(422, "仅支持 PDF 文件拆卷上传")
    try:
        with _stage_upload(file, limits.MAX_SPLIT_UPLOAD_BYTES) as path, heavy_work_slot(PDF_WORK):
            documents, total_pages = document_ingest.save_split_upload(
                db, path, filename, tags=[tag.strip() for tag in tags.split(",") if tag.strip()],
                subject_id=subject_id, chapter_id=chapter_id, auto_classify=auto_classify,
                ai_enhance=ai_enhance is True,
            )
    except pdf_split.PdfUploadError as exc:
        raise HTTPException(422, str(exc)) from exc
    for document in documents:
        if document.status == "processing":
            document_ingest.enqueue_background_index(document.id, ai_enhance=ai_enhance)
    return {"parts": service.documents_out(db, documents), "total_pages": total_pages, "split_count": len(documents)}


def _ingest_upload(db: Session, content: Path, filename: str, suffix: str, *, image: bool, tags: str,
                   subject_id: str | None, chapter_id: str | None, auto_classify: bool | None,
                   background: bool, ai_enhance: bool) -> Document:
    if suffix == ".pptx":
        try:
            parse_pptx(content, validate_only=True)
        except ParseError as exc:
            raise HTTPException(400, str(exc)) from exc
    if image:
        try:
            limits.check_image(content)
        except limits.ResourceLimitError:
            raise
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    document = service.new_document(
        db, title=Path(filename).stem, filename=filename,
        source_type="image" if image else ("html" if suffix == ".htm" else suffix[1:]),
        tags=[tag.strip() for tag in tags.split(",") if tag.strip()],
        subject_id=subject_id, chapter_id=chapter_id,
    )
    document.ingest_classification_mode = document_ingest.classification_mode(document, auto_classify)
    document.ingest_ai_enhance = ai_enhance is True
    if background:
        saved = service.save_for_background_index(db, document, content, suffix)
        if saved.status == "processing":
            document_ingest.enqueue_background_index(saved.id, ai_enhance=ai_enhance is True)
        return saved
    return service.save_and_index(db, document, content, suffix, ai_enhance=ai_enhance is True, deduplicate=True)


@router.post("/text", response_model=DocumentOut)
def ingest_text(body: TextIn, db: Session = Depends(get_db)):
    document = service.new_document(db, title=body.title, source_type="text", tags=body.tags, source_url=body.source_url,
                                    subject_id=body.subject_id, chapter_id=body.chapter_id)
    document.ingest_classification_mode = document_ingest.classification_mode(document, body.auto_classify)
    saved = service.save_and_index(db, document, body.text.encode("utf-8"), ".txt", deduplicate=True)
    return document_ingest.ingestion_out(db, saved)


class QueueSelection(BaseModel):
    document_ids: list[str] = Field(min_length=1, max_length=100)

    def unique_ids(self):
        if len(set(self.document_ids)) != len(self.document_ids):
            raise HTTPException(422, "请勿重复选择文档")
        return self.document_ids


class MergeSelection(QueueSelection):
    title: str = Field("合并文档", min_length=1, max_length=150)


@router.get("/parse-queue")
def parse_queue(db: Session = Depends(get_db)):
    return document_ingest.queue_snapshot(db, current_user_id())


@router.post("/parse-queue/reorder")
def reorder_queue(body: QueueSelection, db: Session = Depends(get_db)):
    document_ingest.reorder_queue(db, current_user_id(), body.unique_ids())
    return parse_queue(db)


@router.post("/parse-queue/batch-delete")
def batch_delete(body: QueueSelection, db: Session = Depends(get_db)):
    document_ingest.delete_queued_documents(db, body.unique_ids())
    return {"deleted_ids": body.document_ids}


@router.post("/merge-parse", response_model=DocumentOut)
def merge_parse(body: MergeSelection, db: Session = Depends(get_db)):
    if len(body.document_ids) < 2:
        raise HTTPException(422, "请选择至少两份文档")
    try:
        document = document_ingest.merge_uploads(db, body.unique_ids(), body.title)
    except pdf_split.PdfUploadError as exc:
        raise HTTPException(422, str(exc)) from exc
    return service.document_out(db, document)


@router.get("/scopes")
def document_scopes(subject_id: str | None = None,
                    limit: int = Query(50, ge=1, le=50),
                    db: Session = Depends(get_db)):
    """批量返回资料归属（课程/讲次）供分组用；无法判定的字段为空并给 reason。"""
    identifier = (subject_id or "").strip()
    if identifier:
        service.owned(db, Subject, identifier)
    return service.visible_document_scopes(db, current_user_id(), identifier or None, limit)


@router.get("/search")
def search_document_content(q: str = "", subject_id: str | None = None,
                            limit: int = Query(10, ge=1, le=20),
                            db: Session = Depends(get_db)):
    """正文级搜索：FTS5 优先，无索引/无命中降级 LIKE（item.engine 标注）。"""
    query = q.strip()
    if not query:
        raise HTTPException(422, "搜索关键词不能为空")
    identifier = (subject_id or "").strip()
    if identifier:
        service.owned(db, Subject, identifier)
    return service.search_visible_content(db, current_user_id(), query, identifier or None, limit)


@router.get("/duplicates/candidates", response_model=DuplicateCandidatesOut)
def duplicate_candidates(subject_id: str | None = None, db: Session = Depends(get_db)):
    identifier = (subject_id or "").strip() or None
    if identifier:
        service.owned(db, Subject, identifier)
    return document_organizer.duplicate_candidates(db, current_user_id(), identifier)


@router.post("/auto-organize/preview", response_model=AutoOrganizePreviewOut)
def preview_auto_organize(body: AutoOrganizePreviewIn, db: Session = Depends(get_db)):
    identifier = (body.subject_id or "").strip()
    if identifier:
        service.owned(db, Subject, identifier)
    return document_organizer.preview_auto_organize(db, current_user_id(), body)


@router.post("/auto-organize/apply", response_model=AutoOrganizeApplyOut)
def apply_auto_organize(body: AutoOrganizeApplyIn, db: Session = Depends(get_db)):
    return document_organizer.apply_auto_organize(db, current_user_id(), body)


@router.post("/merge", response_model=DocumentMergeOut)
def merge_documents(body: DocumentMergeIn, db: Session = Depends(get_db)):
    primary = document_organizer.merge_documents(
        db, current_user_id(), body.primary_id, body.duplicate_ids, body.new_title)
    return {"primary": service.document_out(db, primary), "duplicate_ids": list(dict.fromkeys(body.duplicate_ids))}


@router.post("/{document_id}/unfold", response_model=DocumentOut)
def unfold_document(document_id: str, db: Session = Depends(get_db)):
    document = document_organizer.unfold_document(db, current_user_id(), document_id)
    return service.document_out(db, document)


@router.post("/{document_id}/assistant-analyze", response_model=DocumentAssistantAnalyzeOut)
def assistant_analyze(document_id: str, db: Session = Depends(get_db)):
    return document_assistant.assistant_analyze(db, current_user_id(), document_id)


@router.post("/{document_id}/assistant-apply", response_model=DocumentAssistantApplyOut)
def assistant_apply(document_id: str, body: DocumentAssistantApplyIn, db: Session = Depends(get_db)):
    result = document_assistant.assistant_apply(db, current_user_id(), document_id, body)
    return {**result, "document": service.document_out(db, result["document"])}


def download_document(db: Session, url: str, source_type: str, title: str | None = None,
                      tags: list[str] | None = None, subject_id: str | None = None,
                      chapter_id: str | None = None, auto_classify: bool = False):
    document = service.new_document(
        db, title=title or url, source_type=source_type, source_url=url, tags=tags,
        subject_id=subject_id, chapter_id=chapter_id,
    )
    try:
        response = download(url)
    except limits.ResourceLimitError:
        raise
    except (ValueError, httpx.InvalidURL) as exc:
        raise HTTPException(422, "请输入有效的 HTTP 或 HTTPS 地址，检查主机名与端口") from exc
    except httpx.HTTPError:
        document.status = "failed"
        document.error = "下载失败，请检查链接与网络连接"
        db.add(document)
        db.commit()
        return service.document_out(db, document)
    if source_type == "url":
        if not title:
            element = BeautifulSoup(response.text, "html.parser").title
            if element and element.get_text(strip=True):
                document.title = element.get_text(strip=True)
        content, suffix = response.text.encode("utf-8"), ".html"
    else:
        content, suffix = response.content, ".pdf"
    document.ingest_classification_mode = document_ingest.classification_mode(document, auto_classify)
    return document_ingest.ingestion_out(db, service.save_and_index(db, document, content, suffix, deduplicate=True))


@router.post("/ingest-url", response_model=DocumentOut)
def ingest_url(body: URLIn, db: Session = Depends(get_db)):
    return download_document(db, body.url, "url", tags=body.tags, subject_id=body.subject_id,
                             chapter_id=body.chapter_id, auto_classify=body.auto_classify)


@router.post("/ingest-arxiv", response_model=DocumentOut)
def ingest_arxiv(body: ArxivIn, db: Session = Depends(get_db)):
    return download_document(db, body.pdf_url, "arxiv", body.title, subject_id=body.subject_id,
                             chapter_id=body.chapter_id, auto_classify=body.auto_classify)


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(document_id: str, db: Session = Depends(get_db)):
    document = service.owned(db, Document, document_id)
    chunks = db.scalars(select(Chunk).where(active_chunk(), Chunk.document_id == document_id).order_by(Chunk.ordinal)).all()
    preview = "".join(chunk.text if index == 0 else chunk.text[80:]
                      for index, chunk in enumerate(chunks))[:500]
    return DocumentDetail(**service.document_out(db, document).model_dump(), preview=preview,
                          has_clean=bool(document.content_clean),
                          clean_stats=document.clean_stats or None).model_copy(
                              update={"classification": document_ingest.classification_result(db, document)})


@router.get("/{document_id}/file")
def pdf_file(document_id: str, db: Session = Depends(get_db)):
    from ...services.materials.pdf_context import original

    path = original(service.owned(db, Document, document_id))
    if not path:
        raise HTTPException(404, "无原版 PDF")
    return FileResponse(path, media_type="application/pdf", headers={"Cache-Control": "private, no-store"})


@router.get("/{document_id}/context")
def document_context(document_id: str, page: int | None = Query(None, ge=1),
                     chunk_id: str | None = Query(None, min_length=1, max_length=64),
                     quote: str | None = Query(None, min_length=1, max_length=500),
                     db: Session = Depends(get_db)):
    """Offsets are half-open Unicode code point ranges within each raw chunk."""
    from ...services.materials.chunking import page_number

    document = service.owned(db, Document, document_id)
    if page is None and chunk_id is None:
        raise HTTPException(422, "请提供 page 或 chunk_id")
    scope = select(Chunk.id, Chunk.ordinal, Chunk.locator, Chunk.bboxes).where(
        active_chunk(), Chunk.document_id == document.id, Chunk.user_id == document.user_id)
    if chunk_id is not None:
        scope = scope.where(Chunk.id == chunk_id)
    targets = [row for row in db.execute(scope.order_by(Chunk.ordinal, Chunk.id))
               if page is None or page_number(row.locator) == page]
    if not targets:
        raise HTTPException(404, "未找到对应原文")
    ids = {row.id for row in targets}
    neighbors = {targets[0].ordinal - 1, targets[-1].ordinal + 1}
    rows = db.execute(select(Chunk.id, Chunk.ordinal, Chunk.locator, Chunk.text).where(
        active_chunk(), Chunk.document_id == document.id, Chunk.user_id == document.user_id,
        Chunk.id.in_(ids) | Chunk.ordinal.in_(neighbors)).order_by(Chunk.ordinal, Chunk.id))
    chunks = []
    for row in rows:
        start = row.text.find(quote) if quote else 0
        highlight = None
        if row.id in ids and start >= 0:
            highlight = {"start": start, "end": start + len(quote or row.text)}
        chunks.append({"chunk_id": row.id, "ordinal": row.ordinal, "locator": row.locator,
                       "page": page_number(row.locator), "text": row.text,
                       "target": row.id in ids, "highlight": highlight})
    from ...services.materials.pdf_context import coordinates

    pdf = coordinates(document, (r.bboxes for r in targets), page or page_number(targets[0].locator), quote)
    return {"document_id": document.id, "chunks": chunks, **pdf}


@router.get("/{document_id}/content")
def get_content(document_id: str, db: Session = Depends(get_db)):
    document = service.owned(db, Document, document_id)
    chunks = db.scalars(select(Chunk).where(active_chunk(), Chunk.document_id == document_id)
                        .order_by(Chunk.ordinal)).all()
    text = "\n\n".join(chunk.text for chunk in chunks)
    limit = 400_000
    return {
        "id": document.id,
        "title": document.title,
        "filename": document.filename,
        "source_type": document.source_type,
        "text": text[:limit],
        "truncated": len(text) > limit,
        "char_count": len(text),
        "chunk_count": len(chunks),
    }


def _version_out(version: DocumentVersion) -> dict:
    snapshot = version.snapshot or {}
    chunks = snapshot.get("chunks") or []
    return {"id": version.id, "document_id": version.document_id, "job_id": version.job_id,
            "reason": version.reason, "content_hash": version.content_hash,
            "created_at": version.created_at, "title": snapshot.get("title") or "",
            "subject_id": snapshot.get("subject_id"), "chapter_id": snapshot.get("chapter_id"),
            "tags": list(snapshot.get("tags") or []),
            "char_count": snapshot.get("char_count") or 0, "chunk_count": len(chunks)}


@router.get("/{document_id}/versions", response_model=DocumentVersionList)
def list_versions(document_id: str, limit: int = Query(50, ge=1, le=200),
                  offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    document = service.owned(db, Document, document_id)
    query = select(DocumentVersion).where(
        DocumentVersion.user_id == document.user_id,
        DocumentVersion.document_id == document.id)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(DocumentVersion.created_at.desc(),
                                     DocumentVersion.id.desc()).limit(limit).offset(offset))
    return {"items": [_version_out(version) for version in rows], "total": total}


@router.get("/{document_id}/versions/{version_id}", response_model=DocumentVersionDetail)
def get_version(document_id: str, version_id: str, db: Session = Depends(get_db)):
    document = service.owned(db, Document, document_id)
    version = db.scalar(select(DocumentVersion).where(
        DocumentVersion.id == version_id, DocumentVersion.document_id == document.id,
        DocumentVersion.user_id == document.user_id))
    if version is None:
        raise HTTPException(404, "未找到指定版本")
    return {**_version_out(version), "snapshot": version.snapshot or {}}


@router.get("/{document_id}/raw")
def get_raw(document_id: str, db: Session = Depends(get_db)):
    document = service.owned(db, Document, document_id)
    path = service.raw_path(document)
    if path is None:
        raise HTTPException(404, "原始文件不存在")
    image_types = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                   ".webp": "image/webp", ".bmp": "image/bmp"}
    media_type = image_types.get(path.suffix.lower()) or guess_type(str(path))[0]
    if path.suffix.lower() in {".html", ".htm"}:
        return FileResponse(path, media_type="text/html", filename=document.filename or path.name,
                            content_disposition_type="attachment", headers={
                                "Content-Security-Policy": "sandbox; default-src 'none'; script-src 'none'",
                                "X-Content-Type-Options": "nosniff",
                            })
    return FileResponse(path, media_type=media_type or "application/octet-stream")


@router.get("/{document_id}/weak-pages")
def get_weak_pdf_pages(document_id: str, db: Session = Depends(get_db)):
    document = service.owned(db, Document, document_id)
    return {"document_id": document.id, "weak_pages": document_repair.identify_weak_pdf_pages(db, document),
            "warnings": service.filter_actionable_warnings(document.warnings or [])}


@router.get("/{document_id}/pages/{page_number}/image")
def get_pdf_page_image(document_id: str, page_number: int, db: Session = Depends(get_db)):
    document = service.owned(db, Document, document_id)
    png = document_repair.render_pdf_page_png(document_repair.pdf_upload_path(document), page_number)
    return Response(png, media_type="image/png", headers={
        "Cache-Control": "private, max-age=300",
        "X-Content-Type-Options": "nosniff",
    })


@router.post("/{document_id}/repair-weak-pages")
def repair_weak_pdf_pages(document_id: str, body: RepairWeakPagesIn, db: Session = Depends(get_db)):
    return document_repair.repair_pdf_weak_pages(
        db, current_user_id(), document_id, page_numbers=body.page_numbers,
        max_pages=body.max_pages, use_vision=body.use_vision,
    )


@router.patch("/{document_id}", response_model=DocumentOut)
def patch_document(document_id: str, body: DocumentPatch, db: Session = Depends(get_db)):
    document = service.patch_document(db, current_user_id(), document_id, body)
    return service.document_out(db, document)


@router.post("/{document_id}/reindex", response_model=DocumentOut)
def reindex_document(document_id: str, db: Session = Depends(get_db)):
    document = service.owned(db, Document, document_id)
    return service.document_out(db, service.index_document(db, document))


@router.post("/{document_id}/reparse", response_model=DocumentOut)
def reparse_document(document_id: str, background: bool = False, db: Session = Depends(get_db)):
    document = service.owned(db, Document, document_id)
    if document.status == "processing":
        raise HTTPException(409, "文档正在处理中，请稍后重试")
    if background:
        document_ingest.queue_reparse(db, document)
        return service.document_out(db, document)
    document = service.index_document(db, document)
    if document.error:
        raise HTTPException(422, document.error + "；原有片段已保留")
    return service.document_out(db, document)


@router.post("/{document_id}/summarize", response_model=SummarizeOut)
def summarize(document_id: str, db: Session = Depends(get_db)):
    document = service.owned(db, Document, document_id)
    started = perf_counter()
    summary, points = summarize_document(db, document)
    return SummarizeOut(document_id=document.id, summary=summary,
                        knowledge_points=[point_out(db, kp) for kp in points],
                        elapsed_ms=round((perf_counter() - started) * 1000))


@router.get("/{document_id}/summary", response_model=DocumentSummaryOut, response_model_exclude_unset=True)
def get_summary(document_id: str, db: Session = Depends(get_db)):
    document = service.owned(db, Document, document_id)
    return DocumentSummaryOut(summary=document.summary or None, status=document.summary_status,
                              **service.history_state(db, document),
                              knowledge_points=[point_out(db, kp) for kp in points_for_document(db, document)])


@router.delete("/{document_id}", response_model=OK)
def delete_document(document_id: str, db: Session = Depends(get_db)):
    document = service.owned(db, Document, document_id)
    document_ingest.delete_queued_documents(db, [document.id])
    return OK()
