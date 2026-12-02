"""资域：有界模型辅助与保守风险校验，全部离线。"""
import json
from types import SimpleNamespace

import pytest

from app.config import get_settings
from app import db
from app.models import Chunk, Document, KnowledgePoint, KnowledgePointDocument
from sqlalchemy import select
from app.services.materials import curation_rules
from test_curation import BASE, NETWORK, ingest, rows, subject


class ModelStub:
    def __init__(self, respond):
        self.respond = respond
        self.options = []
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def with_options(self, **kwargs):
        self.options.append(kwargs)
        return self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        result = self.respond(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=result))])


def model(monkeypatch, respond):
    stub = ModelStub(respond)
    monkeypatch.setattr(get_settings(), "deepseek_api_key", "offline-fake-key")
    monkeypatch.setattr(curation_rules, "get_llm", lambda: SimpleNamespace(client=stub, model="offline"))
    return stub


def test_model_timeout_degrades_to_rules_with_no_retry(client, monkeypatch):
    def fail(kwargs):
        raise TimeoutError("模拟模型超时")

    stub = model(monkeypatch, fail)
    document = ingest(client, "  网络   笔记  ", NETWORK)
    items = rows(client, "items", document_id=document["id"])
    assert any(i["kind"] == "title_normalize" and i["status"] == "auto_applied" for i in items)
    assert any(i["kind"] == "ocr_fix" and i["status"] == "auto_applied" for i in items)
    assert len(stub.calls) == 1
    assert stub.options[0]["max_retries"] == 0
    assert 0 < stub.options[0]["timeout"] <= 10
    assert 0 < stub.calls[0]["max_tokens"] <= 1000
    summary = rows(client, "jobs", document_id=document["id"])[0]["summary"]
    assert summary["skipped"] >= 1


def test_model_knowledge_candidates_require_confirmation_and_bound_input(client, monkeypatch):
    def respond(kwargs):
        sources = json.loads(kwargs["messages"][1]["content"])
        chunk = sources[0]
        return json.dumps({"points": [{"name": f"知识点{number}", "chunk_id": chunk["chunk_id"],
                                      "quote": chunk["text"][:20]} for number in range(8)]})

    stub = model(monkeypatch, respond)
    document = ingest(client, "知识点候选", "相同内容中的知识点只能作为建议，需要核对原文证据。" * 1000)
    points = [i for i in rows(client, "items", document_id=document["id"]) if i["kind"] == "knowledge_map"]
    assert 1 <= len(points) <= 3
    assert all(i["risk"] == "high" and i["status"] == "pending" for i in points)
    assert len(stub.calls) == 1
    sources = json.loads(stub.calls[0]["messages"][1]["content"])
    assert len(sources) <= 8 and all(len(s["text"]) <= 1000 for s in sources)


def test_accept_knowledge_candidate_creates_a_real_source_link(client, monkeypatch):
    def respond(kwargs):
        source = json.loads(kwargs["messages"][1]["content"])[0]
        return json.dumps({"points": [{"name": "可靠传输", "chunk_id": source["chunk_id"], "quote": source["text"][:20]}]})

    model(monkeypatch, respond)
    course = subject(client, "网络课程")
    document = ingest(client, content="可靠传输要求发送端与接收端对消息完成确认，并根据约定重传。", subject_id=course["id"])
    item = next(i for i in rows(client, "items", document_id=document["id"]) if i["kind"] == "knowledge_map")
    with db.SessionLocal() as session:
        assert session.scalar(select(KnowledgePoint.id).where(KnowledgePoint.name == "可靠传输")) is None
    response = client.post(f"{BASE}/items/{item['id']}/accept")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "accepted"
    with db.SessionLocal() as session:
        point = session.scalar(select(KnowledgePoint).where(KnowledgePoint.name == "可靠传输"))
        assert point and point.subject_id == course["id"]
        assert session.scalar(select(KnowledgePointDocument.id).where(
            KnowledgePointDocument.document_id == document["id"], KnowledgePointDocument.knowledge_point_id == point.id))


def test_accept_knowledge_candidate_without_subject_returns_conflict_and_stays_pending(client, monkeypatch):
    def respond(kwargs):
        source = json.loads(kwargs["messages"][1]["content"])[0]
        return json.dumps({"points": [{"name": "待归属的知识点", "chunk_id": source["chunk_id"], "quote": source["text"][:20]}]})

    model(monkeypatch, respond)
    document = ingest(client, content="尚未指定学科的原文依然可以识别候选，但确认入库前必须确定学科归属。")
    item = next(i for i in rows(client, "items", document_id=document["id"]) if i["kind"] == "knowledge_map")
    response = client.post(f"{BASE}/items/{item['id']}/accept")
    assert response.status_code == 409, response.text
    assert next(i for i in rows(client, "items", document_id=document["id"]) if i["id"] == item["id"])["status"] == "pending"
    with db.SessionLocal() as session:
        assert session.scalar(select(KnowledgePoint.id).where(KnowledgePoint.name == "待归属的知识点")) is None


@pytest.mark.parametrize("invalid", ["json", "points", "chunk", "quote"])
def test_invalid_model_evidence_cannot_create_or_apply_items(client, monkeypatch, invalid):
    def respond(kwargs):
        source = json.loads(kwargs["messages"][1]["content"])[0]
        if invalid == "json":
            return "模型输出不是JSON"
        if invalid == "points":
            return json.dumps({"points": {"name": "错误对象"}})
        return json.dumps({"points": [{"name": "未经证实的知识点", "chunk_id":
                                      "foreign-document-chunk" if invalid == "chunk" else source["chunk_id"],
                                      "quote": "原文中完全没有的错误引文" if invalid == "quote" else source["text"][:20]}]})

    model(monkeypatch, respond)
    document = ingest(client, content="这是唯一允许作为模型证据的原文，需要根据原文识别知识点。")
    assert not [i for i in rows(client, "items", document_id=document["id"]) if i["kind"] == "knowledge_map"]


def test_numeric_or_formula_ocr_suspicion_is_only_a_pending_review(client):
    original = "TOP/IP 协议字段长度 = 32，网络传输公式 x = TOP + 2。"
    document = ingest(client, content=original)
    response = client.get(f"/api/documents/{document['id']}/content")
    assert response.json()["text"] == original
    items = rows(client, "items", document_id=document["id"])
    reviews = [item for item in items if item["kind"] == "other"]
    assert reviews and all(item["risk"] == "high" and item["status"] == "pending" for item in reviews)
    assert not [item for item in items if item["status"] == "auto_applied" and item["kind"] == "ocr_fix"]


def test_formula_syntax_is_reported_without_inventing_a_repair(client):
    original = "本章推导公式 $x = (a + b，原文含有未闭合的公式标记。"
    document = ingest(client, content=original)
    reviews = [i for i in rows(client, "items", document_id=document["id"]) if i["kind"] == "other"]
    assert reviews and all(i["risk"] == "high" and i["status"] == "pending" for i in reviews)
    assert client.get(f"/api/documents/{document['id']}/content").json()["text"] == original
    # A diagnostic without a safe edit cannot pretend to apply a repaired formula.
    response = client.post(f"{BASE}/items/{reviews[0]['id']}/accept")
    assert response.status_code == 409, response.text
    assert client.get(f"/api/documents/{document['id']}/content").json()["text"] == original


def test_duplicate_budget_cannot_treat_identical_prefix_as_full_content_hash(client, monkeypatch):
    from app.services.materials.curation_changes import snapshot

    monkeypatch.setattr(curation_rules, "MAX_CHUNKS", 1)
    with db.SessionLocal() as session:
        session.info["curation_suppress"] = True
        first = Document(title="资料一", source_type="text", status="ready")
        second = Document(title="资料二", source_type="text", status="ready")
        session.add_all([first, second])
        session.flush()
        session.add_all([
            Chunk(document_id=first.id, ordinal=1, text="两份文档有相同的开头和定义。"),
            Chunk(document_id=first.id, ordinal=2, text="第一份的结论为正。"),
            Chunk(document_id=second.id, ordinal=1, text="两份文档有相同的开头和定义。"),
            Chunk(document_id=second.id, ordinal=2, text="第二份的结论为负。"),
        ])
        session.commit()
        suggestions, warnings = curation_rules.analyze(session, snapshot(session, second))
    assert warnings
    assert not [item for item in suggestions if item["kind"] == "duplicate" and item["risk"] == "low"], \
        "预算截断后的相同前缀不等于整篇资料重复，不可自动标记为内容hash相同"
