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
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ...config import get_settings
from ...models.curation_models import CurationRetiredChunk, active_chunk
from ...models import Chunk, Document, new_id, now
from . import curation_changes, document_ingest, documents, ocr, ocr_transcription, ocr_vision, pdf_quality, text_clean
from ..platform import limits
from ..platform.heavy_work import PDF_WORK, guard_heavy_work
from .chunking import OVERLAP, chunk_pages
from .document_profiles import bump_wisdom_revision
from .parsing import ParsedPage, _native_markdown, clean_text
from .pdf_layout import rebuild_lines

logger = logging.getLogger(__name__)
_PAGE_LOCATOR = re.compile(r"p\.([1-9][0-9]{0,8})(?:#[0-9]+)?")
_UNKNOWN_GLYPH = re.compile(r"⟦PUA:[^⟧]*⟧|\[无法辨认\]|⟦\?⟧|" + pdf_quality.PUA.pattern)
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


@guard_heavy_work(PDF_WORK)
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
    return _char_count(body) < _MIN_PAGE_CHARS or bool(_UNKNOWN_GLYPH.search(body))


def _native_text(page, path: Path | None = None) -> str | None:
    try:
        lines = rebuild_lines(page.chars, page.edges)
        layout = clean_text("\n".join(line["text"] for line in lines))
        if path is not None:
            image_count = len(getattr(page, "images", []) or [])
            if not pdf_quality.inspect_page(page.chars, lines, image_count)["needs_ocr"]:
                index = page.page_number - 1
                layout = _native_markdown(path, [index]).get(index, layout)
        return text_clean.clean_text(layout)[0]
    except Exception:
        logger.warning("PDF 页边界核对失败 page=%s", page.page_number)
        return None


def _split_page(body: str, native: str, *, allow_partial: bool = True) -> tuple[str, str] | None:
    normalized = "".join(native.split())
    # Keep internal paragraph separators when the full native page matches.
    for count in (native.count("\n\n"), 0):
        parts = body.split("\n\n", count + 1)
        first = "\n\n".join(parts[:count + 1])
        if "".join(first.split()) == normalized:
            return first, parts[-1] if len(parts) > count + 1 else ""
    # A short or damaged stored fragment can still be anchored to the native prefix.
    first, _, tail = body.partition("\n\n")
    prefix = "".join(_UNKNOWN_GLYPH.sub("", first).split())
    if allow_partial and prefix and normalized.startswith(prefix) and _weak(first):
        return first, tail
    return None


def _anchor_spill(body: str, pages, start: int, stop: int, path: Path | None = None) -> tuple[str, str] | None:
    for number in range(start, stop):
        native = _native_text(pages[number - 1], path)
        if native == "":
            continue
        if native is None or _weak(native):
            break
        matches = []
        for boundary in re.finditer("\n\n", body):
            tail = body[boundary.end():]
            if _split_page(tail, native, allow_partial=False):
                matches.append((body[:boundary.start()], tail))
                if len(matches) > 1:
                    return None
        return matches[0] if matches else None
    return None


def _page_layout(
    pages, by_page: dict[int, list[Chunk]], path: Path | None = None,
) -> tuple[dict[int, str], dict[int, int], set[int]]:
    page_text = {number: _join_chunks(group) for number, group in by_page.items()}
    origins = {}
    blocked = set()
    starts = sorted(number for number in by_page if number <= len(pages))
    for number, stop in zip(starts, [*starts[1:], len(pages) + 1]):
        body = page_text[number]
        if "\n\n" not in body or number == len(pages):
            continue
        markdown_path = path if by_page[number][0].source == "pdf_markdown" else None
        native = _native_text(pages[number - 1], markdown_path)
        split = _split_page(body, native) if native else None
        if split is None:
            # A later native page may prove coverage without proving the earlier edit boundary.
            blocked.update(range(number, min(stop + 1, len(pages) + 1)))
            split = _anchor_spill(body, pages, number + 1, stop, markdown_path)
        if split is None:
            continue
        first, spill = split
        attributed = {}
        for following in range(number + 1, stop):
            if not spill:
                break
            native = _native_text(pages[following - 1], markdown_path)
            if native == "":
                continue
            split = _split_page(spill, native) if native else None
            if split is None:
                break
            attributed[following], spill = split
        if spill:
            blocked.update(range(number, min(stop + 1, len(pages) + 1)))
        page_text.update(attributed)
        page_text[number] = first
        origins.update(dict.fromkeys(attributed, number))
    return page_text, origins, blocked


@guard_heavy_work(PDF_WORK)
def identify_weak_pdf_pages(db: Session, document: Document) -> list[int]:
    by_page = _group_chunks(_active_chunks(db, document))
    path = pdf_upload_path(document)
    with _open_pdf(path) as pages:
        page_text, _, _ = _page_layout(pages, by_page, path)
        return [number for number in range(1, len(pages) + 1) if _weak(page_text.get(number, ""))]


def _vision_text(path: Path, number: int) -> str:
    try:
        with TemporaryDirectory(prefix="study-pdf-vision-") as directory:
            image_path = Path(directory) / "page.png"
            image_path.write_bytes(render_pdf_page_png(path, number, dpi=200))
            markdown, warning = ocr_transcription.transcribe_page(image_path, local_fallback=False)
            if warning:
                logger.warning("PDF 单页转写失败 page=%s", number)
            return clean_text(markdown)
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
        image_count = len(getattr(page, "images", []) or [])
        quality = pdf_quality.inspect_page(page.chars, lines, image_count)
        native = clean_text("\n".join(line["text"] for line in lines))
        if get_settings().pdf_ocr_fallback:
            _check_render_size(page.width, page.height, 200)
        with _RENDER_LOCK:
            recovered, _, source = pdf_quality.recover_page(page, lines, quality)
        candidate = clean_text("\n".join(line["text"] for line in recovered))
        if not quality["needs_ocr"] and (markdown := _native_markdown(path, [number - 1]).get(number - 1)):
            native, candidate, source = markdown, markdown, "pdf_markdown"
        if (get_settings().pdf_ocr_fallback and 0 < _char_count(candidate) < _MIN_PAGE_CHARS
                and not (quality["low_text_image_page"] or quality["pua_count"] or quality["missing_symbols"])):
            local = _short_page_ocr(path, number)
            if _improves(local, candidate):
                candidate, source = local, "ocr_fallback"
        return native, candidate, source
    except Exception:
        logger.warning("PDF 单页本地补识失败 page=%s", number)
        return "", "", "pdf_layout"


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
        elif _weak(body) and not quality["pua_count"]:
            warnings.append("解析质量警告：该页有未辨认符号")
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


@guard_heavy_work(PDF_WORK)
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
    settings = get_settings()
    vision_left = _VISION_BUDGET if use_vision and (
        settings.ocr_transcribe_url.strip() or ocr_vision.vision_available(settings)
    ) else 0
    recovered_pages = {}
    repaired = set()
    raw_delta = 0
    clean_delta = 0
    with _open_pdf(path) as pages:
        total = len(pages)
        page_text, origins, blocked = _page_layout(pages, by_page, path)
        if page_numbers is None:
            targets = [number for number in range(1, total + 1) if _weak(page_text.get(number, ""))]
        else:
            targets = list(dict.fromkeys(page_numbers))
            for number in targets:
                _validate_page(number, total)
        for number in targets[:max_pages]:
            old_body = page_text.get(number, "")
            if number in blocked or (number in origins and not _weak(old_body)):
                continue
            native, candidate, source = _recover_page(path, number, pages[number - 1])
            if vision_left and _weak(candidate):
                vision_left -= 1
                vision = _vision_text(path, number)
                if _improves(vision, candidate):
                    candidate, source = vision, "vision"
            native_clean = text_clean.clean_text(native)[0]
            locator = f"p.{number}"
            cleaned, _ = text_clean.clean_pages([ParsedPage(candidate, locator, source=source)])
            if not cleaned or not _improves(cleaned[0].text, old_body):
                continue
            raw_delta += len(candidate) - (len(native) if native_clean == old_body else len(old_body))
            clean_delta += len(cleaned[0].text) - len(old_body)
            page_text[number] = cleaned[0].text
            recovered_pages[number] = chunk_pages(cleaned)
            repaired.add(number)

    changed_origins = {origins.get(number, number) for number in repaired}
    for number in changed_origins | {page for page, origin in origins.items() if origin in changed_origins}:
        if number not in recovered_pages:
            existing = by_page[origins.get(number, number)][0]
            recovered_pages[number] = chunk_pages([ParsedPage(page_text[number], f"p.{number}", source=existing.source)])

    remaining, warnings = _summarize(page_text, total)
    if not warnings and page_numbers is not None and set(targets[:max_pages]).intersection(remaining):
        warnings = [f"共 {len(remaining)}/{total} 页仍有缺字或异常符号，可核对原 PDF 或补识"]
    pieces = [piece for group in recovered_pages.values() for piece in group]
    vectors = documents.embeddings.embed([piece.text for piece in pieces]) if pieces else None
    vectors = iter(vectors or [None] * len(pieces))
    replacements = {}
    for number, group in recovered_pages.items():
        existing = by_page.get(origins.get(number, number), [])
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
    if replacements and document.status == "ready" and document.ingest_classification_mode:
        try:
            document_ingest.finish_classification(db, document)
        except SQLAlchemyError:
            db.rollback()
            logger.warning("repaired_document_classification_failed document_id=%s", document_id, exc_info=True)
    return {"document_id": document_id, "repaired_pages": sorted(repaired),
            "remaining_weak_pages": remaining, "warnings": warnings, "chunks_updated": len(pieces)}
