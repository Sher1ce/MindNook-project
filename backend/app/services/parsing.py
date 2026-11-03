import re
from dataclasses import dataclass
from pathlib import Path

from bs4 import BeautifulSoup
from docx import Document
from pypdf import PdfReader
import trafilatura


class ParseError(Exception):
    pass


@dataclass
class ParsedPage:
    text: str
    locator: str


def clean_text(text: str) -> str:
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


def parse_file(path: Path, source_type: str) -> list[ParsedPage]:
    try:
        if source_type in {"pdf", "arxiv"}:
            pages = [
                ParsedPage(text, f"p.{index}")
                for index, page in enumerate(PdfReader(path).pages, 1)
                if (text := clean_text(page.extract_text() or ""))
            ]
            if sum(len(page.text) for page in pages) < 50:
                raise ParseError("可能是扫描版 PDF，未提取到文字")
            return pages
        if source_type == "docx":
            paragraphs = [clean_text(p.text) for p in Document(path).paragraphs]
            return [
                ParsedPage(text, f"第{index + 1}段起")
                for index in range(0, len(paragraphs), 30)
                if (text := clean_text("\n\n".join(paragraphs[index:index + 30])))
            ]
        text = path.read_text(encoding="utf-8-sig")
        if source_type in {"html", "url"}:
            return parse_html(text)
        if source_type in {"md", "txt", "text"}:
            return parse_text(text)
        raise ParseError("不支持的文件类型")
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError("文件解析失败，请检查文件格式与 UTF-8 编码") from exc
