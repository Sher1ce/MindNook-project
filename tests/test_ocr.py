import base64
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from app.config import get_settings
from app.models import Chunk, Document
from app.services.materials import documents, ocr
from app.services.materials.parsing import parse_file


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
)
LINES = ["软件工程概述", "什么是软件工程？", "软件工程研究软件开发方法。"]
GET_ENGINE = ocr._get_engine


def items_for(lines):
    return [{"box": [[0, i * 40], [len(line) * 10, i * 40],
                     [len(line) * 10, i * 40 + 20], [0, i * 40 + 20]],
             "text": line, "score": 0.9} for i, line in enumerate(lines) if line.strip()]


@pytest.fixture(autouse=True)
def no_real_ocr(monkeypatch):
    def blocked():
        raise AssertionError("单元测试禁止运行真实 OCR")

    monkeypatch.setattr(ocr, "_get_engine", blocked)


@pytest.fixture
def ocr_lines(monkeypatch):
    monkeypatch.setattr(ocr, "extract_items", lambda path: items_for(LINES))


def test_preview(client, ocr_lines, monkeypatch):
    paths = []

    def extract(path):
        assert path.read_bytes() == PNG
        paths.append(path)
        return items_for(LINES)

    monkeypatch.setattr(ocr, "extract_items", extract)
    response = client.post("/api/ocr/preview", files={"file": ("screen.PNG", PNG)})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["text"] == "\n".join(LINES)
    assert result["line_count"] == 3
    assert result["width"] == result["height"] == 1
    assert type(result["elapsed_ms"]) is int and result["elapsed_ms"] >= 0
    assert result["calibration_ms"] == 0
    assert result["calibration_skipped"] == result["skip_reason"] == "no_key"
    assert paths and all(not path.exists() for path in paths)
    assert client.get("/api/documents").json() == []


def test_preview_rejects_non_image(client):
    response = client.post("/api/ocr/preview", files={"file": ("notes.txt", b"text")})
    assert response.status_code == 400
    assert response.json()["detail"]


@pytest.mark.parametrize("endpoint", ["/api/ocr/preview", "/api/documents/upload"])
def test_image_size_limit(client, endpoint):
    response = client.post(endpoint, files={"file": ("large.png", b"x" * (ocr.MAX_IMAGE_BYTES + 1))})
    assert response.status_code == 413
    assert response.json() == {"detail": "图片超过 10MB，请压缩后再上传"}
    assert client.get("/api/documents").json() == []


def test_exact_size_allowed(client, ocr_lines):
    response = client.post("/api/ocr/preview", files={"file": ("large.png", PNG.ljust(ocr.MAX_IMAGE_BYTES, b"\0"))})
    assert response.status_code == 200
    assert response.json()["line_count"] == 3


@pytest.mark.parametrize("extension,media_type", [
    ("png", "image/png"), ("jpg", "image/jpeg"), ("jpeg", "image/jpeg"),
    ("webp", "image/webp"), ("bmp", "image/bmp"),
])
def test_upload_and_raw(client, db_session, ocr_lines, extension, media_type):
    subject = client.post("/api/subjects", json={"name": "软件工程"}).json()
    response = client.post("/api/documents/upload", files={"file": (f"screen.{extension}", PNG)},
                           data={"tags": "课程, 截图", "subject_id": subject["id"]})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["source_type"] == "image" and result["status"] == "ready"
    assert result["raw_available"] is True
    assert result["tags"] == ["课程", "截图"]
    assert result["subject_id"] == subject["id"]
    assert result["char_count"] == len("\n".join(LINES))
    identifier = result["id"]
    chunks = db_session.scalars(select(Chunk).where(Chunk.document_id == identifier)).all()
    assert chunks and chunks[0].locator.startswith("截图正文")
    assert all(line in "".join(chunk.text for chunk in chunks) for line in LINES)
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts WHERE document_id=:id"), {"id": identifier}) == len(chunks)
    raw = client.get(f"/api/documents/{identifier}/raw")
    assert raw.status_code == 200 and raw.content == PNG
    assert raw.headers["content-type"] == media_type
    assert client.get(f"/api/documents/{identifier}").json()["raw_available"] is True
    assert client.post(f"/api/documents/{identifier}/reindex").json()["status"] == "ready"


def test_text_raw_unavailable(client, document):
    assert document["raw_available"] is False
    assert client.get(f"/api/documents/{document['id']}/raw").status_code == 404


def test_url_raw_unavailable(client, db_session):
    document = documents.new_document(db_session, title="网页", source_type="url")
    documents.save_and_index(db_session, document, b"<p>web article</p>", ".html")
    assert documents.document_out(db_session, document).raw_available is False
    assert client.get(f"/api/documents/{document.id}/raw").status_code == 404


@pytest.mark.parametrize("missing", ["file", "path"])
def test_raw_missing(client, db_session, ocr_lines, missing):
    result = client.post("/api/documents/upload", files={"file": ("screen.png", PNG)}).json()
    document = db_session.get(Document, result["id"])
    if missing == "file":
        (documents.STORAGE_ROOT / document.file_path).unlink()
    else:
        document.file_path = None
        db_session.commit()
    assert client.get(f"/api/documents/{document.id}/raw").status_code == 404
    assert client.get(f"/api/documents/{document.id}").json()["raw_available"] is False


def test_raw_ownership_and_unknown_id(client, ocr_lines, monkeypatch):
    result = client.post("/api/documents/upload", files={"file": ("screen.png", PNG)}).json()
    assert client.get("/api/documents/unknown/raw").status_code == 404
    monkeypatch.setattr(get_settings(), "default_user_id", "another-user")
    assert client.get(f"/api/documents/{result['id']}/raw").status_code == 404


@pytest.mark.parametrize("lines", [[], [" ", "\t"]])
def test_empty_upload_fails(client, monkeypatch, lines):
    monkeypatch.setattr(ocr, "extract_items", lambda path: items_for(lines))
    response = client.post("/api/documents/upload", files={"file": ("empty.png", PNG)})
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "failed" and result["error"] == "图片中未识别到文字"
    assert result["chunk_count"] == 0
    assert client.get(f"/api/documents/{result['id']}").json()["status"] == "failed"


def test_preview_empty_and_unknown_dimensions(client, monkeypatch):
    monkeypatch.setattr(ocr, "extract_items", lambda path: [])
    monkeypatch.setattr(ocr, "image_size", lambda path: (0, 0))
    result = client.post("/api/ocr/preview", files={"file": ("blank.png", PNG)}).json()
    assert result["text"] == "" and result["line_count"] == 0
    assert result["width"] == result["height"] == 0


def test_ocr_failure_and_temp_cleanup(client, monkeypatch):
    paths = []

    def fail(path):
        paths.append(path)
        raise ocr.OcrError("图片识别失败：测试错误")

    monkeypatch.setattr(ocr, "extract_items", fail)
    response = client.post("/api/ocr/preview", files={"file": ("bad.png", PNG)})
    assert response.status_code == 500
    assert response.json() == {"detail": "图片识别失败：测试错误"}
    assert paths and all(not path.exists() for path in paths)
    result = client.post("/api/documents/upload", files={"file": ("bad.png", PNG)}).json()
    assert result["status"] == "failed" and "图片识别失败" in result["error"]


def test_parse_image_locators(tmp_path, ocr_lines):
    (tmp_path / "screen.png").write_bytes(PNG)
    pages = parse_file(tmp_path / "screen.png", "image")
    assert [page.text for page in pages] == ["\n".join(LINES)]
    assert [page.locator for page in pages] == ["截图正文"]


def test_extract_filters_and_sorts(monkeypatch):
    def box(top):
        return [[0, top + 1], [1, top], [1, top + 2], [0, top + 2]]

    result = [(box(30), "  第三行  ", 0.9), (box(10), "第一行", 0.5),
              (box(20), "低置信度", 0.49), (box(0), " \t", 1.0)]
    monkeypatch.setattr(ocr, "_get_engine", lambda: lambda path: (result, None))
    assert ocr.extract_lines(Path("image.png")) == ["第一行", "第三行"]
    monkeypatch.setattr(ocr, "_get_engine", lambda: lambda path: (None, None))
    assert ocr.extract_lines(Path("blank.png")) == []


def test_extract_wraps_errors_and_availability(monkeypatch):
    def fail():
        raise RuntimeError("引擎不可用")

    monkeypatch.setattr(ocr, "_get_engine", fail)
    assert ocr.ocr_available() is False
    with pytest.raises(ocr.OcrError, match="图片识别失败：引擎不可用"):
        ocr.extract_lines(Path("image.png"))


def test_engine_lazy_singleton(monkeypatch):
    calls = []
    engine = object()
    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime",
                        SimpleNamespace(RapidOCR=lambda: calls.append(True) or engine))
    monkeypatch.setattr(ocr, "_get_engine", GET_ENGINE)
    monkeypatch.setattr(ocr, "_engine", None)
    assert calls == []
    assert ocr.ocr_available() is True
    assert ocr._get_engine() is engine
    assert ocr.ocr_available() is True
    assert calls == [True]


def test_engine_initialization_failure(monkeypatch):
    def fail():
        raise RuntimeError("初始化失败")

    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime", SimpleNamespace(RapidOCR=fail))
    monkeypatch.setattr(ocr, "_get_engine", GET_ENGINE)
    monkeypatch.setattr(ocr, "_engine", None)
    assert ocr.ocr_available() is False
    with pytest.raises(ocr.OcrError, match="图片识别失败：初始化失败"):
        ocr.extract_lines(Path("image.png"))
    assert ocr._engine is None


def test_engine_inference_failure(monkeypatch):
    def fail(path):
        raise ValueError("损坏的图片")

    monkeypatch.setattr(ocr, "_get_engine", lambda: fail)
    with pytest.raises(ocr.OcrError, match="图片识别失败：损坏的图片"):
        ocr.extract_lines(Path("bad.png"))


@pytest.mark.parametrize("filename,expected", [("A.PNG", True), ("a.jpeg", True),
                                               ("a.png.txt", False), ("", False)])
def test_is_image(filename, expected):
    assert ocr.is_image(filename) is expected
