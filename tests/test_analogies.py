"""Analogy API, tenant boundaries, grounded extraction and repeatable migration."""
import json

import pytest
from sqlalchemy import inspect, select, text

from app import db
from app.config import get_settings
from app.llm import FakeLLM
from app.models import Analogy, Base, Chunk, Document, KnowledgePoint, Subject
from app.services.materials import summarize


@pytest.fixture
def library(db_session):
    subjects = [Subject(user_id=user, name=name) for user, name in (
        ("local", "结构化程序设计"), ("local", "软件工程导论"), ("other", "他人学科"))]
    db_session.add_all(subjects)
    db_session.flush()
    points = [KnowledgePoint(user_id=subject.user_id, subject_id=subject.id, name=name)
              for subject, name in zip(subjects, ("引用参数", "软件复用", "私有知识点"))]
    db_session.add_all(points)
    db_session.commit()
    return subjects, points


def add(client, subject, **values):
    return client.post("/api/analogies", json={
        "subject_id": subject.id, "concept": "引用参数", "analogy": "引用像本尊，值传递像替身。",
        **values,
    })


def document(db_session, subject, title="黄金讲解样例", content="引用像本尊，值传递像替身。", **values):
    doc = Document(user_id=subject.user_id, subject_id=subject.id, title=title,
                   source_type="text", status="ready", **values)
    db_session.add(doc)
    db_session.flush()
    if content:
        db_session.add(Chunk(user_id=subject.user_id, document_id=doc.id, ordinal=0, text=content))
    db_session.commit()
    return doc


class AnalogyFakeLLM(FakeLLM):
    def __init__(self, items=None):
        self.calls = []
        self.items = items if items is not None else [
            {"concept": "引用参数", "analogy": "引用像本尊，值传递像替身。"},
            {"concept": "循环", "analogy": "循环像逐个给同学发苹果。"},
            {"concept": " 引用参数 ", "analogy": "引用像本尊，值传递像替身。"},
        ]

    def chat(self, messages, **kwargs):
        self.calls.append(json.loads(messages[1]["content"]))
        assert kwargs["json_mode"] is True
        return json.dumps({"analogies": self.items}, ensure_ascii=False)


def test_crud_search_and_subject_filter(client, library):
    subjects, points = library
    response = add(client, subjects[0], knowledge_point_id=points[0].id, concept=" 引用参数 ")
    assert response.status_code == 200, response.text
    row = response.json()
    assert row["concept"] == "引用参数"
    assert row["source"] == "manual" and row["user_id"] == "local"
    assert row["knowledge_point_id"] == points[0].id
    assert row["created_at"].endswith("Z")
    assert client.get("/api/analogies").json() == [row]
    assert client.get("/api/analogies", params={"subject_id": subjects[0].id, "q": "本尊"}).json() == [row]
    assert client.get("/api/analogies", params={"q": "引用"}).json() == [row]
    assert client.get("/api/analogies", params={"subject_id": subjects[1].id}).json() == []
    assert client.get("/api/analogies", params={"q": "%"}).json() == []
    assert client.delete(f"/api/analogies/{row['id']}").status_code == 200
    assert client.get("/api/analogies").json() == []
    assert client.delete(f"/api/analogies/{row['id']}").status_code == 404


@pytest.mark.parametrize("values", [
    {"concept": "字" * 41}, {"analogy": "字" * 201}, {"concept": " \n "},
    {"analogy": "\t"}, {"source": "invalid"}, {"concept": None}, {"subject_id": None},
])
def test_input_validation(client, library, values):
    assert add(client, library[0][0], **values).status_code == 422


def test_limits_and_allowed_sources(client, library):
    for source in ("manual", "extracted", "golden"):
        response = add(client, library[0][0], concept="字" * 40, analogy=source + "字" * (200 - len(source)),
                       source=source)
        assert response.status_code == 200, response.text


def test_invalid_targets_and_duplicate(client, library):
    subjects, points = library
    assert add(client, subjects[0], subject_id="missing").status_code == 404
    assert add(client, subjects[0], knowledge_point_id="missing").status_code == 404
    assert add(client, subjects[0], knowledge_point_id=points[1].id).status_code == 422
    assert add(client, subjects[0]).status_code == 200
    assert add(client, subjects[0]).status_code == 409


def test_user_isolation_on_all_endpoints(client, library, monkeypatch):
    subjects, points = library
    row = add(client, subjects[0]).json()
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get("/api/analogies").json() == []
    assert client.get("/api/analogies", params={"subject_id": subjects[0].id}).json() == []
    assert client.delete(f"/api/analogies/{row['id']}").status_code == 404
    assert add(client, subjects[0]).status_code == 404
    assert add(client, subjects[2], knowledge_point_id=points[0].id).status_code == 404
    assert client.post("/api/analogies/extract", json={"subject_id": subjects[0].id}).status_code == 404
    assert client.get("/api/analogies/relevant", params={"knowledge_point_id": points[0].id}).status_code == 404
    assert add(client, subjects[2]).status_code == 200
    assert len(client.get("/api/analogies").json()) == 1


def test_extract_idempotent_and_scoped(client, db_session, library, monkeypatch):
    subjects, points = library
    selected = document(db_session, subjects[0], "C++·学情档案")
    golden = document(db_session, subjects[0], "C++·黄金讲解样例", "循环像发苹果。")
    document(db_session, subjects[0], "普通教材", "不得发送普通教材")
    document(db_session, subjects[1], "黄金讲解样例", "不得发送其他学科")
    document(db_session, subjects[2], "学情档案", "不得发送其他用户")
    # Even an inconsistent foreign-user chunk must be excluded.
    db_session.add(Chunk(user_id="other", document_id=selected.id, ordinal=1, text="私有片段"))
    db_session.commit()
    fake = AnalogyFakeLLM()
    monkeypatch.setattr(summarize, "get_llm", lambda: fake)
    for expected in (2, 0):
        response = client.post("/api/analogies/extract", json={"subject_id": subjects[0].id})
        assert response.status_code == 200, response.text
        assert len(response.json()) == expected
        assert all(row["source"] == "extracted" for row in response.json())
    assert {source["document_id"] for source in fake.calls[0]["sources"]} == {selected.id, golden.id}
    assert "私有片段" not in json.dumps(fake.calls, ensure_ascii=False)
    rows = client.get("/api/analogies").json()
    assert len(rows) == 2
    bound = next(row for row in rows if row["concept"] == "引用参数")
    assert bound["knowledge_point_id"] == points[0].id


def test_extract_deduplicates_manual_and_punctuation(client, db_session, library, monkeypatch):
    subject = library[0][0]
    document(db_session, subject)
    manual = add(client, subject).json()
    fake = AnalogyFakeLLM([{"concept": "引用 参数", "analogy": "引用像本尊, 值传递像替身!"}])
    monkeypatch.setattr(summarize, "get_llm", lambda: fake)
    assert client.post("/api/analogies/extract", json={"subject_id": subject.id}).json() == []
    assert client.get("/api/analogies").json() == [manual]


@pytest.mark.parametrize("kind", ["none", "unrelated", "empty", "no_analogy"])
def test_extract_empty(client, db_session, library, monkeypatch, kind):
    subject = library[0][0]
    if kind != "none":
        document(db_session, subject, title="普通资料" if kind == "unrelated" else "黄金讲解样例",
                 content="" if kind == "empty" else "概念的正式定义。")
    fake = AnalogyFakeLLM([])
    monkeypatch.setattr(summarize, "get_llm", lambda: fake)
    response = client.post("/api/analogies/extract", json={"subject_id": subject.id})
    assert response.status_code == 200 and response.json() == []
    assert len(fake.calls) == (1 if kind == "no_analogy" else 0)


def test_extract_covers_late_chunks_and_tagged_documents(client, db_session, library, monkeypatch):
    subject = library[0][0]
    document(db_session, subject, title="教学资料", content="开头" * 7000 + "末尾的类比：发苹果。",
             tags=["黄金讲解样例"])
    fake = AnalogyFakeLLM([])
    monkeypatch.setattr(summarize, "get_llm", lambda: fake)
    assert client.post("/api/analogies/extract", json={"subject_id": subject.id}).status_code == 200
    assert len(fake.calls) == 2
    assert "末尾的类比：发苹果。" in fake.calls[-1]["sources"][-1]["text"]


def test_extract_bad_llm_retries_without_writes(client, db_session, library, monkeypatch):
    document(db_session, library[0][0])
    fake = AnalogyFakeLLM([{"concept": "字" * 41, "analogy": "水表"}])
    monkeypatch.setattr(summarize, "get_llm", lambda: fake)
    response = client.post("/api/analogies/extract", json={"subject_id": library[0][0].id})
    assert response.status_code == 502
    assert len(fake.calls) == 2
    assert client.get("/api/analogies").json() == []


def test_relevant_binding_and_concept_match(client, library):
    subjects, points = library
    bound = add(client, subjects[0], concept="传参机制", knowledge_point_id=points[0].id).json()
    matched = add(client, subjects[0], concept="引用参数的使用", analogy="传引用就像让本尊来办事。").json()
    add(client, subjects[0], concept="循环")
    add(client, subjects[1])
    response = client.get("/api/analogies/relevant", params={"knowledge_point_id": points[0].id})
    assert response.status_code == 200, response.text
    assert {row["id"] for row in response.json()} == {bound["id"], matched["id"]}
    assert client.get("/api/analogies/relevant", params={"knowledge_point_id": points[1].id}).json() == []
    assert client.get("/api/analogies/relevant", params={"knowledge_point_id": "missing"}).status_code == 404


def test_migration_repairs_indexes_and_preserves_rows(client, db_session, library):
    row = add(client, library[0][0]).json()
    with db.engine.begin() as connection:
        connection.execute(text("DROP INDEX ix_analogies_user_subject_created"))
    for _ in range(2):
        Base.metadata.create_all(db.engine)
    indexes = {index["name"] for index in inspect(db.engine).get_indexes("analogies")}
    assert {"ix_analogies_user_subject_created", "ix_analogies_user_point_created",
            "uq_analogies_user_subject_content"} <= indexes
    assert db_session.scalar(select(Analogy.id)) == row["id"]


def test_knowledge_point_deletion_keeps_analogy(client, db_session, library):
    subjects, points = library
    row = add(client, subjects[0], knowledge_point_id=points[0].id).json()
    db_session.delete(points[0])
    db_session.commit()
    assert client.get("/api/analogies").json()[0]["knowledge_point_id"] is None
    db_session.delete(subjects[0])
    db_session.commit()
    assert db_session.get(Analogy, row["id"]) is None
