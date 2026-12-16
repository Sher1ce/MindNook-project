import re
import time
import zlib
from dataclasses import asdict, dataclass, field
from io import BytesIO
from pathlib import Path, PurePosixPath
from posixpath import normpath
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from fastapi import HTTPException
from bs4 import BeautifulSoup
from docx import Document
import pdfplumber
import trafilatura
from pdfminer.pdfpage import PDFPage
from pdfminer.pdfdocument import PDFPasswordIncorrect

from . import ocr, ocr_layout
from ..platform import limits
from ..platform.heavy_work import HeavyWorkBusy, PDF_WORK, guard_heavy_work, heavy_work_slot


class ParseError(Exception):
    pass


def check_parse_memory():
    """Reserve 256 MiB for the next page and native OCR in cgroup v2."""
    try:
        root = Path("/sys/fs/cgroup")
        ceiling = int((root / "memory.max").read_text())
        stats = dict(line.split() for line in (root / "memory.stat").read_text().splitlines())
        if int(stats["anon"]) + 256 * 1024**2 >= ceiling:
            raise MemoryError
    except (OSError, KeyError, ValueError):
        pass


def parse_failure(exc: Exception) -> str:
    if isinstance(exc, MemoryError):
        return "解析触发内存保护，请压缩图片或拆卷后重试"
    if isinstance(exc, TimeoutError):
        return "OCR 识别超时，请拆分扫描页后重试"
    if isinstance(exc, PDFPasswordIncorrect):
        return "PDF 已加密，请解除密码保护后重新上传"
    if isinstance(exc, (ParseError, limits.ResourceLimitError)):
        return str(exc)
    return "文档索引失败，请检查文件后重试"


@dataclass
class ParsedPage:
    text: str
    locator: str
    warnings: list[str] = field(default_factory=list)
    source: str | None = None


# Symbol 字体编码表（Adobe Symbol Encoding）：
# 部分 PDF（尤其 MathType/Word 公式）没有 ToUnicode 映射，字符被写成 Unicode 私有区
# U+F020–U+F0FF，前端没有对应字形就显示成方框 □。这里按低字节还原成真正的数学符号。
_SYMBOL = {
    0x20: " ", 0x21: "!", 0x22: "∀", 0x23: "#", 0x24: "∃", 0x25: "%", 0x26: "&",
    0x27: "∋", 0x28: "(", 0x29: ")", 0x2A: "∗", 0x2B: "+", 0x2C: ",", 0x2D: "−",
    0x2E: ".", 0x2F: "/", 0x3A: ":", 0x3B: ";", 0x3C: "<", 0x3D: "=", 0x3E: ">",
    0x3F: "?", 0x40: "≅",
    0x41: "Α", 0x42: "Β", 0x43: "Χ", 0x44: "Δ", 0x45: "Ε", 0x46: "Φ", 0x47: "Γ",
    0x48: "Η", 0x49: "Ι", 0x4A: "ϑ", 0x4B: "Κ", 0x4C: "Λ", 0x4D: "Μ", 0x4E: "Ν",
    0x4F: "Ο", 0x50: "Π", 0x51: "Θ", 0x52: "Ρ", 0x53: "Σ", 0x54: "Τ", 0x55: "Υ",
    0x56: "ς", 0x57: "Ω", 0x58: "Ξ", 0x59: "Ψ", 0x5A: "Ζ", 0x5B: "[", 0x5C: "∴",
    0x5D: "]", 0x5E: "⊥", 0x5F: "_", 0x60: "‾",
    0x61: "α", 0x62: "β", 0x63: "χ", 0x64: "δ", 0x65: "ε", 0x66: "φ", 0x67: "γ",
    0x68: "η", 0x69: "ι", 0x6A: "ϕ", 0x6B: "κ", 0x6C: "λ", 0x6D: "μ", 0x6E: "ν",
    0x6F: "ο", 0x70: "π", 0x71: "θ", 0x72: "ρ", 0x73: "σ", 0x74: "τ", 0x75: "υ",
    0x76: "ϖ", 0x77: "ω", 0x78: "ξ", 0x79: "ψ", 0x7A: "ζ", 0x7B: "{", 0x7C: "|",
    0x7D: "}", 0x7E: "∼",
    0xA0: "€", 0xA1: "ϒ", 0xA2: "′", 0xA3: "≤", 0xA4: "⁄", 0xA5: "∞", 0xA6: "ƒ",
    0xA7: "♣", 0xA8: "♦", 0xA9: "♥", 0xAA: "♠", 0xAB: "↔", 0xAC: "←", 0xAD: "↑",
    0xAE: "→", 0xAF: "↓", 0xB0: "°", 0xB1: "±", 0xB2: "″", 0xB3: "≥", 0xB4: "×",
    0xB5: "∝", 0xB6: "∂", 0xB7: "•", 0xB8: "÷", 0xB9: "≠", 0xBA: "≡", 0xBB: "≈",
    0xBC: "…", 0xBD: "|", 0xBE: "—", 0xBF: "↵",
    0xC0: "ℵ", 0xC1: "ℑ", 0xC2: "ℜ", 0xC3: "℘", 0xC4: "⊗", 0xC5: "⊕", 0xC6: "∅",
    0xC7: "∩", 0xC8: "∪", 0xC9: "⊃", 0xCA: "⊇", 0xCB: "⊄", 0xCC: "⊂", 0xCD: "⊆",
    0xCE: "∈", 0xCF: "∉",
    0xD0: "∠", 0xD1: "∇", 0xD2: "®", 0xD3: "©", 0xD4: "™", 0xD5: "∏", 0xD6: "√",
    0xD7: "⋅", 0xD8: "¬", 0xD9: "∧", 0xDA: "∨", 0xDB: "⇔", 0xDC: "⇐", 0xDD: "⇑",
    0xDE: "⇒", 0xDF: "⇓",
    0xE0: "◊", 0xE5: "∑", 0xE6: "⎛", 0xE7: "⎜", 0xE8: "⎝", 0xE9: "⎞", 0xEA: "⎟",
    0xEB: "⎠", 0xEC: "⎧", 0xED: "⎨", 0xEE: "⎩", 0xEF: "⎪",
}
_PUA_RE = re.compile(r"[\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd]")


def decode_symbol_pua(text: str) -> str:
    """Decode known Symbol glyphs and visibly preserve every unknown private glyph."""
    if not text:
        return text
    return _PUA_RE.sub(lambda m: _SYMBOL.get(ord(m.group()) - 0xF000, f"⟦PUA:{ord(m.group()):04X}⟧"), text)


def clean_text(text: str) -> str:
    text = decode_symbol_pua(text)
    text = text.replace("\u3000", " ").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[\t ]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def parse_text(text: str) -> list[ParsedPage]:
    text = clean_text(text)
    return [
        ParsedPage(paragraph.strip(), f"第{index}段")
        for index, paragraph in enumerate(text.split("\n\n"), 1)
        if paragraph.strip()
    ]


def parse_html(html: str) -> list[ParsedPage]:
    extracted = trafilatura.extract(html)
    if not extracted:
        soup = BeautifulSoup(html, "html.parser")
        for element in soup(["script", "style", "noscript"]):
            element.decompose()
        extracted = soup.get_text(separator="\n")
    text = clean_text(extracted)
    return [ParsedPage(text, "正文")] if text else []


MAX_PDF_OCR_PAGES = 60
MAX_PDF_OCR_SECONDS = 120.0
MAX_AI_ENHANCE_PAGES = 20


def _native_markdown(path: Path, indices: list[int]) -> dict[int, str]:
    if not indices:
        return {}
    from .pdf_quality import RENDER_LOCK

    try:
        # PyMuPDF also backs the PDF renderer and cannot run across threads.
        with RENDER_LOCK:
            import pymupdf4llm

            chunks = pymupdf4llm.to_markdown(
                str(path), pages=indices, page_chunks=True, use_ocr=False,
            )
        if len(chunks) != len(indices):
            return {}
        result = {}
        for index, chunk in zip(indices, chunks):
            markdown = decode_symbol_pua(chunk["text"]).strip()
            if markdown and not re.fullmatch(r"[-\s]+", markdown):
                result[index] = markdown
        return result
    except Exception:
        # Keep pdfplumber text when the optional converter cannot handle the PDF.
        return {}


@guard_heavy_work(PDF_WORK)
def parse_pdf(path: Path, ai_enhance: bool = False, *, selected: set[int] | None = None) -> list[ParsedPage]:
    from ...config import get_settings
    from .pdf_layout import rebuild_lines
    from .pdf_quality import OCR_BUDGET_WARNING, inspect_page, recover_page
    pages: list[ParsedPage] = []
    native_indices = []
    try:
        limits.check_bytes(path.stat().st_size)
        with path.open("rb") as stream:
            for index, _ in enumerate(PDFPage.get_pages(stream), 1):
                if index > limits.MAX_PDF_PAGES:
                    raise ParseError(f"PDF 页数超过处理上限（{limits.MAX_PDF_PAGES} 页），请拆卷上传")
        with pdfplumber.open(str(path)) as pdf:
            if hasattr(pdf, 'doc'):
                pdf.doc.caching = False
            ocr_pages_used = 0
            ai_pages_used = 0
            ocr_deadline = time.monotonic() + MAX_PDF_OCR_SECONDS
            ocr_enabled = bool(get_settings().pdf_ocr_fallback)
            for index, page in enumerate(pdf.pages, 1):
                if selected is not None and index not in selected:
                    continue
                check_parse_memory()
                lines = rebuild_lines(page.chars, page.edges)
                image_count = len(getattr(page, "images", []) or [])
                quality = inspect_page(page.chars, lines, image_count)
                use_vision = ai_enhance and ai_pages_used < MAX_AI_ENHANCE_PAGES
                warnings = list(quality["warnings"])
                source = "pdf_layout"
                if selected is None and not quality["needs_ocr"]:
                    native_indices.append(index - 1)
                elif (ocr_enabled or ai_enhance) and (
                    ocr_pages_used >= MAX_PDF_OCR_PAGES or time.monotonic() >= ocr_deadline
                    or (ai_enhance and not use_vision and not ocr_enabled)
                ):
                    warnings.append(OCR_BUDGET_WARNING)
                    source = "ocr_pending"
                else:
                    if use_vision:
                        ai_pages_used += 1
                        lines, warnings, source = recover_page(page, lines, quality, ai_enhance=True)
                    else:
                        lines, warnings, source = recover_page(page, lines, quality)
                    ocr_pages_used += bool(ocr_enabled or use_vision)
                text = lines[0]["text"] if source == "vision_ocr" else clean_text('\n'.join(line['text'] for line in lines))
                if not text:
                    warnings.append("解析质量警告：该页未提取到文字")
                pages.append(ParsedPage(text, f"p.{index}",
                                        [f"p.{index}：{warning}" for warning in warnings], source))
                if hasattr(page, "close"):
                    page.close()
                del lines, quality
        # Avoid a second full layout pass on large scans.
        if path.stat().st_size > 10 * 1024 * 1024 or len(pages) > 60:
            native_indices.clear()
        for index, markdown in _native_markdown(path, native_indices).items():
            pages[index].text = markdown
            pages[index].source = "pdf_markdown"
    except (PDFPasswordIncorrect, MemoryError, TimeoutError, ParseError, limits.ResourceLimitError) as exc:
        raise ParseError(parse_failure(exc)) from exc
    except Exception as exc:
        raise ParseError(f"PDF 解析失败：{exc}") from exc
    return pages if any(page.text or page.source == "ocr_pending" for page in pages) else []


_PPTX_SLIDE = re.compile(r"ppt/slides/slide([1-9][0-9]{0,8})\.xml")
_PPTX_NOTES = re.compile(r"ppt/notesSlides/notesSlide[1-9][0-9]{0,8}\.xml")
_PPTX_MAX_ENTRIES = 2048
_PPTX_MAX_EXPANDED = 64 * 1024 * 1024
_PPTX_MAX_MEMBER = 16 * 1024 * 1024
_PPTX_MAX_XML = 2 * 1024 * 1024
_PPTX_MAX_OCR_IMAGES = 20
_PPTX_MAX_OCR_SECONDS = 30.0
_PPTX_MEDIA = re.compile(r"ppt/media/(?:[^/\\:%?#\x00-\x1f]+/)*[^/\\:%?#\x00-\x1f]+")


class _PptxXmlBuilder(ET.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise ParseError("PPTX 含有不支持的 XML 文档类型声明")


def _pptx_xml(archive: ZipFile, name: str) -> ET.Element:
    entry = archive.getinfo(name)
    if entry.file_size > _PPTX_MAX_XML:
        raise ParseError("PPTX 单页 XML 超过处理上限，请拆分后重试")
    if entry.compress_type not in {ZIP_STORED, ZIP_DEFLATED}:
        raise ParseError("PPTX 使用了不支持的压缩格式，请另存为 .pptx 后重试")
    with archive.open(entry) as stream:
        return ET.fromstring(stream.read(_PPTX_MAX_XML + 1), parser=ET.XMLParser(target=_PptxXmlBuilder()))


def _pptx_paragraphs(body: ET.Element) -> list[str]:
    lines = []
    for paragraph in body.findall("{*}p"):
        text = "".join("\n" if node.tag.endswith("}br") else node.text or ""
                       for node in paragraph.iter() if node.tag.endswith(("}t", "}br")))
        if text.strip():
            lines.append(text.strip())
    return lines


def _pptx_lines(root: ET.Element, *, notes: bool = False) -> list[str]:
    tree = root.find("./{*}cSld/{*}spTree")
    if tree is None:
        raise ParseError("PPTX 幻灯片或备注结构损坏")
    lines = []
    for node in tree.iter():
        if node.tag.endswith("}sp"):
            placeholder = node.find("./{*}nvSpPr/{*}nvPr/{*}ph")
            if notes and placeholder is not None and placeholder.get("type") != "body":
                continue
            body = node.find("{*}txBody")
            if body is not None:
                lines.extend(_pptx_paragraphs(body))
        elif node.tag.endswith("}tbl"):
            for row in node.findall("{*}tr"):
                cells = [" / ".join(_pptx_paragraphs(body)) for body in row.findall("./{*}tc/{*}txBody")]
                if any(cells):
                    lines.append(" | ".join(cells))
    return lines


def _pptx_notes_path(rels: list[ET.Element] | None, number: int, names: set[str]) -> str | None:
    if rels is None:
        if "ppt/presentation.xml" not in names:
            return f"ppt/notesSlides/notesSlide{number}.xml"
        return None
    for rel in rels:
        if not rel.get("Type", "").endswith("/notesSlide") or rel.get("TargetMode") == "External":
            continue
        target = rel.get("Target", "")
        name = target.lstrip("/") if target.startswith("/") else normpath(f"ppt/slides/{target}")
        if _PPTX_NOTES.fullmatch(name):
            return name
    return None


def _pptx_is_image(name: str) -> bool:
    return (bool(_PPTX_MEDIA.fullmatch(name))
            and not {".", ".."}.intersection(name.split("/"))
            and ocr.is_image(name))


def _pptx_images(archive: ZipFile, rels: list[ET.Element], names: set[str]):
    seen = set()
    max_bytes = min(_PPTX_MAX_MEMBER, ocr.MAX_IMAGE_BYTES)
    for rel in rels:
        if (rel.get("Type") not in {
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image",
            "http://purl.oclc.org/ooxml/officeDocument/relationships/image",
        } or rel.get("TargetMode", "Internal") != "Internal"):
            continue
        target = rel.get("Target", "")
        # The standard relative target climbs once from ppt/slides to ppt/media.
        if target.startswith("../media/"):
            name = "ppt/" + target[3:]
        elif target.startswith("/ppt/media/"):
            name = target[1:]
        else:
            continue
        if name in names and name not in seen and _pptx_is_image(name):
            seen.add(name)
            entry = archive.getinfo(name)
            if (0 < entry.file_size <= max_bytes and not entry.flag_bits & 1
                    and entry.compress_type in {ZIP_STORED, ZIP_DEFLATED}):
                yield entry


def _pptx_image_text(archive: ZipFile, entry: ZipInfo, deadline: float) -> str:
    try:
        with archive.open(entry) as stream:
            data = stream.read(entry.file_size + 1)
        if len(data) != entry.file_size:
            return ""
        limits.check_image(data)
        with TemporaryDirectory(prefix="pptx-ocr-") as directory:
            path = Path(directory) / ("image" + PurePosixPath(entry.filename).suffix.lower())
            path.write_bytes(data)
            if time.monotonic() >= deadline:
                return ""
            return clean_text("\n".join(item["text"] for item in ocr.extract_items(path)))
    except Exception:
        # A damaged or unreadable image must not discard the other slide content.
        return ""


def parse_pptx(source: Path | BytesIO, *, validate_only: bool = False) -> list[ParsedPage]:
    try:
        with ZipFile(source) as archive:
            entries = archive.infolist()
            if (len(entries) > _PPTX_MAX_ENTRIES
                    or sum(entry.file_size for entry in entries) > _PPTX_MAX_EXPANDED
                    or any(entry.file_size > _PPTX_MAX_MEMBER and not _pptx_is_image(entry.filename)
                           for entry in entries)):
                raise ParseError("PPTX 解压大小或条目数超过处理上限，请拆分后重试")
            names = set(archive.namelist())
            if len(names) != len(entries):
                raise ParseError("PPTX 含有重复的 ZIP 条目，请重新另存后上传")
            slides = sorted((int(match[1]), name) for name in names if (match := _PPTX_SLIDE.fullmatch(name)))
            pages = []
            ocr_images_used = 0
            ocr_image_limit = min(_PPTX_MAX_OCR_IMAGES, MAX_PDF_OCR_PAGES)
            ocr_deadline = time.monotonic() + min(_PPTX_MAX_OCR_SECONDS, MAX_PDF_OCR_SECONDS)
            for number, name in slides:
                lines = _pptx_lines(_pptx_xml(archive, name))
                rels_path = f"ppt/slides/_rels/{PurePosixPath(name).name}.rels"
                rels = _pptx_xml(archive, rels_path).findall("{*}Relationship") if rels_path in names else None
                notes_path = _pptx_notes_path(rels, number, names)
                notes = _pptx_lines(_pptx_xml(archive, notes_path), notes=True) if notes_path in names else []
                if not validate_only and rels and sum(len("".join(line.split())) for line in lines) < 12:
                    for image in _pptx_images(archive, rels, names):
                        if ocr_images_used >= ocr_image_limit or time.monotonic() >= ocr_deadline:
                            break
                        ocr_images_used += 1
                        if text := _pptx_image_text(archive, image, ocr_deadline):
                            lines.append(text)
                if notes:
                    lines.extend(["", "备注", *notes])
                if lines:
                    pages.append(ParsedPage("\n".join(lines).strip(), f"第{number}页", source="pptx"))
            if not pages and not (validate_only and slides):
                raise ParseError("PPTX 未提取到可用的幻灯片文字，请检查文件")
            return pages
    except (BadZipFile, ET.ParseError, OSError, RuntimeError, ValueError, zlib.error) as exc:
        raise ParseError("PPTX 文件损坏或无法读取，请重新另存为 .pptx 后上传") from exc


def parse_file(path: Path, source_type: str, ai_enhance: bool = False) -> list[ParsedPage]:
    try:
        limits.check_bytes(path.stat().st_size)
        if source_type == "image":
            limits.check_image(path)
            warnings = []
            if ai_enhance:
                from .ocr_transcription import transcribe_page
                markdown, warning = transcribe_page(path, local_fallback=False)
                if markdown:
                    return [ParsedPage(markdown, "截图正文", source="vision_ocr")]
                warnings.append(warning)
            blocks = ocr_layout.build_layout(ocr.extract_items(path), *ocr.image_size(path))["blocks"]
            pages = []
            body = "\n".join(block["text"] for block in blocks
                             if block["type"] == "text" and block["text"].strip())
            body_added = False
            code_index = 0
            for block in blocks:
                if not block["text"].strip():
                    continue
                if block["type"] == "code":
                    code_index += 1
                    pages.append(ParsedPage(block["text"], f"截图代码{code_index}"))
                elif not body_added:
                    pages.append(ParsedPage(body, "截图正文"))
                    body_added = True
            if not pages:
                raise ParseError("图片中未识别到文字")
            pages[0].warnings.extend(warnings)
            return pages
        if source_type == "pptx":
            return parse_pptx(path)
        if source_type in {"pdf", "arxiv"}:
            pages = parse_pdf(path, ai_enhance=True) if ai_enhance else parse_pdf(path)
            if sum(len(page.text) for page in pages) < 50 and not any(
                page.source in {"ocr_pending", "ocr_fallback", "vision_ocr"} for page in pages
            ):
                raise ParseError("可能是扫描版 PDF，未提取到文字")
            return pages
        if source_type == "docx":
            limits.check_docx(path)
            paragraphs = [clean_text(p.text) for p in Document(path).paragraphs]
            return [
                ParsedPage(text, f"第{index + 1}段起")
                for index in range(0, len(paragraphs), 30)
                if (text := clean_text("\n\n".join(paragraphs[index:index + 30])))
            ]
        text = path.read_text(encoding="utf-8-sig")
        if source_type in {"html", "url"}:
            return parse_html(text)
        if source_type in {"md", "txt", "text", "pack"}:
            return parse_text(text)
        raise ParseError(f"暂不支持的文件类型：{source_type}")
    except (MemoryError, TimeoutError) as exc:
        raise ParseError(parse_failure(exc)) from exc
    except (HeavyWorkBusy, ParseError):
        raise
    except Exception as exc:
        raise ParseError(f"解析失败：{exc}") from exc


OCR_STATE_FIELDS = {"ocr_status", "total_pages", "indexed_pages", "pending_pages"}


def record_ocr(document, pages, indexed_pages):
    if document.source_type not in {"pdf", "arxiv"}:
        return
    pending = [i for i, page in enumerate(pages, 1) if page.source == "ocr_pending"]
    document.ocr_state = {
        "ocr_status": "pending" if pending else "complete",
        "total_pages": len(pages),
        "indexed_pages": indexed_pages,
        "pending_pages": pending,
    }
    document.ocr_snapshot = [asdict(page) for page in pages] if pending else None


def retry_pending(db, document, requested):
    from . import documents

    if document.source_type not in {"pdf", "arxiv"}:
        raise HTTPException(422, "仅支持 PDF 补识别")
    if document.status == "processing" or document.superseded_by:
        raise HTTPException(409, "文档正在处理或已被合并")
    pending = set((document.ocr_state or {}).get("pending_pages", []))
    selected = pending.intersection(requested) if requested is not None else pending
    if not selected:
        return document
    path = documents._stored_upload_path(document)
    if path is None or not document.ocr_snapshot:
        raise HTTPException(409, "原文件或分页记录缺失，请重新解析")
    version = document.updated_at
    with heavy_work_slot(PDF_WORK):
        if document.upload_hash and documents._hash_file(path) != document.upload_hash:
            raise HTTPException(409, "原文件已变化，请重新解析")
        pages = [ParsedPage(**row) for row in document.ocr_snapshot]
        try:
            recovered = parse_pdf(path, ai_enhance=bool(document.ingest_ai_enhance), selected=selected)
            replacements = {p.locator: p for p in recovered
                            if p.source in {"ocr_fallback", "vision_ocr"} and p.text.strip()}
            if not replacements:
                return document
            prepared = documents.prepare_index([replacements.get(p.locator, p) for p in pages])
        except ParseError as exc:
            raise HTTPException(422, str(exc)) from exc
        with documents.document_write(db):
            current = documents.owned_document(db, document.user_id, document.id, lock=True)
            if current.updated_at != version:
                raise HTTPException(409, "文档已变化，请刷新后重试")
            return documents.index_document(db, current, prepared=prepared, commit=False)
