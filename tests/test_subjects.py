import sqlite3
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app import db
from app.config import get_settings
from app.main import app
from app.models import Subject
from app.services.materials import documents
from test_documents import pdf_bytes


@pytest.fixture
def subject(client):
    response = client.post("/api/subjects", json={"name": "  高等数学  "})
    assert response.status_code == 200, response.text
    return response.json()


def add_text(client, subject_id=None):
    response = client.post("/api/documents/text", json={
        "title": "课堂笔记", "text": "极限与微积分的基础知识。" * 100 + (subject_id or "未分类"),
        "tags": ["数学"], "subject_id": subject_id,
    })
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ready"
    return response.json()


def test_create_list_defaults_and_order(client, subject):
    UUID(subject["id"])
    assert subject["name"] == "高等数学"
    assert subject["description"] is None
    assert subject["color"] == "#6366f1" and subject["icon"] == "📘"
    assert subject["document_count"] == subject["chunk_count"] == 0
    assert subject["created_at"].endswith("+00:00")
    second = client.post("/api/subjects", json={
        "name": "物理", "description": "力学", "color": "#aAbB12", "icon": "📐",
    }).json()
    assert second["description"] == "力学" and second["icon"] == "📐"
    assert client.get("/api/subjects").json() == [subject, second]
    assert client.get("/api/stats").json()["subjects"] == 2


@pytest.mark.parametrize("name", ["高等数学", " 高等数学 ", "\t高等数学\n"])
def test_duplicate_name(client, subject, name):
    response = client.post("/api/subjects", json={"name": name})
    assert response.status_code == 400
    assert response.json() == {"detail": "学科名已存在"}


@pytest.mark.parametrize("name", ["", "  ", "\t\n"])
def test_empty_name_create_and_patch(client, subject, name):
    assert client.post("/api/subjects", json={"name": name}).status_code == 400
    assert client.patch(f"/api/subjects/{subject['id']}", json={"name": name}).status_code == 400
    assert client.get("/api/subjects").json() == [subject]


def test_patch_subject(client, subject):
    path = f"/api/subjects/{subject['id']}"
    assert client.patch(path, json={}).json() == subject
    assert client.patch(path, json={"name": " 高等数学 "}).json() == subject
    document = add_text(client, subject["id"])
    changed = client.patch(path, json={
        "name": " 数学分析 ", "description": "新描述", "color": "#112233", "icon": "📐",
    }).json()
    assert changed["name"] == "数学分析" and changed["description"] == "新描述"
    assert changed["color"] == "#112233" and changed["icon"] == "📐"
    assert changed["document_count"] == 1 and changed["chunk_count"] == document["chunk_count"]
    assert client.get(f"/api/documents/{document['id']}").json()["subject_name"] == "数学分析"
    assert client.patch(path, json={"description": None}).json()["description"] is None
    other = client.post("/api/subjects", json={"name": "物理"}).json()
    response = client.patch(path, json={"name": other["name"]})
    assert response.status_code == 400 and response.json() == {"detail": "学科名已存在"}
    assert client.patch(path, json={"name": None}).status_code == 400


def test_upload_filter_and_counts(client, subject):
    response = client.post("/api/documents/upload", data={"subject_id": subject["id"]},
                           files={"file": ("math.txt", ("微积分知识。" * 150).encode())})
    assert response.status_code == 200, response.text
    uploaded = response.json()
    assert uploaded["status"] == "ready" and uploaded["subject_name"] == subject["name"]
    second = add_text(client, subject["id"])
    unclassified = add_text(client)
    other_subject = client.post("/api/subjects", json={"name": "物理"}).json()
    add_text(client, other_subject["id"])
    rows = client.get("/api/documents", params={"subject_id": subject["id"]}).json()
    assert {row["id"] for row in rows} == {uploaded["id"], second["id"]}
    assert client.get("/api/documents", params={"subject_id": "none"}).json() == [{**unclassified, "classification": None}]
    assert client.get("/api/documents", params={"subject_id": "missing"}).json() == []
    assert client.get("/api/documents", params={"subject_id": subject["id"], "tag": "数学", "q": "课堂"}).json() == [{**second, "classification": None}]
    summary = client.get("/api/subjects").json()[0]
    assert summary["document_count"] == 2
    assert summary["chunk_count"] == uploaded["chunk_count"] + second["chunk_count"]


def test_patch_document_subject_and_null(client, subject):
    document = add_text(client)
    path = f"/api/documents/{document['id']}"
    result = client.patch(path, json={"subject_id": subject["id"]}).json()
    assert result["subject_id"] == subject["id"] and result["subject_name"] == subject["name"]
    # 原有 title/tags 的 null 仍忽略，遗漏 subject_id 仍保持关联。
    result = client.patch(path, json={"title": None, "tags": None}).json()
    assert result["title"] == document["title"] and result["tags"] == document["tags"]
    assert result["subject_id"] == subject["id"]
    other = client.post("/api/subjects", json={"name": "物理"}).json()
    assert client.patch(path, json={"subject_id": other["id"]}).json()["subject_name"] == "物理"
    result = client.patch(path, json={"subject_id": None}).json()
    assert result["subject_id"] is None and result["subject_name"] is None
    assert client.get("/api/subjects").json()[1]["document_count"] == 0


def test_delete_preserves_document_chunks_and_file(client, subject):
    document = add_text(client, subject["id"])
    before = client.get("/api/stats").json()
    assert client.delete(f"/api/subjects/{subject['id']}").json() == {"ok": True}
    result = client.get(f"/api/documents/{document['id']}").json()
    assert result["subject_id"] is None and result["subject_name"] is None
    assert result["chunk_count"] == document["chunk_count"]
    assert client.post(f"/api/documents/{document['id']}/reindex").json()["status"] == "ready"
    assert client.get("/api/stats").json() == {**before, "subjects": 0}
    assert client.get("/api/documents", params={"subject_id": "none"}).json()[0]["id"] == document["id"]
    assert client.post("/api/subjects", json={"name": subject["name"]}).status_code == 200


@pytest.mark.parametrize("kind", ["upload", "text", "ingest-url", "ingest-arxiv", "patch"])
def test_invalid_subject_rejected_before_ingestion(client, kind):
    before = client.get("/api/stats").json()
    if kind == "upload":
        response = client.post("/api/documents/upload", data={"subject_id": "missing"},
                               files={"file": ("test.txt", b"content")})
    elif kind == "patch":
        document = add_text(client)
        before = client.get("/api/stats").json()
        response = client.patch(f"/api/documents/{document['id']}", json={"subject_id": "missing", "title": "不能保存"})
        assert client.get(f"/api/documents/{document['id']}").json()["title"] == document["title"]
    else:
        payload = {"text": {"title": "笔记", "text": "内容"},
                   "ingest-url": {"url": "https://example.com"},
                   "ingest-arxiv": {"pdf_url": "https://arxiv.org/pdf/1234"}}[kind]
        response = client.post(f"/api/documents/{kind}", json={**payload, "subject_id": "missing"})
    assert response.status_code == 400 and response.json() == {"detail": "学科不存在"}
    assert client.get("/api/stats").json() == before


@pytest.mark.parametrize("kind", ["ingest-url", "ingest-arxiv"])
def test_url_arxiv_subject(client, subject, monkeypatch, kind):
    def get(url, **kwargs):
        content = pdf_bytes() if kind == "ingest-arxiv" else ("<article>" + "微积分知识。" * 100 + "</article>").encode()
        return httpx.Response(200, content=content, request=httpx.Request("GET", url))

    monkeypatch.setattr("app.routers.materials.documents.download", get)
    payload = {"pdf_url": "https://arxiv.org/pdf/1234"} if kind == "ingest-arxiv" else {"url": "https://example.com"}
    response = client.post(f"/api/documents/{kind}", json={**payload, "subject_id": subject["id"]})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "ready" and result["subject_id"] == subject["id"]
    assert result["subject_name"] == subject["name"]


def test_subject_user_isolation(client, subject, monkeypatch):
    document = add_text(client, subject["id"])
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get("/api/subjects").json() == []
    assert client.get("/api/stats").json()["subjects"] == 0
    path = f"/api/subjects/{subject['id']}"
    assert client.patch(path, json={"name": "其他"}).status_code == 404
    assert client.delete(path).status_code == 404
    assert client.post("/api/documents/text", json={"title": "笔记", "text": "内容", "subject_id": subject["id"]}).status_code == 400
    own_document = add_text(client)
    assert client.patch(f"/api/documents/{own_document['id']}", json={"subject_id": subject["id"]}).status_code == 400
    other = client.post("/api/subjects", json={"name": subject["name"]}).json()
    assert other["id"] != subject["id"]
    assert other["document_count"] == other["chunk_count"] == 0
    assert client.get("/api/documents", params={"subject_id": subject["id"]}).json() == []
    monkeypatch.setattr(get_settings(), "default_user_id", "local")
    assert client.get(f"/api/documents/{document['id']}").json()["subject_id"] == subject["id"]


@pytest.mark.parametrize("method", ["patch", "delete"])
def test_missing_subject(client, method):
    kwargs = {"json": {"name": "数学"}} if method == "patch" else {}
    assert getattr(client, method)("/api/subjects/missing", **kwargs).status_code == 404


def test_legacy_migration_preserves_data_and_is_repeatable(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as connection:
        connection.execute("""CREATE TABLE documents (
            id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(100), created_at DATETIME,
            title TEXT, filename TEXT, source_type VARCHAR(20), source_url TEXT,
            file_path TEXT, tags JSON, status VARCHAR(20), char_count INTEGER,
            error TEXT, updated_at DATETIME
        )""")
        connection.execute("""INSERT INTO documents
            (id, user_id, created_at, title, source_type, tags, status, char_count)
            VALUES ('old', 'local', '2026-01-01 00:00:00', '旧资料', 'text', '[]', 'ready', 0)
        """)
    engine = db.make_engine(f"sqlite:///{path.as_posix()}")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
    monkeypatch.setattr(documents, "STORAGE_ROOT", tmp_path)
    try:
        with TestClient(app) as client:
            db.init_db()
            assert "subject_id" in {column["name"] for column in inspect(engine).get_columns("documents")}
            assert "ix_documents_subject_id" in {index["name"] for index in inspect(engine).get_indexes("documents")}
            assert "subjects" in inspect(engine).get_table_names()
            old = client.get("/api/documents/old").json()
            assert old["title"] == "旧资料" and old["subject_id"] is None
            subject = client.post("/api/subjects", json={"name": "数学"}).json()
            assert client.patch("/api/documents/old", json={"subject_id": subject["id"]}).json()["subject_name"] == "数学"
            assert client.delete(f"/api/subjects/{subject['id']}").status_code == 200
            assert client.get("/api/documents/old").json()["subject_id"] is None
            with db.SessionLocal() as session:
                assert session.scalar(text("PRAGMA integrity_check")) == "ok"
    finally:
        engine.dispose()


def test_migration_failure_warns_and_startup_continues(client, monkeypatch, caplog):
    original_inspect = db.inspect
    injected = False

    def fail_inspection(*args):
        # This test covers the optional documents.subject_id migration. Other
        # required startup schemas must remain inspectable (e.g. assistant).
        inspector = original_inspect(*args)
        original_columns = inspector.get_columns

        def columns(table, *args, **kwargs):
            nonlocal injected
            if table == "documents" and not injected:
                injected = True
                raise OperationalError("inspect", {}, sqlite3.OperationalError("模拟迁移失败"))
            return original_columns(table, *args, **kwargs)

        inspector.get_columns = columns
        return inspector

    monkeypatch.setattr(db, "inspect", fail_inspection)
    db.init_db()
    assert "学科档案迁移失败" in caplog.text
    assert client.get("/api/health").status_code == 200


def test_fresh_database_subject_foreign_key(client, subject):
    document = add_text(client, subject["id"])
    with db.SessionLocal() as session:
        session.delete(session.get(Subject, subject["id"]))
        session.commit()
    assert client.get(f"/api/documents/{document['id']}").json()["subject_id"] is None


@pytest.mark.parametrize("size", [1, 2])
def test_delete_subject_with_documents(client, subject, size):
    ids = [subject["id"]]
    if size == 2:
        ids.append(client.post("/api/subjects", json={"name": "物理"}).json()["id"])
    removed = [add_text(client, sid) for sid in ids]
    kept = add_text(client)
    path = "/api/subjects/delete-with-documents"
    payload = {"ids": ids, "expected_document_count": size}
    assert client.post(path, json={**payload, "expected_document_count": 0}).status_code == 409
    assert client.post(path, json={**payload, "ids": ids + ["missing"]}).status_code == 404
    assert len(client.get("/api/documents").json()) == size + 1
    assert client.post(path, json=payload).status_code == 200
    assert client.get("/api/courses").status_code == 200
    assert client.get("/api/subjects").json() == []
    assert [d["id"] for d in client.get("/api/documents").json()] == [kept["id"]]
    for record in removed:
        assert client.get("/api/documents/" + record["id"]).status_code == 404


def test_subject_delete_restores_files_on_failure(client, subject, monkeypatch, db_session):
    from app.models import Document

    sid = subject["id"]
    files = {}
    for name in ("one.txt", "two.txt"):
        data = (name * 150).encode()
        result = client.post("/api/documents/upload", data={"subject_id": sid}, files={"file": (name, data)})
        doc = db_session.get(Document, result.json()["id"])
        files[documents.STORAGE_ROOT / doc.file_path] = data
    db_session.rollback()
    original = documents.clear_chunks

    def fail_second(*args):
        if all(not path.exists() for path in files):
            raise OSError("second file")
        original(*args)

    monkeypatch.setattr(documents, "clear_chunks", fail_second)
    with pytest.raises(OSError, match="second file"):
        client.post("/api/subjects/delete-with-documents", json={"ids": [sid], "expected_document_count": 2})
    assert client.get("/api/subjects").json()[0]["document_count"] == 2
    assert all(path.read_bytes() == data for path, data in files.items())
