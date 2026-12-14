from io import BytesIO
from random import Random
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import httpx
import pymupdf
import pytest
from fastapi import HTTPException
from PIL import Image

from app.config import get_settings
from app.models import Chapter, Document, Subject
from app.services.materials import document_ingest, documents, ocr, ocr_transcription, ocr_vision, pdf_split
from app.services.platform import limits

_MIB = 1024 * 1024
_DOCUMENTS = "/api/documents"


def _png(size=(40, 40), pixels=None):
    output = BytesIO()
    image = Image.frombytes("RGB", size, pixels) if pixels else Image.new("RGB", size, "white")
    with image:
        image.save(output, format="PNG")
    return output.getvalue()


def _pdf(page_count, *, with_images=False):
    random = Random(42)
    with pymupdf.open() as document:
        for number in range(1, page_count + 1):
            page = document.new_page()
            page.insert_text((50, 100), f"Original page {number}")
            if with_images:
                page.insert_image(pymupdf.Rect(50, 110, 90, 150), stream=_png(pixels=random.randbytes(40 * 40 * 3)))
        return document.tobytes()


@pytest.mark.parametrize("model, available", [("deepseek-ai/DeepSeek-V4.1", True), ("deepseek-chat", False)])
def test_main_model_vision_configuration(client, monkeypatch, model, available):
    settings = get_settings()
    for key, value in {
        "deepseek_model": model, "deepseek_api_key": "main-test-key", "deepseek_base_url": "https://main.test/v1",
        "vision_model": "", "vision_api_key": "unused-key", "vision_base_url": "https://unused.test/v1",
    }.items():
        monkeypatch.setattr(settings, key, value)
    factory = MagicMock()
    create = factory.return_value.__enter__.return_value.chat.completions.create
    create.return_value = SimpleNamespace(choices=[
        SimpleNamespace(message=SimpleNamespace(content="$x^2$"), finish_reason="stop"),
    ])
    monkeypatch.setattr(ocr_vision, "OpenAI", factory)
    assert client.get("/api/ocr/capabilities").json() == {
        "vision_available": available, "vision_model": model if available else None,
    }
    response = client.post("/api/ocr/preview?mode=vision", files={"file": ("page.png", _png())})
    if available:
        assert response.status_code == 200, response.text
        assert response.json()["text"] == "$x^2$"
        factory.assert_called_once_with(api_key="main-test-key", base_url="https://main.test/v1",
                                        timeout=settings.vision_timeout, max_retries=0)
        assert create.call_args.kwargs["model"] == model
    else:
        assert response.status_code == 400, response.text
        factory.assert_not_called()


@pytest.mark.parametrize("outcome", ["success", "redirect", "private", "bad_response"])
def test_external_transcription_pins_https_and_falls_back(monkeypatch, tmp_path, outcome):
    path = tmp_path / "page.png"
    path.write_bytes(_png())
    settings = get_settings()
    monkeypatch.setattr(settings, "ocr_transcribe_url", "https://transcribe.test/page")
    monkeypatch.setattr(settings, "ocr_transcribe_key", "external-test-key")
    address = "127.0.0.1" if outcome == "private" else "93.184.216.34"
    monkeypatch.setattr("socket.getaddrinfo", lambda *args, **kwargs: [(None, None, None, None, (address, 443))])
    local = Mock(return_value=[{"text": "RapidOCR recovered"}])
    monkeypatch.setattr(ocr, "extract_items", local)

    def reply(request):
        assert outcome != "private"
        assert request.url.host == address
        assert request.headers["Host"] == "transcribe.test"
        assert request.extensions["sni_hostname"] == "transcribe.test"
        assert request.headers["Authorization"] == "Bearer external-test-key"
        assert b'name="file"; filename="page.png"' in request.read()
        if outcome == "redirect":
            return httpx.Response(307, headers={"Location": "https://private.test"})
        return httpx.Response(200, json={"markdown": "# A page" if outcome == "success" else " "})

    transport = Mock(side_effect=reply)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", transport)
    result = ocr_transcription.transcribe_page(path)
    assert transport.call_count == (outcome != "private")
    if outcome == "success":
        assert result == ("# A page", "")
        local.assert_not_called()
    else:
        assert result.markdown == "RapidOCR recovered" and result.warning
        local.assert_called_once()


@pytest.mark.parametrize("pages, large, over_limit, parts", [
    (60, False, False, 1), (61, True, False, 2), (200, True, False, 4), (201, True, True, 5),
])
def test_inspect_upload_page_thresholds(client, monkeypatch, pages, large, over_limit, parts):
    monkeypatch.setattr(ocr, "extract_items", Mock(side_effect=AssertionError("preflight must avoid OCR")))
    content = _pdf(pages)
    response = client.post(_DOCUMENTS + "/inspect-upload", files={"file": ("notes.PDF", content)})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["filename"] == "notes.PDF"
    assert result["size_bytes"] == len(content)
    assert result["page_count"] == pages
    assert result["large_warning"] is result["needs_split"] is large
    assert result["exceeds_single_limit"] is over_limit
    assert result["recommended_parts"] == parts
    assert bool(result["warning"]) is large
    assert result["estimated_minutes"] > 0


def test_inspect_upload_size_thresholds(client, monkeypatch):
    for size in (10 * _MIB, 10 * _MIB + 1):
        result = client.post(_DOCUMENTS + "/inspect-upload", files={"file": ("notes.txt", b"x" * size)}).json()
        assert result["page_count"] is None
        assert result["large_warning"] is (size > 10 * _MIB)
        assert result["needs_split"] is result["exceeds_single_limit"] is False
    start, end = _pdf(1).rsplit(b"startxref", 1)
    maximum = 11 * _MIB
    monkeypatch.setattr(limits, "MAX_DOCUMENT_BYTES", maximum)
    padding = b"%" + b"x" * (maximum - len(start) - len(end) - len(b"startxref") - 1) + b"\n"
    content = start + padding + b"startxref" + end
    assert len(content) == maximum + 1
    at_limit = start + padding[:-2] + b"\n" + b"startxref" + end
    result = client.post(_DOCUMENTS + "/inspect-upload", files={"file": ("limit.pdf", at_limit)}).json()
    assert result["needs_split"] is result["exceeds_single_limit"] is False
    response = client.post(_DOCUMENTS + "/inspect-upload", files={"file": ("large.pdf", content)})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["page_count"] == 1
    assert result["large_warning"] is result["needs_split"] is result["exceeds_single_limit"] is True


@pytest.mark.parametrize("route", ["/inspect-upload", "/upload-split"])
def test_large_upload_is_bounded_and_rejects_invalid_pdf(client, monkeypatch, route):
    monkeypatch.setattr(limits, "MAX_SPLIT_UPLOAD_BYTES", 64)
    oversized = client.post(_DOCUMENTS + route, files={"file": ("over.pdf", b"x" * 65)})
    malformed = client.post(_DOCUMENTS + route, files={"file": ("bad.pdf", b"x")})
    assert oversized.status_code == 413
    assert malformed.status_code == 422


def test_split_upload_saves_numbered_volumes_and_enqueues_after_commit(client, db_session, monkeypatch):
    subject = Subject(name="Calculus")
    db_session.add(subject)
    db_session.flush()
    chapter = Chapter(name="Derivatives", subject_id=subject.id)
    db_session.add(chapter)
    db_session.commit()
    enqueued = Mock()
    monkeypatch.setattr(document_ingest, "enqueue_background_index", enqueued)
    upload = {"files": {"file": ("讲义.pdf", _pdf(101))},
              "data": {"tags": " math, notes ", "subject_id": subject.id, "chapter_id": chapter.id,
                       "auto_classify": "true", "ai_enhance": "true"}}
    response = client.post(_DOCUMENTS + "/upload-split", **upload)
    assert response.status_code == 200, response.text
    result = response.json()
    assert (result["split_count"], result["total_pages"]) == (3, 101)
    assert [part["filename"] for part in result["parts"]] == [
        "讲义（第1部分 p.1-50）.pdf", "讲义（第2部分 p.51-100）.pdf", "讲义（第3部分 p.101-101）.pdf",
    ]
    start = 1
    for part, page_count in zip(result["parts"], (50, 50, 1), strict=True):
        assert part["status"] == "processing"
        assert (part["subject_id"], part["chapter_id"], part["tags"]) == (subject.id, chapter.id, ["math", "notes"])
        assert db_session.get(Document, part["id"]).ingest_classification_mode == "model"
        raw = client.get(f"{_DOCUMENTS}/{part['id']}/raw").content
        assert len(raw) <= limits.MAX_DOCUMENT_BYTES
        with pymupdf.open(stream=raw, filetype="pdf") as volume:
            assert volume.page_count == page_count
            assert volume[0].get_text().strip() == f"Original page {start}"
        start += page_count
    assert [args.args for args in enqueued.call_args_list] == [(part["id"],) for part in result["parts"]]
    assert all(args.kwargs == {"ai_enhance": True} for args in enqueued.call_args_list)
    retry = client.post(_DOCUMENTS + "/upload-split", **upload)
    assert retry.status_code == 200, retry.text
    assert [part["id"] for part in retry.json()["parts"]] == [part["id"] for part in result["parts"]]


def test_split_respects_volume_byte_limit(monkeypatch):
    content = _pdf(3, with_images=True)
    budget = max(len(part.content) for part in pdf_split.split_pdf_bytes(content, "scans.pdf", pages_per_part=1))
    monkeypatch.setattr(limits, "MAX_DOCUMENT_BYTES", budget)
    parts = list(pdf_split.split_pdf_bytes(content, "scans.pdf"))
    assert [part.page_count for part in parts] == [1, 1, 1]
    assert all(len(part.content) <= budget for part in parts)
    monkeypatch.setattr(limits, "MAX_DOCUMENT_BYTES", 100)
    with pytest.raises(limits.ResourceLimitError, match="第 1 页"):
        list(pdf_split.split_pdf_bytes(content, "scans.pdf"))


def test_split_upload_failure_leaves_no_partial_batch(client, monkeypatch, tmp_path):
    save = documents.save_for_background_index
    enqueue = Mock()

    def fail_second(session, document, *args, **kwargs):
        if "第2部分" in document.filename:
            raise HTTPException(409, "forced conflict")
        return save(session, document, *args, **kwargs)

    monkeypatch.setattr(documents, "save_for_background_index", fail_second)
    monkeypatch.setattr(document_ingest, "enqueue_background_index", enqueue)
    response = client.post(_DOCUMENTS + "/upload-split", files={"file": ("notes.pdf", _pdf(51))})
    assert response.status_code == 409, response.text
    oversized = client.post(_DOCUMENTS + "/upload-split", files={"file": ("notes.pdf", _pdf(601))})
    assert oversized.status_code == 413, oversized.text
    assert client.get(_DOCUMENTS).json() == []
    assert list((tmp_path / "data" / "uploads").glob("*.pdf")) == []
    enqueue.assert_not_called()
