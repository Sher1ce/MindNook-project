from io import BytesIO
from uuid import UUID

from docx import Document as WordDocument
import httpx
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
import pytest
from sqlalchemy import select, text

from app.config import ROOT_DIR, Settings
from app.models import Chunk, Document
from app.services.materials.chunking import chunk_pages
from app.services.materials.parsing import ParsedPage, parse_file


def pdf_bytes(blank=False):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    if not blank:
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})
        })
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 72 720 Td (Elasticity and stress concentration. This paragraph contains enough text for parsing.) Tj ET")
        page[NameObject("/Contents")] = writer._add_object(stream)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_text_list_detail_patch_reindex_delete(client, document, db_session):
    UUID(document["id"])
    assert document["chunk_count"] > 0
    assert document["char_count"] > 900
    assert document["created_at"].endswith("+00:00")
    assert client.get("/api/documents", params={"q": "材料", "tag": "力学"}).json() == [document]
    assert client.get("/api/documents", params={"tag": "其他"}).json() == []
    identifier = document["id"]
    detail = client.get(f"/api/documents/{identifier}").json()
    assert len(detail["preview"]) == 500
    assert "file_path" not in detail and "user_id" not in detail
    changed = client.patch(f"/api/documents/{identifier}", json={"title": "新标题", "tags": []}).json()
    assert changed["title"] == "新标题" and changed["tags"] == []
    result = client.post(f"/api/documents/{identifier}/reindex").json()
    assert result["chunk_count"] == document["chunk_count"]
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts")) == result["chunk_count"]
    stored = db_session.get(Document, identifier)
    from app.services.materials.documents import STORAGE_ROOT
    file_path = STORAGE_ROOT / stored.file_path
    assert stored.file_path.startswith("data/uploads/") and file_path.exists()
    assert client.delete(f"/api/documents/{identifier}").json() == {"ok": True}
    assert not file_path.exists()
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts")) == 0
    assert db_session.scalars(select(Chunk)).all() == []
    assert client.get(f"/api/documents/{identifier}").status_code == 404


@pytest.mark.parametrize("filename", ["study.txt", "study.md", "study.html"])
def test_upload(client, filename):
    content = "# 中文资料\n\n应力集中是局部应力增大的现象。" * 20
    response = client.post("/api/documents/upload", files={"file": (filename, content.encode())},
                           data={"tags": "力学, 材料"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ready"
    assert response.json()["tags"] == ["力学", "材料"]


def test_pdf_and_docx(client):
    pdf = client.post("/api/documents/upload", files={"file": ("chapter.pdf", pdf_bytes())}).json()
    assert pdf["status"] == "ready"
    source = WordDocument()
    for index in range(35):
        source.add_paragraph(f"第 {index + 1} 段，学习材料中的重要知识。")
    buffer = BytesIO()
    source.save(buffer)
    result = client.post("/api/documents/upload", files={"file": ("chapter.docx", buffer.getvalue())}).json()
    assert result["status"] == "ready"
    assert result["chunk_count"] > 0


@pytest.mark.parametrize("filename,content", [("blank.pdf", pdf_bytes(True)), ("bad.docx", b"bad"), ("empty.txt", b" ")])
def test_parse_failure_is_persisted(client, filename, content):
    response = client.post("/api/documents/upload", files={"file": (filename, content)})
    assert response.status_code == 200, response.text
    document = response.json()
    assert document["status"] == "failed" and document["error"] and document["chunk_count"] == 0
    if filename.endswith("pdf"):
        assert document["error"] == "可能是扫描版 PDF，未提取到文字"
    assert client.get(f"/api/documents/{document['id']}").json()["status"] == "failed"


def test_url_and_arxiv_ingest_are_mocked(client, monkeypatch):
    def get(url, **kwargs):
        body = pdf_bytes() if "arxiv" in url else ("<html><title>网页标题</title><article>" + "应力集中现象。" * 80 + "</article></html>").encode()
        return httpx.Response(200, content=body, request=httpx.Request("GET", url))

    monkeypatch.setattr("app.routers.materials.documents.download", get)
    result = client.post("/api/documents/ingest-url", json={"url": "https://example.com/page", "tags": ["网页"]}).json()
    assert result["status"] == "ready" and result["title"] == "网页标题"
    result = client.post("/api/documents/ingest-arxiv", json={"pdf_url": "https://arxiv.org/pdf/1234", "title": "论文"}).json()
    assert result["status"] == "ready" and result["source_type"] == "arxiv"
    assert client.post(f"/api/documents/{result['id']}/reindex").json()["status"] == "ready"


def test_download_failure_and_bad_url(client, monkeypatch):
    def fail(*args, **kwargs):
        raise httpx.ConnectError("连接失败")

    with monkeypatch.context() as patch:
        patch.setattr("app.routers.materials.documents.download", fail)
        result = client.post("/api/documents/ingest-url", json={"url": "https://example.com"}).json()
    assert result["status"] == "failed" and result["error"]
    assert client.post("/api/documents/ingest-url", json={"url": "file:///secret"}).status_code == 422
    assert client.post("/api/documents/upload", files={"file": ("bad.exe", b"bad")}).status_code == 422


@pytest.mark.parametrize("length", [1, 119, 120, 600, 899, 900, 901, 1000, 1801, 5000])
def test_chunk_limits_and_overlap(length):
    content = "甲" * length
    chunks = chunk_pages([ParsedPage(content, "第1段")])
    assert all(len(chunk.text) <= 900 for chunk in chunks)
    if length >= 120:
        assert all(len(chunk.text) >= 120 for chunk in chunks)
    assert [chunk.ordinal for chunk in chunks] == list(range(1, len(chunks) + 1))
    restored = chunks[0].text + "".join(chunk.text[80:] for chunk in chunks[1:])
    assert restored == content
    assert all(previous.text[-80:] == following.text[:80] for previous, following in zip(chunks, chunks[1:]))


def test_chunk_heading_and_parsing_cleanup(tmp_path):
    path = tmp_path / "study.md"
    path.write_text("# 第一章\n\u3000应力集中。\n\n\n\n一、弹性\n弹性变形。", encoding="utf-8")
    pages = parse_file(path, "md")
    assert len(pages) == 2 and "\u3000" not in pages[0].text
    pieces = chunk_pages(pages)
    assert pieces[0].heading == "第一章" and pieces[0].locator == "第1段#1"
    assert chunk_pages([]) == []


def test_database_path_and_pragmas(tmp_path, db_session):
    settings = Settings(_env_file=None, database_url="sqlite:///./backend/path-check.db")
    resolved = settings.resolved_database_url()
    assert (ROOT_DIR / "backend" / "path-check.db").as_posix() in resolved
    assert db_session.scalar(text("PRAGMA foreign_keys")) == 1
    assert db_session.scalar(text("PRAGMA journal_mode")) == "wal"
