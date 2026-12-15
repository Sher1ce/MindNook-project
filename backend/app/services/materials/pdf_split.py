"""Read PDF upload metadata and produce bounded, consecutively numbered volumes."""

from collections.abc import Iterator
from contextlib import contextmanager
from math import ceil
from pathlib import Path
from typing import NamedTuple

import pymupdf

from ..platform import limits
from .pdf_quality import RENDER_LOCK

_LARGE_BYTES = 10 * 1024 * 1024
_LARGE_PAGES = 60
_DEFAULT_PART_PAGES = 50
_MAX_TOTAL_PAGES = 600


class PdfUploadError(ValueError):
    pass


class PdfPart(NamedTuple):
    filename: str
    content: bytes
    page_count: int


@contextmanager
def _open_pdf(content: bytes | Path) -> Iterator[pymupdf.Document]:
    with RENDER_LOCK:
        if isinstance(content, Path):
            with content.open("rb") as source:
                if b"%PDF-" not in source.read(1024):
                    raise PdfUploadError("无法读取 PDF，请检查文件是否损坏")
        try:
            pdf = (pymupdf.open(str(content), filetype="pdf") if isinstance(content, Path)
                   else pymupdf.open(stream=content, filetype="pdf"))
        except (RuntimeError, ValueError) as exc:
            raise PdfUploadError("无法读取 PDF，请检查文件是否损坏") from exc
        with pdf:
            if not pdf.is_pdf or pdf.needs_pass or not pdf.page_count:
                raise PdfUploadError("请上传未加密且至少有一页的有效 PDF")
            yield pdf


def inspect_upload_size(filename: str, size_bytes: int) -> dict:
    large_warning = size_bytes > _LARGE_BYTES
    return {"filename": filename, "size_bytes": size_bytes, "page_count": None,
            "large_warning": large_warning, "needs_split": False, "exceeds_single_limit": False,
            "recommended_parts": 1, "estimated_minutes": 0,
            "warning": "文件超过 10MB，处理可能需要较长时间" if large_warning else None}


def inspect_pdf_upload(content: bytes | Path, filename: str, max_single_bytes: int, max_single_pages: int) -> dict:
    with _open_pdf(content) as pdf:
        page_count = pdf.page_count
    size = content.stat().st_size if isinstance(content, Path) else len(content)
    result = inspect_upload_size(filename, size)
    over_size = size > max_single_bytes
    needs_split = page_count > _LARGE_PAGES or over_size
    recommended_parts = max(ceil(page_count / _DEFAULT_PART_PAGES), ceil(size / max_single_bytes))
    exceeds_limit = over_size or page_count > max_single_pages
    warning = ""
    if page_count > _MAX_TOTAL_PAGES:
        warning = f"PDF 超过 {_MAX_TOTAL_PAGES} 页，请先手动拆分后上传"
    elif exceeds_limit:
        warning = "PDF 超过单文件上传上限，请拆卷上传"
    elif needs_split:
        warning = "PDF 页数较多，建议拆卷上传以缩短单卷处理时间"
    return {**result, "page_count": page_count,
            "large_warning": result["large_warning"] or page_count > _LARGE_PAGES,
            "needs_split": needs_split, "exceeds_single_limit": exceeds_limit,
            "recommended_parts": recommended_parts if needs_split else 1,
            "estimated_minutes": ceil(page_count / 30), "warning": warning or result["warning"]}


def _serialize_part(pdf: pymupdf.Document, filename: str, start: int, stop: int) -> bytes:
    try:
        with pymupdf.open() as part:
            part.insert_pdf(pdf, from_page=start, to_page=stop - 1)
            part.set_metadata({"title": Path(filename).stem})
            # Preserve byte-based upload deduplication when the same split is retried.
            return part.tobytes(garbage=4, deflate=True, no_new_id=True)
    except (RuntimeError, ValueError) as exc:
        raise PdfUploadError("PDF 拆卷失败，请检查原文件是否损坏") from exc


def split_pdf_bytes(content: bytes | Path, filename: str, pages_per_part: int = _DEFAULT_PART_PAGES,
                    max_total_pages: int = _MAX_TOTAL_PAGES) -> Iterator[PdfPart]:
    """Yield each volume's bytes once so callers can stage large split jobs on disk."""
    if pages_per_part < 1 or max_total_pages < 1:
        raise ValueError("页数限制必须为正数")
    stem = Path(filename).stem
    pages_per_part = min(pages_per_part, limits.MAX_PDF_PAGES)
    with _open_pdf(content) as pdf:
        page_count = pdf.page_count
        if page_count > max_total_pages:
            raise limits.ResourceLimitError(f"PDF 超过 {max_total_pages} 页，请先手动拆分后上传")
        start, part_number = 0, 1
        while start < page_count:
            stop = min(start + pages_per_part, page_count)
            while True:
                name = f"{stem}（第{part_number}部分 p.{start + 1}-{stop}）.pdf"
                data = _serialize_part(pdf, name, start, stop)
                if len(data) <= limits.MAX_DOCUMENT_BYTES:
                    break
                del data
                if stop - start == 1:
                    raise limits.ResourceLimitError(f"PDF 第 {start + 1} 页超过单卷大小上限，请压缩该页后重试")
                stop = start + (stop - start) // 2
            yield PdfPart(name, data, stop - start)
            del data
            start, part_number = stop, part_number + 1


def merge_files(paths: list[Path], output: Path):
    with RENDER_LOCK, pymupdf.open() as result:
        for path in paths:
            with _open_pdf(path) as source:
                if result.page_count + source.page_count > limits.MAX_PDF_PAGES:
                    raise PdfUploadError(f"合并后超过 {limits.MAX_PDF_PAGES} 页，请减少所选文件")
                result.insert_pdf(source)
        result.save(str(output), no_new_id=True)
