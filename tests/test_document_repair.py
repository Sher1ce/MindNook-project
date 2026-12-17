from io import BytesIO

from PIL import Image
from pypdf import PdfReader, PdfWriter
import pytest
from sqlalchemy import select, text

from app.config import get_settings
from app.models.curation_models import active_chunk
from app.models import Chunk, Document, new_id
from app.services.materials import curation_changes, document_repair, documents, ocr, ocr_vision, pdf_quality
from test_documents import pdf_bytes

RECOVERED = "Quadratic polynomial recovery with sufficient text for indexing."


def _upload_pdf(client, *page_specs):
    writer = PdfWriter()
    for spec in page_specs:
        reader = PdfReader(BytesIO(pdf_bytes(spec is True)))
        if isinstance(spec, str):
            reader.pages[0]["/Contents"].set_data(f"BT /F1 12 Tf 72 720 Td ({spec}) Tj ET".encode("ascii"))
        writer.append(reader)
    output = BytesIO()
    writer.write(output)
    response = client.post("/api/documents/upload", files={
        "file": ("repair.pdf", output.getvalue(), "application/pdf"),
    })
    assert response.status_code == 200, response.text
    return "/api/documents/" + response.json()["id"], response.json()


def _put_chunk(db, document, locator, body):
    chunk = Chunk(id=new_id(), user_id=document["user_id"], document_id=document["id"],
                  ordinal=2, locator=locator, source="pdf_layout", text=body)
    db.add(chunk)
    curation_changes._fts(db, chunk)
    db.commit()
    return chunk


@pytest.fixture
def weak_document(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "pdf_ocr_fallback", False)
    return _upload_pdf(client, False, True, True)


def test_identifies_missing_short_and_pua_pages(client, db_session, weak_document):
    url, original = weak_document
    document = db_session.get(Document, original["id"])
    owner = {"id": document.id, "user_id": document.user_id}
    _put_chunk(db_session, owner, "p.2#2", "a \n " * 9)
    assert client.get(url + "/weak-pages").json() == {
        "document_id": document.id, "weak_pages": [2, 3], "warnings": original["warnings"],
    }
    _put_chunk(db_session, owner, "p.3", RECOVERED + "⟦PUA:E000⟧")
    assert document_repair.identify_weak_pdf_pages(db_session, document) == [2, 3]


def test_page_image_uses_pdfium_with_plumber_fallback(client, weak_document, monkeypatch):
    import pypdfium2
    from pdfplumber.page import Page

    url, _ = weak_document
    original = Page.to_image
    fallback_calls = []

    def plumber(page, **kwargs):
        fallback_calls.append(page.page_number)
        return original(page, **kwargs)

    monkeypatch.setattr(Page, "to_image", plumber)
    response = client.get(url + "/pages/1/image")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "private, max-age=300"
    assert response.headers["x-content-type-options"] == "nosniff"
    with Image.open(BytesIO(response.content)) as image:
        assert image.format == "PNG"
        assert image.size == (1275, 1651)
        assert image.convert("L").getextrema()[0] < 255
    assert fallback_calls == []
    assert client.get(url + "/pages/0/image").status_code == 422
    assert client.get(url + "/pages/4/image").status_code == 422

    # The pdfplumber fallback passes an open stream to PDFium.
    pdf_document = pypdfium2.PdfDocument

    def open_pdf(source, *args, **kwargs):
        if hasattr(source, "is_file"):
            raise RuntimeError("PDFium path rendering unavailable")
        return pdf_document(source, *args, **kwargs)

    monkeypatch.setattr(pypdfium2, "PdfDocument", open_pdf)
    response = client.get(url + "/pages/2/image")
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert fallback_calls == [2]


def test_targeted_repair_updates_fts_vectors_and_warnings(client, db_session, weak_document, monkeypatch):
    url, original = weak_document
    identifier = original["id"]
    document = db_session.get(Document, identifier)
    healthy = db_session.scalar(select(Chunk).where(Chunk.document_id == identifier))
    healthy_state = (healthy.id, healthy.text, healthy.locator, healthy.ordinal, healthy.embedding)
    obsolete = _put_chunk(db_session, {"id": identifier, "user_id": document.user_id},
                          "p.3#2", "⟦PUA:E000⟧")
    assert original["warnings"]

    calls = []
    recover = pdf_quality.recover_page

    def track(page, lines, quality):
        calls.append(page.page_number)
        return recover(page, lines, quality)

    def ocr_items(path):
        with Image.open(path) as image:
            assert image.format == "PNG"
        return [{"box": [[36, 50], [500, 50], [500, 75], [36, 75]], "text": RECOVERED, "score": 0.99}]

    monkeypatch.setattr(pdf_quality, "recover_page", track)
    monkeypatch.setattr(ocr, "extract_items", ocr_items)
    monkeypatch.setattr(get_settings(), "pdf_ocr_fallback", True)
    monkeypatch.setattr(documents.embeddings, "embed", lambda texts: [b"vector"] * len(texts))

    invalid = client.post(url + "/repair-weak-pages", json={"page_numbers": [3, 4], "max_pages": 1})
    assert invalid.status_code == 422
    assert calls == []
    first = client.post(url + "/repair-weak-pages", json={"page_numbers": [3, 3, 2], "max_pages": 1})
    assert first.status_code == 200, first.text
    assert first.json()["repaired_pages"] == [3]
    assert first.json()["remaining_weak_pages"] == [2]
    assert first.json()["warnings"]
    assert calls == [3]

    second = client.post(url + "/repair-weak-pages", json={})
    assert second.status_code == 200, second.text
    assert second.json() == {
        "document_id": identifier, "repaired_pages": [2], "remaining_weak_pages": [],
        "warnings": [], "chunks_updated": 1,
    }
    assert calls == [3, 2]
    assert client.get(url + "/weak-pages").json()["weak_pages"] == []
    assert client.get(url).json()["warnings"] == []
    assert client.post(url + "/repair-weak-pages", json={}).json()["chunks_updated"] == 0
    assert calls == [3, 2]
    db_session.expire_all()
    chunks = db_session.scalars(select(Chunk).where(
        Chunk.document_id == identifier, active_chunk()).order_by(Chunk.ordinal)).all()
    assert [(c.locator, c.source, c.embedding, c.ordinal) for c in chunks[1:]] == [
        ("p.2#1", "ocr_fallback", b"vector", 2), ("p.3#1", "ocr_fallback", b"vector", 3),
    ]
    assert (chunks[0].id, chunks[0].text, chunks[0].locator, chunks[0].ordinal,
            chunks[0].embedding) == healthy_state
    assert db_session.get(Chunk, obsolete.id).text == "⟦PUA:E000⟧"
    hits = db_session.scalars(text(
        "SELECT chunk_id FROM chunk_fts WHERE chunk_fts MATCH 'polynomial'"
    )).all()
    assert set(hits) == {c.id for c in chunks[1:]}
    assert db_session.scalar(text(
        "SELECT count(*) FROM chunk_fts WHERE chunk_id=:id"), {"id": obsolete.id}) == 0


def test_failed_vision_degrades_and_single_page_can_recover(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "pdf_ocr_fallback", False)
    monkeypatch.setattr(get_settings(), "ocr_transcribe_url", "")
    monkeypatch.setattr(get_settings(), "vision_model", "configured")
    monkeypatch.setattr(get_settings(), "vision_api_key", "offline-test-key")
    url, original = _upload_pdf(client, True)
    assert original["status"] == "failed"
    calls = []

    def transcribe(path):
        calls.append(path.read_bytes()[:8])
        if len(calls) == 1:
            raise ocr.OcrError("vision unavailable")
        return RECOVERED

    monkeypatch.setattr(ocr_vision, "extract_vision_markdown", transcribe)
    first = client.post(url + "/repair-weak-pages", json={"use_vision": True})
    assert first.status_code == 200, first.text
    assert first.json()["remaining_weak_pages"] == [1]
    assert first.json()["chunks_updated"] == 0
    assert first.json()["warnings"] == client.get(url).json()["warnings"]
    assert "1/1" in first.json()["warnings"][0]
    second = client.post(url + "/repair-weak-pages", json={"use_vision": True})
    assert second.status_code == 200, second.text
    assert second.json()["repaired_pages"] == [1]
    assert second.json()["warnings"] == []
    assert calls == [b"\x89PNG\r\n\x1a\n"] * 2
    assert client.get(url).json()["status"] == "ready"


def test_endpoints_enforce_ownership(client, weak_document, monkeypatch):
    url, _ = weak_document
    monkeypatch.setattr(get_settings(), "default_user_id", "another-user")
    assert client.get(url + "/weak-pages").status_code == 404
    assert client.get(url + "/pages/1/image").status_code == 404
    assert client.post(url + "/repair-weak-pages", json={}).status_code == 404


def test_targeted_unresolved_page_warns_below_document_threshold(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "pdf_ocr_fallback", False)
    url, _ = _upload_pdf(client, True, *([False] * 6))
    response = client.post(url + "/repair-weak-pages", json={"page_numbers": [1]})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["remaining_weak_pages"] == [1]
    assert result["repaired_pages"] == []
    assert "1/7" in result["warnings"][0]
    assert client.get(url).json()["warnings"] == result["warnings"]


def _legacy_crosspage(db, document_id):
    first, second = db.scalars(select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.ordinal))
    first.text += "\n\n" + second.text
    db.execute(text("DELETE FROM chunk_fts WHERE document_id=:id"), {"id": document_id})
    db.delete(second)
    curation_changes._fts(db, first)
    db.commit()
    return first


def test_repair_keeps_the_tail_of_a_legacy_chunk_that_spans_pages(client, db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "pdf_ocr_fallback", False)
    url, original = _upload_pdf(client, False, False)
    chunk = _legacy_crosspage(db_session, original["id"])
    assert chunk.locator == "p.1#1"
    first, second = chunk.text.split("\n\n")
    repaired_text = first + "\nAdditional readable text in the first page."
    monkeypatch.setattr(document_repair, "_recover_page", lambda *args: (first, repaired_text, "ocr_fallback"))
    result = client.post(url + "/repair-weak-pages", json={"page_numbers": [1]})
    assert result.status_code == 200, result.text
    assert result.json()["repaired_pages"] == [1]
    assert client.get(url + "/content").json()["text"] == repaired_text + "\n\n" + second


@pytest.mark.parametrize("damaged", [False, True])
def test_crosspage_repair_indexes_second_page_once(client, db_session, monkeypatch, damaged):
    monkeypatch.setattr(get_settings(), "pdf_ocr_fallback", False)
    url, original = _upload_pdf(client, False, RECOVERED)
    document = db_session.get(Document, original["id"])
    chunk = _legacy_crosspage(db_session, document.id)
    first, second = chunk.text.split("\n\n")
    assert "".join(second.split()) == "".join(RECOVERED.split())
    original_id = chunk.id
    chunk.locator = "p.1"
    if damaged:
        chunk.text = first + "\n\nQuadratic ⟦PUA:E000⟧"
    indexed_text = chunk.text
    db_session.execute(text("DELETE FROM chunk_fts WHERE chunk_id=:id"), {"id": original_id})
    curation_changes._fts(db_session, chunk)
    db_session.commit()

    assert document_repair.identify_weak_pdf_pages(db_session, document) == ([2] if damaged else [])
    if damaged:
        with monkeypatch.context() as patch:
            patch.setattr(document_repair, "_recover_page", lambda *args: (second, "⟦PUA:E000⟧", "pdf_layout"))
            failed = client.post(url + "/repair-weak-pages", json={"page_numbers": [2]}).json()
            assert failed["repaired_pages"] == []
            assert failed["remaining_weak_pages"] == [2]
            assert "1/2" in failed["warnings"][0]
            assert client.get(url).json()["warnings"] == failed["warnings"]
        # The real PDF has the complete native text, so the damaged imported tail is replaced.
        response = client.post(url + "/repair-weak-pages", json={"page_numbers": [2]})
        assert response.status_code == 200, response.text
        repaired = response.json()
        assert repaired["repaired_pages"] == [2]
        assert repaired["remaining_weak_pages"] == []
    for request in ({}, {"page_numbers": [2]}):
        response = client.post(url + "/repair-weak-pages", json=request)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["remaining_weak_pages"] == []
        assert result["repaired_pages"] == []
        assert result["chunks_updated"] == 0

    db_session.expire_all()
    active = document_repair._active_chunks(db_session, document)
    rows = db_session.execute(text(
        "SELECT chunk_id, text FROM chunk_fts WHERE document_id=:id"
    ), {"id": document.id}).all()
    assert sorted(rows) == sorted((item.id, item.text) for item in active)
    assert sum(body.count(second) for _, body in rows) == 1
    if damaged:
        assert [item.text for item in active] == [first, second]
        assert original_id not in [item.id for item in active]
        assert document.content_clean == first + "\n\n" + second
    else:
        assert rows == [(original_id, indexed_text)]
