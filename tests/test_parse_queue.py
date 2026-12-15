from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import pymupdf
import pytest
from fastapi import UploadFile

from app.models import Document
from app.routers.materials.documents import _stage_upload
from app.services.materials import document_ingest as queue, documents, ocr, parsing
from app.services.platform import heavy_work
from test_ocr_transcription_and_split import _pdf

BASE = "/api/documents"
QUEUE = BASE + "/parse-queue"


@pytest.fixture
def paused(client, monkeypatch):
    monkeypatch.setattr(queue, "_paused", True)
    monkeypatch.setattr(queue, "_PENDING", {})
    monkeypatch.setattr(queue, "_running", set())
    return client


def upload(client, filename, data):
    response = client.post(BASE + "/upload", data={"background": "true"}, files={"file": (filename, data)})
    assert response.status_code == 200, response.text
    return response.json()["id"]


def test_queue_ownership_order_and_atomic_delete(paused, db_session):
    first, second = [upload(paused, name + ".txt", name.encode()) for name in ("first", "second")]
    foreign = Document(user_id="other", title="private", source_type="pdf", status="processing")
    db_session.add(foreign)
    db_session.commit()
    queue._PENDING[foreign.id] = None
    result = paused.post(QUEUE + "/reorder", json={"document_ids": [second]}).json()
    assert [(r["document_id"], r["position"]) for r in result["items"]] == [(second, 1), (first, 2)]
    assert result["items"][0]["size_bytes"] == 6
    path = documents.raw_path(db_session.get(Document, first))
    for key, code in [(foreign.id, 404), (second, 409)]:
        queue._running.add(second)
        assert paused.post(QUEUE + "/batch-delete", json={"document_ids": [first, key]}).status_code == code
        assert path.exists() and first in queue._PENDING
    assert paused.post(QUEUE + "/batch-delete", json={"document_ids": [first]}).json() == {"deleted_ids": [first]}
    assert not path.exists() and first not in queue._PENDING


def test_merge_and_reparse(paused, db_session):
    ids = [upload(paused, name + ".txt", (name * 100).encode()) for name in ("first", "second")]
    result = paused.post(BASE + "/merge-parse", json={"document_ids": ids[::-1], "title": "merged"}).json()
    key = result["id"]
    assert key in queue._PENDING and result["status"] == "processing"
    queue._PENDING.pop(key)
    assert queue._run_background_index(key)
    body = paused.get(BASE + f"/{key}/content").json()["text"]
    assert body.index("second") < body.index("first")
    assert paused.post(BASE + f"/{key}/reparse?background=true").json()["status"] == "processing"
    assert key in queue._PENDING


def test_merge_pdf(paused, db_session):
    ids = [upload(paused, "part.pdf", _pdf(n)) for n in (2, 1)]
    key = paused.post(BASE + "/merge-parse", json={"document_ids": ids}).json()["id"]
    with pymupdf.open(documents.raw_path(db_session.get(Document, key))) as pdf:
        assert pdf.page_count == 3
        assert "page 2" in pdf[1].get_text()


def test_bounded_reads_and_cleanup():
    class Reader(BytesIO):
        def read(self, size=-1):
            assert 0 < size <= 256 * 1024
            return super().read(size)

    size = 11 * 1024 * 1024
    with _stage_upload(UploadFile(Reader(b"x" * size)), size) as path:
        assert path.stat().st_size == size
    assert not path.exists()


def test_ocr_concurrency(monkeypatch):
    monkeypatch.setattr(ocr, "_get_engine", lambda: lambda path: ([], None))
    with ThreadPoolExecutor(1) as executor, heavy_work.heavy_work_slot(heavy_work.PDF_WORK):
        with pytest.raises(heavy_work.HeavyWorkBusy):
            executor.submit(ocr.extract_items, "image.png").result()
        monkeypatch.setattr(heavy_work, "OCR_CONCURRENCY", 2)
        assert executor.submit(ocr.extract_items, "image.png").result() == []


@pytest.mark.parametrize("error, expected", [(MemoryError, "内存保护"), (TimeoutError, "超时")])
def test_failure_recorded(paused, monkeypatch, error, expected):
    key = upload(paused, "page.pdf", _pdf(1))

    def fail():
        raise error

    monkeypatch.setattr(parsing, "check_parse_memory", fail)
    queue._PENDING.pop(key)
    assert queue._run_background_index(key)
    item = paused.get(QUEUE).json()["items"][0]
    assert item["status"] == "failed" and expected in item["error"]


def test_page_limit_and_encryption(paused, monkeypatch):
    from app.services.platform import limits

    monkeypatch.setattr(limits, "MAX_PDF_PAGES", 1)
    with pymupdf.open(stream=_pdf(1), filetype="pdf") as pdf:
        locked = pdf.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="reader")
    for data, message in [(_pdf(2), "拆卷"), (locked, "加密")]:
        key = upload(paused, "page.pdf", data)
        queue._PENDING.pop(key)
        assert queue._run_background_index(key)
        assert message in paused.get(BASE + "/" + key).json()["error"]


def test_large_upload_and_failed_reparse(paused, monkeypatch, db_session):
    data = _pdf(1) + b" " * (11 * 1024 * 1024)
    key = upload(paused, "large.pdf", data)
    assert documents.raw_path(db_session.get(Document, key)).stat().st_size == len(data)
    assert upload(paused, "copy.pdf", data) == key
    original = paused.post(BASE + "/text", json={"title": "note", "text": "old material " * 30}).json()
    url = BASE + "/" + original["id"]
    assert paused.post(url + "/reparse?background=true").status_code == 200

    def fail(*args, **kwargs):
        raise MemoryError

    monkeypatch.setattr(documents, "raw_pages", fail)
    queue._PENDING.pop(original["id"])
    assert queue._run_background_index(original["id"])
    item = next(row for row in paused.get(QUEUE).json()["items"] if row["document_id"] == original["id"])
    assert item["status"] == "failed" and "内存保护" in item["error"]
    assert paused.get(url).json()["status"] == "ready"
    assert "old material" in paused.get(url + "/content").json()["text"]
