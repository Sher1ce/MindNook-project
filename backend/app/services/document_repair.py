"""Inspect and repair individual pages of a stored PDF."""

import logging
import re
from collections import defaultdict
from contextlib import ExitStack, closing, contextmanager
from io import BytesIO
from math import ceil, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

import pdfplumber
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..config import get_settings
from ..curation_models import CurationRetiredChunk, active_chunk
from ..models import Chunk, Document, new_id, now
from . import curation_changes, documents, limits, ocr, ocr_vision, pdf_quality, text_clean
from .chunking import OVERLAP, chunk_pages
from .document_profiles import bump_wisdom_revision
from .parsing import ParsedPage, clean_text
from .pdf_layout import rebuild_lines

logger = logging.getLogger(__name__)
_PAGE_LOCATOR = re.compile(r"p\.([1-9][0-9]{0,8})(?:#[0-9]+)?")
_UNKNOWN_GLYPH = re.compile(r"⟦PUA:[^⟧]*⟧|\[无法辨认\]|⟦\?⟧")
_RENDER_LOCK = pdf_quality.RENDER_LOCK
_MIN_PAGE_CHARS = 30
_VISION_BUDGET = 2


def pdf_upload_path(document: Document) -> Path:
    if document.source_type != "pdf":
        raise HTTPException(422, "仅支持上传的 PDF 文档")
    path = documents._stored_upload_path(document)
    if path is None:
        raise HTTPException(404, "PDF 原始文件不存在")
    return path


@contextmanager
def _open_pdf(path: Path):
    with ExitStack() as stack:
        try:
            limits.check_bytes(path.stat().st_size)
            stream = stack.enter_context(path.open("rb"))
            pdf = stack.enter_context(pdfplumber.open(stream))
            pages = pdf.pages
        except limits.ResourceLimitError as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(422, "无法读取 PDF 原文件，请检查文件是否损坏") from exc
        if len(pages) > limits.MAX_PDF_PAGES:
            raise HTTPException(422, "PDF 页数超过处理上限，请拆分后重试")
        yield pages


def _validate_page(page_number: int, total: int) -> None:
    if not 1 <= page_number <= total:
        raise HTTPException(422, "页码超出 PDF 范围")


def _check_render_size(width: float, height: float, dpi: int) -> None:
    scale = dpi / 72
    if (not all(isfinite(side) and side > 0 for side in (width, height))
            or ceil(width * scale) * ceil(height * scale) > limits.MAX_IMAGE_PIXELS):
        raise HTTPException(422, "PDF 页面像素超过处理上限")


def _png(image) -> bytes:
    with BytesIO() as output:
        image.save(output, format="PNG")
        return output.getvalue()


def render_pdf_page_png(pdf_path: Path, page_number: int, *, dpi: int = 150) -> bytes:
    if dpi <= 0:
        raise ValueError("DPI 必须为正数")
    try:
        import pypdfium2

        limits.check_bytes(pdf_path.stat().st_size)
        with _RENDER_LOCK, pypdfium2.PdfDocument(pdf_path) as pdf:
            _validate_page(page_number, len(pdf))
            with closing(pdf[page_number - 1]) as page:
                _check_render_size(*page.get_size(), dpi)
                with closing(page.render(scale=dpi / 72)) as bitmap, bitmap.to_pil() as image:
                    return _png(image)
    except HTTPException:
        raise
    except Exception:
        logger.debug("PDFium 渲染失败，尝试 pdfplumber", exc_info=True)

    with _open_pdf(pdf_path) as pages:
        _validate_page(page_number, len(pages))
        page = pages[page_number - 1]
        _check_render_size(page.width, page.height, dpi)
        try:
            with _RENDER_LOCK, page.to_image(resolution=dpi).original as image:
                return _png(image)
        except Exception as exc:
            raise HTTPException(422, "无法渲染 PDF 页面") from exc


def _page_of(chunk: Chunk) -> int | None:
    match = _PAGE_LOCATOR.fullmatch(chunk.locator or "")
    return int(match[1]) if match else None


def _active_chunks(db: Session, document: Document) -> list[Chunk]:
    return list(db.scalars(select(Chunk).where(
        Chunk.document_id == document.id, Chunk.user_id == document.user_id, active_chunk(),
    ).order_by(Chunk.ordinal, Chunk.id)))


def _join_chunks(chunks: list[Chunk]) -> str:
    parts = []
    previous = None
    for chunk in chunks:
        if (previous is not None and len(previous.text) >= OVERLAP and len(chunk.text) > OVERLAP
                and previous.section_id == chunk.section_id
                and previous.text[-OVERLAP:] == chunk.text[:OVERLAP]):
            parts.append(chunk.text[OVERLAP:])
        else:
            if parts:
                parts.append("\n\n")
            parts.append(chunk.text)
        previous = chunk
    return "".join(parts)


def _group_chunks(chunks: list[Chunk]) -> dict[int, list[Chunk]]:
    by_page = defaultdict(list)
    for chunk in chunks:
        if (number := _page_of(chunk)) is not None:
            by_page[number].append(chunk)
    return by_page


def _char_count(body: str) -> int:
    return sum(not char.isspace() for char in body)


def _weak(body: str) -> bool:
    return _char_count(body) < _MIN_PAGE_CHARS or "⟦PUA:" in body


def identify_weak_pdf_pages(db: Session, document: Document) -> list[int]:
    with _open_pdf(pdf_upload_path(document)) as pages:
        total = len(pages)
    by_page = _group_chunks(_active_chunks(db, document))
    return [number for number in range(1, total + 1) if _weak(_join_chunks(by_page.get(number, [])))]


def _vision_text(path: Path, number: int) -> str:
    try:
        with TemporaryDirectory(prefix="study-pdf-vision-") as directory:
            image_path = Path(directory) / "page.png"
            image_path.write_bytes(render_pdf_page_png(path, number, dpi=200))
            return clean_text(ocr_vision.extract_vision_markdown(image_path))
    except Exception:
        logger.warning("PDF 单页视觉补识失败 page=%s", number)
        return ""


def _short_page_ocr(path: Path, number: int) -> str:
    try:
        with TemporaryDirectory(prefix="study-pdf-repair-") as directory:
            image_path = Path(directory) / "page.png"
            image_path.write_bytes(render_pdf_page_png(path, number, dpi=200))
            return clean_text("\n".join(ocr.extract_lines(image_path)))
    except (HTTPException, OSError, ocr.OcrError):
        logger.warning("PDF 短页本地补识失败 page=%s", number)
        return ""


def _quality_rank(body: str) -> tuple[bool, int, bool, int]:
    count = _char_count(body)
    unknown = len(_UNKNOWN_GLYPH.findall(body))
    return bool(count), -unknown, count >= _MIN_PAGE_CHARS, count


def _improves(candidate: str, old: str) -> bool:
    return (_quality_rank(candidate) > _quality_rank(old)
            and _char_count(_UNKNOWN_GLYPH.sub("", candidate)) >= _char_count(_UNKNOWN_GLYPH.sub("", old)))


def _recover_page(path: Path, number: int, page) -> tuple[str, str, str]:
    try:
        lines = rebuild_lines(page.chars, page.edges)
        quality = pdf_quality.inspect_page(page.chars, lines)
        native = clean_text("\n".join(line["text"] for line in lines))
        if get_settings().pdf_ocr_fallback:
            _check_render_size(page.width, page.height, 200)
        with _RENDER_LOCK:
            recovered, _, source = pdf_quality.recover_page(page, lines, quality)
        candidate = clean_text("\n".join(line["text"] for line in recovered))
        if (get_settings().pdf_ocr_fallback and 0 < _char_count(candidate) < _MIN_PAGE_CHARS
                and not (quality["pua_count"] or quality["missing_symbols"])):
            local = _short_page_ocr(path, number)
            if _improves(local, candidate):
                candidate, source = local, "ocr_fallback"
        return native, candidate, source
    except Exception:
        logger.warning("PDF 单页本地补识失败 page=%s", number)
        return "", "", "pdf_layout"


def _separate_spill(old_body: str, native: str, previous: list[Chunk]) -> tuple[str, str] | None:
    # Legacy chunks can cross page boundaries. The layout parser joins lines with
    # single newlines, while the chunker joins pages with a blank line.
    first, separator, spill = old_body.partition("\n\n")
    if separator and first == native:
        return first, spill
    if separator and previous and all(chunk.source in {None, "pdf_layout"} for chunk in previous):
        if "".join(old_body.split()) != "".join(native.split()):
            return None
    return old_body, ""


def _summarize(page_text: dict[int, str], total: int) -> tuple[list[int], list[str]]:
    weak = []
    pages = []
    for number in range(1, total + 1):
        body = page_text.get(number, "")
        quality = pdf_quality.inspect_page([], [{"text": line} for line in body.splitlines()])
        warnings = quality["warnings"]
        if _weak(body):
            weak.append(number)
        if _char_count(body) < _MIN_PAGE_CHARS:
            warnings.append("解析质量警告：该页未提取到文字或提取文字过少")
        pages.append(ParsedPage(body, f"p.{number}", warnings))
    return weak, pdf_quality.summarize_document_warnings(pages)


def _write_chunks(db: Session, document: Document, chunks: list[Chunk],
                  replacements: dict[int, list[Chunk]]) -> list[Chunk]:
    curation_changes.save_version(db, document, "repair-weak-pages")
    kept = []
    for chunk in chunks:
        if _page_of(chunk) in replacements:
            db.add(CurationRetiredChunk(chunk_id=chunk.id))
            db.execute(text("DELETE FROM chunk_fts WHERE chunk_id=:id"), {"id": chunk.id})
        else:
            kept.append(chunk)
    for number in sorted(replacements):
        position = next(
            (i for i, chunk in enumerate(kept) if (_page_of(chunk) or 0) > number), len(kept),
        )
        kept[position:position] = replacements[number]
    ordinal = 0
    for chunk in kept:
        ordinal = max(ordinal + 1, chunk.ordinal)
        chunk.ordinal = ordinal
    for page_chunks in replacements.values():
        for chunk in page_chunks:
            db.add(chunk)
            curation_changes._fts(db, chunk)
    return kept


def repair_pdf_weak_pages(db: Session, user_id: str, document_id: str, *,
                          page_numbers: list[int] | None = None, max_pages: int = 10,
                          use_vision: bool = False) -> dict:
    document = documents.owned(db, Document, document_id)
    if user_id != document.user_id:
        raise HTTPException(404, "未找到指定记录")
    if document.status == "processing":
        raise HTTPException(409, "文档正在处理中，请稍后重试")
    if not 1 <= max_pages <= 20:
        raise HTTPException(422, "补识页数上限须在 1 至 20 之间")
    path = pdf_upload_path(document)
    revision = document.updated_at
    chunks = _active_chunks(db, document)
    chunk_ids = [chunk.id for chunk in chunks]
    by_page = _group_chunks(chunks)
    page_text = {number: _join_chunks(group) for number, group in by_page.items()}
    settings = get_settings()
    vision_left = _VISION_BUDGET if use_vision and settings.vision_model.strip() else 0
    recovered_pages = {}
    raw_delta = 0
    clean_delta = 0
    with _open_pdf(path) as pages:
        total = len(pages)
        if page_numbers is None:
            targets = [number for number in range(1, total + 1) if _weak(page_text.get(number, ""))]
        else:
            targets = list(dict.fromkeys(page_numbers))
            for number in targets:
                _validate_page(number, total)
        for number in targets[:max_pages]:
            native, candidate, source = _recover_page(path, number, pages[number - 1])
            if vision_left and _weak(candidate):
                vision_left -= 1
                vision = _vision_text(path, number)
                if _improves(vision, candidate):
                    candidate, source = vision, "vision"
            previous = by_page.get(number, [])
            native_clean = text_clean.clean_text(native)[0]
            layout = _separate_spill(page_text.get(number, ""), native_clean, previous)
            if layout is None:
                continue
            old_body, spill = layout
            locator = f"p.{number}"
            cleaned, _ = text_clean.clean_pages([ParsedPage(candidate, locator, source=source)])
            if not cleaned or not _improves(cleaned[0].text, old_body):
                continue
            raw_delta += len(candidate) - (len(native) if native_clean == old_body else len(old_body))
            clean_delta += len(cleaned[0].text) - len(old_body)
            if spill:
                cleaned[0].text += "\n\n" + spill
            page_text[number] = cleaned[0].text
            recovered_pages[number] = chunk_pages(cleaned)

    remaining, warnings = _summarize(page_text, total)
    pieces = [piece for group in recovered_pages.values() for piece in group]
    vectors = documents.embeddings.embed([piece.text for piece in pieces]) if pieces else None
    vectors = iter(vectors or [None] * len(pieces))
    replacements = {}
    for number, group in recovered_pages.items():
        existing = by_page.get(number, [])
        replacements[number] = [
            Chunk(id=new_id(), user_id=user_id, document_id=document_id, text=piece.text,
                  ordinal=piece.ordinal, locator=f"p.{number}#{piece.ordinal}", heading=piece.heading,
                  embedding=next(vectors), source=piece.source,
                  section_id=piece.section_id or (existing[0].section_id if existing else None))
            for piece in group
        ]

    with documents.document_write(db):
        document = documents.owned_document(db, user_id, document_id, lock=True)
        current = _active_chunks(db, document)
        if document.updated_at != revision or [chunk.id for chunk in current] != chunk_ids:
            raise HTTPException(409, "文档已变化，请重试补识")
        if replacements:
            updated = _write_chunks(db, document, current, replacements)
            document.content_clean = _join_chunks(updated)
            document.char_count = max(0, document.char_count + raw_delta)
            if document.clean_stats:
                document.clean_stats = {
                    **document.clean_stats, "chars_before": document.char_count,
                    "chars_after": max(0, document.clean_stats.get("chars_after", 0) + clean_delta),
                }
            if len(remaining) < total:
                document.status, document.error = "ready", None
            document.updated_at = now()
            bump_wisdom_revision(db, document_id, user_id=user_id)
        document.warnings = warnings
    return {"document_id": document_id, "repaired_pages": sorted(replacements),
            "remaining_weak_pages": remaining, "warnings": warnings, "chunks_updated": len(pieces)}
