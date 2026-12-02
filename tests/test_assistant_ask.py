import json
import logging

import pytest
from sqlalchemy import func, select

from app.models import KnowledgeEvidence, Subject
from app.services.agent import assistant_ask
from app.services.agent.ai_contract import ToolBudget
from test_assistant_context import assistant_data  # noqa: F401

URL = "/api/ai/assistant/ask"


class Model:
    def __init__(self, modify=None, prefix=None):
        self.calls = 0
        self.messages = []
        self.modify = modify
        self.prefix = prefix

    def chat_once(self, messages, **kwargs):
        self.calls += 1
        self.messages.append(messages.copy())
        payload = json.loads(messages[1]["content"])
        sources = payload["context"]["context_meta"]["sources"]
        source = (next(item for item in sources
                       if item["source"].startswith(self.prefix))
                  if self.prefix else sources[0])
        result = {"answer_md": "请先核对当前资料体检。", "citations": [
            {key: source[key] for key in ("source", "locator")}],
            "suggested_actions": payload["allowed_actions"][:1]}
        if self.modify:
            self.modify(result)
        return json.dumps(result, ensure_ascii=False)


def request(client, **changes):
    return client.post(URL, json={"surface": "document", "anchors": {"doc_id": "as-doc"},
                                  "question": "这份资料怎么样？", **changes})


def test_normal_and_metrics(client, assistant_data, monkeypatch, caplog):
    model = Model()
    monkeypatch.setattr(assistant_ask, "get_llm", lambda: model)
    db = assistant_data["db"]
    before = db.scalar(select(func.count()).select_from(KnowledgeEvidence))
    with caplog.at_level(logging.INFO):
        response = request(client)
    assert response.status_code == 200, response.text
    result = response.json()
    assert not result["degraded"]
    assert result["citations"] == [{"source": "document:as-doc", "locator": "",
                                     "document_id": "as-doc"}]
    assert model.calls == 1
    assert set(result) == {"answer_md", "citations", "suggested_actions", "used_tools", "degraded"}
    assert "SECRET_" not in json.dumps(model.messages)
    assert "assistant_ask" in caplog.text
    record = json.loads(next(r.message.split("assistant_ask ")[1] for r in caplog.records
                             if r.message.startswith("assistant_ask ")))
    assert record == {"surface": "document", "question_len": len("这份资料怎么样？"), "tool_calls": 0,
                      "llm_calls": 1, "cited": True, "action_clicked": None}
    assert "SECRET_" not in caplog.text
    assert db.scalar(select(func.count()).select_from(KnowledgeEvidence)) == before


def test_chunk_citation_carries_document_id(client, assistant_data, monkeypatch):
    model = Model(prefix="chunk:")
    monkeypatch.setattr(assistant_ask, "get_llm", lambda: model)
    response = client.post(URL, json={
        "surface": "course",
        "anchors": {"lesson_id": "as-lesson", "point_id": "as-point"},
        "question": "极限怎么理解？"})
    assert response.status_code == 200, response.text
    citation = response.json()["citations"][0]
    assert citation["source"].startswith("chunk:")
    assert citation["document_id"] == "as-doc"


@pytest.mark.parametrize("modify", [
    lambda r: r.update(citations=[]),
    lambda r: r.update(citations=[{"source": "document:invented", "locator": ""}]),
    lambda r: r.update(citations=[{"source": "document:as-doc", "locator": "伪造页码"}]),
    lambda r: r.update(suggested_actions=[{"kind": "open_document", "label": "查看资料体检", "target": {"doc_id": "other"}}]),
    lambda r: r.update(answer_md="点击 https://invented.example"),
])
def test_invalid_output_degrades(client, assistant_data, monkeypatch, modify):
    model = Model(modify)
    monkeypatch.setattr(assistant_ask, "get_llm", lambda: model)
    result = request(client).json()
    assert result["degraded"] and result["citations"] == []
    assert model.calls == 2
    assert "invented" not in json.dumps(result)


def test_provider_error_no_hidden_retry(client, assistant_data, monkeypatch):
    def unavailable(*args, **kwargs):
        raise RuntimeError("provider error")
    model = Model()
    monkeypatch.setattr(model, "chat_once", unavailable)
    monkeypatch.setattr(assistant_ask, "get_llm", lambda: model)
    assert request(client).json()["degraded"] is True


def test_tool_budget_no_generation(client, assistant_data, monkeypatch):
    original = ToolBudget.consume

    def capped(self):
        self.session_limit = 0
        return original(self)
    monkeypatch.setattr(ToolBudget, "consume", capped)
    model = Model()
    monkeypatch.setattr(assistant_ask, "get_llm", lambda: model)
    response = request(client, surface="course", anchors={"point_id": "as-point"})
    assert response.status_code == 200, response.text
    assert response.json()["degraded"]
    assert model.calls == 0


def test_request_budget_counts_revalidation(client, assistant_data, monkeypatch, caplog):
    model = Model()
    monkeypatch.setattr(assistant_ask, "get_llm", lambda: model)
    with caplog.at_level(logging.INFO):
        response = request(client, surface="course", anchors={"point_id": "as-point"})
    assert response.status_code == 200
    assert response.json()["used_tools"] == ["get_mastery", "get_learning_path"]
    record = json.loads(next(r.message.split("assistant_ask ")[1] for r in caplog.records
                             if r.message.startswith("assistant_ask ")))
    assert record["tool_calls"] == 4


def test_foreign_anchor_404(client, assistant_data):
    db = assistant_data["db"]
    db.add(Subject(id="foreign-sub", user_id="someone", name="私有"))
    db.commit()
    assert request(client, anchors={"doc_id": "as-doc", "subject_id": "foreign-sub"}).status_code == 404


@pytest.mark.parametrize("changes", [
    {"surface": "unknown"}, {"question": " "}, {"anchors": {"doc_id": "as-doc", "user_id": "someone"}},
    {"anchors": {"doc_id": "x" * 65}},
])
def test_schema_rejects(client, changes):
    assert request(client, **changes).status_code == 422


def test_deleted_source_inflight_degrades(client, assistant_data, monkeypatch):
    from app import db
    from app.models import Document

    def withdraw(result):
        with db.SessionLocal() as session:
            session.get(Document, "as-doc").title = "更新后的资料"
            session.commit()
    model = Model(withdraw)
    monkeypatch.setattr(assistant_ask, "get_llm", lambda: model)
    assert request(client).json()["degraded"] is True


def test_no_sources_no_provider_call(client, monkeypatch):
    from app.services.agent import assistant_context

    # 空事实用零数据快照，验证不为无来源的寒暄制造收费请求。
    monkeypatch.setattr(assistant_ask, "build_context", lambda *args: assistant_context.Builder(None, "local", "home").finish())
    model = Model()
    monkeypatch.setattr(assistant_ask, "get_llm", lambda: model)
    result = request(client, surface="home", anchors={}).json()
    assert result["degraded"] and result["citations"] == []
    assert model.calls == 0
