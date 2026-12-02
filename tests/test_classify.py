import json
import sqlite3

import httpx
import pytest
from sqlalchemy import inspect, text
from sqlalchemy.orm import sessionmaker

from app import db
from app.config import get_settings
from app.llm import FakeLLM, LLMError
from app.models import KnowledgePoint, Subject
from app.services.materials import classify as classifier
from app.services.review import mistakes


@pytest.fixture
def subject(client):
    return client.post("/api/subjects", json={"name": "数学"}).json()


@pytest.fixture
def chapter(client, subject):
    return client.post("/api/chapters", json={"subject_id": subject["id"], "name": "第一章"}).json()


def add_document(client, **kwargs):
    response = client.post("/api/documents/text", json={"title": "笔记", "text": "极限和导数。" * 50, **kwargs})
    assert response.status_code == 200, response.text
    return response.json()


def suggestion(client):
    response = client.post("/api/classify", json={"text": "求函数的极限", "hint": "question"})
    assert response.status_code == 200, response.text
    return response.json()


def fake_result(monkeypatch, raw):
    class Stub:
        def chat(self, messages, **kwargs):
            assert kwargs["json_mode"] is True
            assert "分类" in messages[0]["content"]
            return json.dumps(raw)
    monkeypatch.setattr(classifier, "get_llm", lambda: Stub())


def test_chapter_crud_merge_counts_and_delete(client, subject, chapter):
    duplicate = client.post("/api/chapters", json={"subject_id": subject["id"], "name": " 第 一 章 "}).json()
    assert duplicate["id"] == chapter["id"]
    doc = add_document(client, chapter_id=chapter["id"])
    assert doc["subject_id"] == subject["id"]
    assert doc["chapter_name"] == "第一章"
    assert client.post(f"/api/documents/{doc['id']}/summarize").status_code == 200
    question = client.post("/api/mistakes", json={"question_text": "求导", "chapter_id": chapter["id"]}).json()["question"]
    rows = client.get("/api/chapters", params={"subject_id": subject["id"]}).json()
    assert len(rows) == 1
    assert rows[0]["document_count"] == 1
    assert rows[0]["knowledge_point_count"] == 5  # 文档与题目重合的知识点仅计一次
    patched = client.patch(f"/api/chapters/{chapter['id']}", json={"name": "函数", "order_index": 2}).json()
    assert patched["id"] == chapter["id"] and patched["order_index"] == 2
    assert client.delete(f"/api/chapters/{chapter['id']}").json() == {"ok": True}
    assert client.get(f"/api/documents/{doc['id']}").json()["chapter_id"] is None
    assert client.patch(f"/api/questions/{question['id']}", json={}).json()["chapter_id"] is None
    assert len(client.get("/api/knowledge-points").json()) == 5


def test_chapter_rename_merges_associations(client, subject, chapter):
    second = client.post("/api/chapters", json={"subject_id": subject["id"], "name": "第二章"}).json()
    doc = add_document(client, chapter_id=second["id"])
    result = client.patch(f"/api/chapters/{second['id']}", json={"name": "第 一 章"}).json()
    assert result["id"] == chapter["id"]
    assert client.get(f"/api/documents/{doc['id']}").json()["chapter_id"] == chapter["id"]
    assert len(client.get("/api/chapters").json()) == 1


def test_classify_fake_high_confidence(client, subject, chapter):
    result = suggestion(client)
    assert result["subject_id"] == subject["id"] and result["subject_name"] == "数学"
    assert result["confidence"] == 0.9 and result["needs_confirmation"] is False
    assert result["candidates"]["chapters"][0]["id"] == chapter["id"]


def test_no_subject_skips_llm(client, monkeypatch):
    monkeypatch.setattr(classifier, "get_llm", lambda: pytest.fail("无学科不应调用模型"))
    result = suggestion(client)
    assert result["confidence"] == 0 and result["needs_confirmation"] is True
    assert result["candidates"] == {"subjects": [], "chapters": [], "knowledge_points": []}


def test_mistake_auto_assigns_subject(client, subject):
    response = client.post("/api/mistakes", json={"question_text": "求函数极限"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["classification"]["auto"] is True
    assert result["classification"]["subject_id"] == subject["id"]
    assert all(kp["subject_id"] == subject["id"] for kp in result["knowledge_points"])


def test_mistake_low_confidence_is_saved(client, subject, monkeypatch):
    original = mistakes.classify
    def low(*args):
        return {**original(*args), "confidence": 0.4, "needs_confirmation": True}
    monkeypatch.setattr(mistakes, "classify", low)
    result = client.post("/api/mistakes", json={"question_text": "不确定题目"}).json()
    assert result["needs_confirmation"] is True and result["candidates"]["subjects"]
    assert result["classification"]["auto"] is False
    assert all(kp["subject_id"] is None for kp in result["knowledge_points"])
    assert result["question"]["id"] in [item["question_id"] for item in client.get("/api/review/items").json()]


def test_question_and_document_patch_and_clear(client, chapter, document, quiz):
    path = f"/api/questions/{quiz['questions'][0]['id']}"
    result = client.patch(path, json={"chapter_id": chapter["id"]}).json()
    assert result["chapter_name"] == "第一章"
    assert client.get(f"/api/quizzes/{quiz['id']}").json()["questions"][0]["chapter_name"] == "第一章"
    assert client.patch(path, json={"chapter_id": None}).json()["chapter_name"] is None
    path = f"/api/documents/{document['id']}"
    result = client.patch(path, json={"chapter_id": chapter["id"]}).json()
    assert result["chapter_name"] == "第一章"
    assert client.patch(path, json={"chapter_id": None}).json()["chapter_id"] is None
    assert client.patch(path, json={"chapter_id": "invalid"}).status_code == 404


@pytest.mark.parametrize("title", ["第一章 函数与极限", "第2节 导数", "Unit 3 English", "Chapter 4 Calculus"])
def test_summarize_creates_chapters_idempotently(client, subject, title):
    doc = add_document(client, title=title, subject_id=subject["id"])
    for _ in range(2):
        response = client.post(f"/api/documents/{doc['id']}/summarize")
        assert response.status_code == 200, response.text
    assert len(client.get("/api/chapters").json()) == 1
    assert client.get(f"/api/documents/{doc['id']}").json()["chapter_id"] is not None


def test_classify_discards_invalid_ids(client, subject, monkeypatch):
    fake_result(monkeypatch, {"subject_id": "bad", "chapter_id": "bad", "knowledge_point_ids": ["bad"], "confidence": 2})
    result = suggestion(client)
    assert result["subject_id"] is result["chapter_id"] is None
    assert result["knowledge_point_ids"] == [] and result["needs_confirmation"] is True


@pytest.mark.parametrize("confidence,expected", [(-1, 0), (2, 1), (0.749, 0.749), (0.75, 0.75), ("bad", 0), (None, 0), (float("nan"), 0)])
def test_confidence_policy(client, subject, monkeypatch, confidence, expected):
    fake_result(monkeypatch, {"subject_id": subject["id"], "confidence": confidence})
    result = suggestion(client)
    assert result["confidence"] == expected
    assert result["needs_confirmation"] == (expected < 0.75)


def test_classify_subject_mismatch_and_kp_validation(client, subject, chapter, monkeypatch, db_session):
    other = Subject(name="物理", user_id="local")
    db_session.add(other)
    db_session.flush()
    kp = KnowledgePoint(name="力", subject_id=other.id, user_id="local")
    db_session.add(kp)
    db_session.commit()
    fake_result(monkeypatch, {"subject_id": other.id, "chapter_id": chapter["id"],
                             "knowledge_point_ids": [kp.id, kp.id, "bad", {}], "confidence": 0.9})
    result = suggestion(client)
    assert result["chapter_id"] is None
    assert result["knowledge_point_ids"] == [kp.id]


def test_high_confidence_links_existing_kp(client, subject, chapter, monkeypatch, db_session):
    kp = KnowledgePoint(name="极限", subject_id=subject["id"], user_id="local")
    db_session.add(kp)
    db_session.commit()
    fake_result(monkeypatch, {"subject_id": subject["id"], "chapter_id": chapter["id"],
                             "knowledge_point_ids": [kp.id], "confidence": 0.8})
    result = client.post("/api/mistakes", json={"question_text": "极限题目"}).json()
    assert result["question"]["chapter_name"] == "第一章"
    assert kp.id in [p["id"] for p in result["knowledge_points"]]
    assert result["classification"]["knowledge_points"][0]["id"] == kp.id
    doc = add_document(client, auto_classify=True)
    assert doc["chapter_id"] == chapter["id"]
    assert doc["classification"]["auto"] is True


@pytest.mark.parametrize("kind", ["text", "upload", "ingest-url"])
@pytest.mark.parametrize("auto", [True, False])
def test_document_ingestion_chapter_and_auto(client, subject, chapter, monkeypatch, kind, auto):
    payload = {"auto_classify": auto}
    if not auto:
        payload["chapter_id"] = chapter["id"]
    if kind == "text":
        result = add_document(client, **payload)
    elif kind == "upload":
        response = client.post("/api/documents/upload", data=payload, files={"file": ("note.txt", "极限".encode(), "text/plain")})
        assert response.status_code == 200, response.text
        result = response.json()
    else:
        monkeypatch.setattr("app.routers.materials.documents.download", lambda url, **kw: httpx.Response(200, text="<article>极限</article>", request=httpx.Request("GET", url)))
        response = client.post("/api/documents/ingest-url", json={**payload, "url": "https://example.com"})
        assert response.status_code == 200, response.text
        result = response.json()
    assert result["subject_id"] == subject["id"]
    if auto:
        assert result["classification"]["auto"] is True
    else:
        assert result["chapter_name"] == "第一章"


def test_low_document_classification_not_applied(client, subject, chapter, monkeypatch):
    fake_result(monkeypatch, {"subject_id": subject["id"], "chapter_id": chapter["id"], "confidence": 0.4})
    doc = add_document(client, auto_classify=True)
    assert doc["subject_id"] is doc["chapter_id"] is None
    assert doc["classification"]["needs_confirmation"] is True


def test_user_isolation(client, subject, chapter, document, quiz, monkeypatch):
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get("/api/chapters").json() == []
    assert suggestion(client)["candidates"]["subjects"] == []
    assert client.patch(f"/api/chapters/{chapter['id']}", json={"name": "改名"}).status_code == 404
    assert client.delete(f"/api/chapters/{chapter['id']}").status_code == 404
    assert client.patch(f"/api/questions/{quiz['questions'][0]['id']}", json={"chapter_id": None}).status_code == 404
    assert client.post("/api/documents/text", json={"title": "x", "text": "x", "chapter_id": chapter["id"]}).status_code == 404


def test_explicit_subject_and_chapter_never_overwritten(client, subject, chapter, monkeypatch):
    other = client.post("/api/subjects", json={"name": "英语"}).json()
    assert client.post("/api/documents/text", json={"title": "x", "text": "x", "chapter_id": chapter["id"], "subject_id": other["id"]}).status_code == 400
    monkeypatch.setattr(mistakes, "classify", lambda *args: pytest.fail("显式分类不应覆盖"))
    result = client.post("/api/mistakes", json={"question_text": "x", "chapter_id": chapter["id"]}).json()
    assert result["question"]["chapter_id"] == chapter["id"]
    fake_result(monkeypatch, {"subject_id": other["id"], "confidence": 1})
    doc = add_document(client, subject_id=subject["id"], auto_classify=True)
    assert doc["subject_id"] == subject["id"] and doc["classification"]["auto"] is False


def test_classification_failure_keeps_ingestion_available(client, subject, monkeypatch):
    class Broken:
        def chat(self, *args, **kwargs):
            raise LLMError("unavailable")
    monkeypatch.setattr(classifier, "get_llm", lambda: Broken())
    assert suggestion(client)["needs_confirmation"] is True
    assert add_document(client, auto_classify=True)["status"] == "ready"
    assert client.post("/api/mistakes", json={"question_text": "x"}).status_code == 200


def test_fake_llm_without_subject_payload():
    result = json.loads(FakeLLM().chat([{"content": "分类"}, {"content": "{}"}]))
    assert result["subject_id"] is None and result["confidence"] == 0.1


def test_chapter_validation(client, subject):
    for name in ("", "  ", "\t\n"):
        assert client.post("/api/chapters", json={"subject_id": subject["id"], "name": name}).status_code == 422
    assert client.post("/api/chapters", json={"subject_id": "missing", "name": "x"}).status_code == 400


def test_subject_delete_clears_chapters_preserves_contents(client, subject, chapter):
    doc = add_document(client, chapter_id=chapter["id"])
    question = client.post("/api/mistakes", json={"question_text": "x", "chapter_id": chapter["id"]}).json()["question"]
    assert client.delete(f"/api/subjects/{subject['id']}").status_code == 200
    assert client.get("/api/chapters").json() == []
    assert client.get(f"/api/documents/{doc['id']}").json()["chapter_id"] is None
    assert client.patch(f"/api/questions/{question['id']}", json={}).json()["chapter_id"] is None


def test_legacy_chapter_migration_idempotent(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE documents (id VARCHAR(36) PRIMARY KEY, title TEXT)")
        connection.execute("CREATE TABLE questions (id VARCHAR(36) PRIMARY KEY, stem TEXT)")
        connection.execute("INSERT INTO documents VALUES ('d', 'old document')")
        connection.execute("INSERT INTO questions VALUES ('q', 'old question')")
    engine = db.make_engine(f"sqlite:///{path.as_posix()}")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
    try:
        db.init_db()
        db.init_db()
        for table in ("documents", "questions"):
            assert "chapter_id" in {col["name"] for col in inspect(engine).get_columns(table)}
            assert f"ix_{table}_chapter_id" in {index["name"] for index in inspect(engine).get_indexes(table)}
            with engine.connect() as connection:
                keys = connection.execute(text(f"PRAGMA foreign_key_list({table})")).mappings().all()
                assert any(fk["table"] == "chapters" and fk["on_delete"] == "SET NULL" for fk in keys)
        with engine.begin() as connection:
            assert connection.scalar(text("SELECT title FROM documents WHERE id='d'")) == "old document"
            assert connection.scalar(text("SELECT stem FROM questions WHERE id='q'")) == "old question"
            connection.execute(text("INSERT INTO subjects (id, user_id, name, color, icon, created_at) VALUES ('s', 'local', 'math', '#6366f1', 'x', CURRENT_TIMESTAMP)"))
            connection.execute(text("INSERT INTO chapters (id, user_id, subject_id, name, order_index, created_at) VALUES ('c', 'local', 's', 'one', 0, CURRENT_TIMESTAMP)"))
            for table in ("documents", "questions"):
                connection.execute(text(f"UPDATE {table} SET chapter_id='c'"))
            connection.execute(text("DELETE FROM chapters WHERE id='c'"))
            for table in ("documents", "questions"):
                assert connection.scalar(text(f"SELECT chapter_id FROM {table}")) is None
            assert connection.scalar(text("PRAGMA integrity_check")) == "ok"
    finally:
        engine.dispose()
