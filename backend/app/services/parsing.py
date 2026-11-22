import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from bs4 import BeautifulSoup
from docx import Document
import pdfplumber
import trafilatura
from pdfminer.pdfpage import PDFPage

from . import ocr, ocr_layout
from . import limits


class ParseError(Exception):
    pass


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


TEXTBOOK_SPECULATIVE_SKIP_PAGES = 15
MAX_PDF_OCR_PAGES = 20
MAX_PDF_OCR_SECONDS = 30.0


def parse_pdf(path: Path) -> list[ParsedPage]:
    from ..config import get_settings
    from .pdf_layout import rebuild_lines
    from .pdf_quality import inspect_page, recover_page
    pages: list[ParsedPage] = []
    try:
        limits.check_bytes(path.stat().st_size)
        with path.open("rb") as stream:
            for index, _ in enumerate(PDFPage.get_pages(stream), 1):
                if index > limits.MAX_PDF_PAGES:
                    raise ParseError("PDF 页数超过处理上限，请拆分后重试")
        with pdfplumber.open(str(path)) as pdf:
            total_pages = len(pdf.pages)
            ocr_pages_used = 0
            ocr_deadline = time.monotonic() + MAX_PDF_OCR_SECONDS
            budget_warned = False
            ocr_enabled = bool(get_settings().pdf_ocr_fallback)
            for index, page in enumerate(pdf.pages, 1):
                lines = rebuild_lines(page.chars, page.edges)
                quality = inspect_page(page.chars, lines)
                speculative_skip = (
                    total_pages > TEXTBOOK_SPECULATIVE_SKIP_PAGES
                    and bool(quality.get("speculative_radical_only"))
                    and bool(lines)
                )
                needs_ocr = bool(quality["missing_symbols"] or quality["pua_count"] or not lines)
                if speculative_skip or not needs_ocr:
                    warnings = list(quality["warnings"])
                    source = "pdf_layout"
                elif ocr_enabled and (ocr_pages_used >= MAX_PDF_OCR_PAGES or time.monotonic() > ocr_deadline):
                    warnings = list(quality["warnings"])
                    if not budget_warned:
                        warnings.append(
                            "PDF 页数较多，本地 OCR 兜底已达单次预算上限，其余页面已采用快速文字提取；如为纯扫描教材建议按章节拆分上传"
                        )
                        budget_warned = True
                    source = "pdf_layout"
                else:
                    lines, warnings, source = recover_page(page, lines, quality)
                    if ocr_enabled:
                        ocr_pages_used += 1
                text = clean_text('\n'.join(line['text'] for line in lines))
                if text:
                    pages.append(ParsedPage(text, f"p.{index}",
                                            [f"p.{index}：{warning}" for warning in warnings], source))
    except Exception as exc:  # 加密 / 损坏 / 不支持的 PDF
        raise ParseError(f"PDF 解析失败：{exc}") from exc
    return pages


def parse_file(path: Path, source_type: str) -> list[ParsedPage]:
    try:
        limits.check_bytes(path.stat().st_size)
        if source_type == "image":
            limits.check_image(path)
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
            return pages
        if source_type in {"pdf", "arxiv"}:
            pages = parse_pdf(path)
            if sum(len(page.text) for page in pages) < 50:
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
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError(f"解析失败：{exc}") from exc
