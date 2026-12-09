import sys
from io import BytesIO
from time import monotonic, sleep
from types import SimpleNamespace

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter

from app.config import get_settings
from app.services.materials import ocr, ocr_vision, parsing, pdf_quality
from test_documents import pdf_bytes


LOCAL_TEXT = "Local OCR recovered text from the scanned document."
VISION_TEXT = "# Vision OCR\n\n- Scanned text\n  - Nested item"


@pytest.fixture
def image_bytes():
    buffer = BytesIO()
    Image.new("RGB", (200, 150), "#eeeeee").save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture
def make_pdf(tmp_path):
    def create(*pages):
        path = tmp_path / "source.pdf"
        writer = PdfWriter()
        for text, has_image in pages:
            reader = PdfReader(BytesIO(pdf_bytes()))
            contents = f"BT /F1 12 Tf 50 720 Td ({text}) Tj ET\n" if text else ""
            if has_image:
                contents += "q 500 0 0 600 50 100 cm BI /W 1 /H 1 /CS /RGB /BPC 8 /F /AHx ID EEEEEE> EI Q\n"
            reader.pages[0]["/Contents"].set_data(contents.encode("ascii"))
            writer.append(reader)
        with path.open("wb") as stream:
            writer.write(stream)
        return path

    return create


@pytest.fixture
def local_ocr(monkeypatch):
    calls = []

    def extract(path):
        with Image.open(path) as image:
            assert image.format == "PNG"
        calls.append(path)
        return [{"box": [[30, 100], [400, 100], [400, 130], [30, 130]],
                 "text": LOCAL_TEXT, "score": 0.99}]

    monkeypatch.setattr(get_settings(), "pdf_ocr_fallback", True)
    monkeypatch.setattr(ocr, "extract_items", extract)
    return calls


def test_pseudo_text_layer_triggers_full_page_ocr(make_pdf, local_ocr):
    path = make_pdf(("Header / p. 1", True))
    quality = pdf_quality.inspect_page([], [{"text": "Header / p. 1"}], image_count=1)
    assert quality["low_text_image_page"]
    assert quality["needs_ocr"]
    page, = parsing.parse_pdf(path)
    assert len(local_ocr) == 1
    assert page.source == "ocr_fallback"
    assert page.text == LOCAL_TEXT


def test_dense_page_with_image_uses_native_markdown(make_pdf, local_ocr, monkeypatch):
    text = "A" * 45
    markdown = "# Heading\n\n- First\n  - Second\n\n| Column |\n|---|\n| Cell |"

    def convert(path, **options):
        assert options == {"pages": [1], "page_chunks": True, "use_ocr": False}
        return [{"text": markdown}]

    monkeypatch.setitem(sys.modules, "pymupdf4llm", SimpleNamespace(to_markdown=convert))
    path = make_pdf(("Header", True), (text, True))
    _, page = parsing.parse_pdf(path)
    assert len(local_ocr) == 1
    assert page.source == "pdf_markdown"
    assert page.text == markdown


@pytest.mark.parametrize("output", [None, [{"text": "  "}], [{"text": "-----\n"}]])
def test_native_markdown_falls_back(make_pdf, monkeypatch, output):
    module = None if output is None else SimpleNamespace(to_markdown=lambda *args, **kwargs: output)
    monkeypatch.setitem(sys.modules, "pymupdf4llm", module)
    path = make_pdf(("Native text survives the optional converter.", False))
    page, = parsing.parse_pdf(path)
    assert page.source == "pdf_layout"
    assert "".join(page.text.split()) == "Nativetextsurvivestheoptionalconverter."


@pytest.mark.parametrize("limit", ["pages", "seconds"])
def test_pdf_ocr_budget_marks_remaining_pages(make_pdf, local_ocr, monkeypatch, limit):
    if limit == "pages":
        monkeypatch.setattr(parsing, "MAX_PDF_OCR_PAGES", 1)
    else:
        times = iter([0.0, 1.0, 120.0, 121.0])
        monkeypatch.setattr(parsing, "time", SimpleNamespace(monotonic=lambda: next(times)))
    path = make_pdf(("First", True), ("Second", True), ("", True))
    pages = parsing.parse_file(path, "pdf")
    assert len(local_ocr) == 1
    assert [page.source for page in pages] == ["ocr_fallback", "ocr_pending", "ocr_pending"]
    assert pages[1].text == "Second"
    assert "预算上限" in pages[2].warnings[0]
    summary = " ".join(pdf_quality.summarize_document_warnings(pages))
    assert "待 OCR 2 页" in summary
    assert "本地 OCR 1 页" in summary


def test_empty_pending_pdf_still_surfaces_warning(make_pdf, local_ocr, monkeypatch):
    monkeypatch.setattr(parsing, "MAX_PDF_OCR_PAGES", 0)
    path = make_pdf(("", True))
    page, = parsing.parse_file(path, "pdf")
    assert not local_ocr
    assert page.text == ""
    assert page.source == "ocr_pending"


def test_ocr_budget_defaults():
    assert parsing.MAX_PDF_OCR_PAGES >= 60
    assert parsing.MAX_PDF_OCR_SECONDS >= 120.0
    assert parsing.MAX_AI_ENHANCE_PAGES == 20


@pytest.mark.parametrize("source_type", ["pdf", "image"])
@pytest.mark.parametrize("vision", ["success", "error", "unavailable"])
def test_ai_enhance_precedes_local_ocr(
    source_type, vision, make_pdf, tmp_path, image_bytes, local_ocr, monkeypatch,
):
    if source_type == "pdf":
        path = make_pdf(("Header", True))
    else:
        path = tmp_path / "source.png"
        path.write_bytes(image_bytes)
    calls = []

    def extract(image_path):
        with Image.open(image_path) as image:
            assert image.format == "PNG"
        calls.append(image_path)
        if vision == "error":
            raise ocr.OcrError("vision unavailable")
        return VISION_TEXT

    monkeypatch.setattr(ocr_vision, "vision_available", lambda: vision != "unavailable")
    monkeypatch.setattr(ocr_vision, "extract_vision_markdown", extract)
    page, = parsing.parse_file(path, source_type, ai_enhance=True)
    assert len(calls) == (vision != "unavailable")
    if vision == "success":
        assert page.text == VISION_TEXT
        assert page.source == "vision_ocr"
        assert not local_ocr
    else:
        assert page.text == LOCAL_TEXT
        assert len(local_ocr) == 1
        assert any("AI 加强" in warning for warning in pdf_quality.summarize_document_warnings([page]))


def test_pdf_uses_local_ocr_after_vision_page_limit(make_pdf, local_ocr, monkeypatch):
    monkeypatch.setattr(parsing, "MAX_AI_ENHANCE_PAGES", 1)
    monkeypatch.setattr(ocr_vision, "vision_available", lambda: True)
    monkeypatch.setattr(ocr_vision, "extract_vision_markdown", lambda _: VISION_TEXT)
    path = make_pdf(("Page 1", True), ("Page 2", True))
    pages = parsing.parse_pdf(path, ai_enhance=True)
    assert [page.source for page in pages] == ["vision_ocr", "ocr_fallback"]
    assert len(local_ocr) == 1


@pytest.mark.parametrize("background", [False, True])
def test_upload_form_threads_ai_enhance(client, image_bytes, local_ocr, monkeypatch, background):
    calls = []

    def extract(path):
        calls.append(path)
        return VISION_TEXT

    monkeypatch.setattr(ocr_vision, "vision_available", lambda: True)
    monkeypatch.setattr(ocr_vision, "extract_vision_markdown", extract)
    response = client.post(
        "/api/documents/upload",
        files={"file": ("image.png", image_bytes, "image/png")},
        data={"ai_enhance": "true", "background": str(background).lower()},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    if background:
        deadline = monotonic() + 5
        while result["status"] == "processing" and monotonic() < deadline:
            sleep(0.02)
            response = client.get(f"/api/documents/{result['id']}")
            assert response.status_code == 200, response.text
            result = response.json()
    assert result["status"] == "ready", result
    assert len(calls) == 1
    assert not local_ocr
