"""Deterministic workspace exports bound to the user-approved digest."""
from html import escape
from io import BytesIO
from typing import Literal
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo

from fastapi import HTTPException
from pydantic import ConfigDict, Field, ValidationError

from ...schemas.ai_assistant import StrictArgs
from . import action_verify as check, workspace


class ExportArgs(StrictArgs):
    model_config = ConfigDict(str_strip_whitespace=False)
    path: str = Field(min_length=1, max_length=512)
    format: Literal["pdf", "docx", "md"]
    title: str = Field(min_length=1, max_length=200)
    markdown_content: str = Field(min_length=1, max_length=60000)


def prepare(args, user):
    try:
        args = ExportArgs.model_validate(args).model_dump()
    except ValidationError as exc:
        raise HTTPException(422, "Invalid export arguments") from exc
    path, fmt = args["path"], args["format"]
    title, body = args["title"], args["markdown_content"]
    if (not path.lower().endswith("." + fmt) or not title.strip() or len(title.splitlines()) != 1
            or not body.strip() or any(ord(c) < 32 and c not in "\n\r\t" for c in title + body)):
        raise HTTPException(422, "Invalid document or extension")
    before = check.read(path, user, binary=fmt != "md")
    after = render(args)
    if before == after:
        raise HTTPException(409, "No changes")
    return args, before, dict(path=path, format=fmt, title=title, preview_excerpt=body[:500],
                              expected_version=check.version(before), result_hash=check.version(after),
                              reversible=True)


def check_magic(path, data):
    magic = b"%PDF-" if path.lower().endswith(".pdf") else b"PK\x03\x04"
    if not data.startswith(magic):
        raise HTTPException(409, "Invalid exported document")


def render(args):
    title = args["title"].strip()
    body = args["markdown_content"].strip("\r\n")
    if args["format"] == "md":
        return f"# {title}\n\n{body}\n"
    import markdown
    from bs4 import BeautifulSoup

    # Never pass HTML, stylesheet URLs or image sources supplied by the model to MuPDF.
    html = markdown.markdown(escape(body, quote=False).replace("&gt;", ">"),
                             extensions=["tables", "fenced_code"])
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.find_all(True):
        if node.name == "img":
            node.replace_with(node.get("alt", ""))
        else:
            node.attrs.clear()
    data = _pdf(title, soup) if args["format"] == "pdf" else _docx(title, soup)
    if len(data) > workspace.MAX_BINARY_BYTES:
        raise HTTPException(413, "Document too large")
    check_magic(args["path"], data)
    return data


def _pdf(title, soup):
    import pymupdf as fitz

    css = """
    body {font-family:sans-serif; color:#243449; font-size:11pt; line-height:1.55}
    h1,h2,h3 {color:#105766; line-height:1.3}
    blockquote {border-left:3pt solid #48998b; padding-left:12pt}
    table {width:100%; border-collapse:collapse}
    th,td {padding:5pt; border:0.6pt solid #b6c9cf}
    th,code,pre {background-color:#edf5f6}
    pre {white-space:pre-wrap}
    """
    story = fitz.Story(html=f'<body lang="zh-Hans"><h1>{escape(title)}</h1>{soup}</body>', user_css=css)
    out = BytesIO()
    writer = fitz.DocumentWriter(out)
    page = fitz.paper_rect("a4")
    try:
        for _ in range(150):
            device = writer.begin_page(page)
            more, _filled = story.place(page + (48, 50, -48, -50))
            story.draw(device)
            writer.end_page()
            if not more:
                break
        else:
            raise HTTPException(413, "Too many pages or unbreakable block")
    finally:
        writer.close()
    with fitz.open(stream=out.getvalue(), filetype="pdf") as doc:
        doc.subset_fonts()
        return doc.tobytes(deflate=True, garbage=4, no_new_id=True)


def _inline(paragraph, node):
    for item in node.descendants:
        if item.name == "br":
            paragraph.add_run().add_break()
        elif item.name is None:
            tags = {parent.name for parent in item.parents}
            run = paragraph.add_run(str(item))
            if "strong" in tags:
                run.bold = True
            if "em" in tags:
                run.italic = True
            if "code" in tags:
                run.font.name = "Consolas"


def _docx(title, soup):
    from docx import Document

    doc = Document()
    doc.add_heading(title, 0)
    for node in soup.find_all(recursive=False):
        if node.name in ("h1", "h2", "h3"):
            _inline(doc.add_heading(level=int(node.name[1])), node)
        elif node.name in ("ul", "ol"):
            style = "List Bullet" if node.name == "ul" else "List Number"
            for item in node.find_all("li", recursive=False):
                _inline(doc.add_paragraph(style=style), item)
        elif node.name == "table":
            rows = node.find_all("tr")
            width = len(rows[0].find_all(["td", "th"]))
            if width > 63 or width * len(rows) > 3000:
                raise HTTPException(413, "Table too large")
            table = doc.add_table(rows=0, cols=width, style="Table Grid")
            for row in rows:
                for cell, source in zip(table.add_row().cells, row.find_all(["td", "th"])):
                    _inline(cell.paragraphs[0], source)
        else:
            _inline(doc.add_paragraph(style="Quote" if node.name == "blockquote" else None), node)
    raw, stable = BytesIO(), BytesIO()
    doc.save(raw)
    # ZIP timestamps otherwise change between proposal and approval.
    with ZipFile(raw) as source, ZipFile(stable, "w") as target:
        for name in source.namelist():
            target.writestr(ZipInfo(name), source.read(name), compress_type=ZIP_DEFLATED)
    return stable.getvalue()
