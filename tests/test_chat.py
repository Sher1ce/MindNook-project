import json

import pytest

from app.config import get_settings
from app.llm import LLMError


def test_chat_citations_and_session_crud(client, document):
    session = client.post("/api/chat/sessions", json={"document_ids": [document["id"]]}).json()
    identifier = session["id"]
    result = client.post(f"/api/chat/sessions/{identifier}/messages", json={"content": "什么是应力集中？"})
    assert result.status_code == 200, result.text
    assistant = result.json()["assistant_message"]
    assert assistant["content"] == "（测试模式）根据资料…[1]"
    assert assistant["citations"][0]["document_id"] == document["id"]
    assert assistant["citations"][0]["index"] == 1
    assert assistant["citations"][0]["chunk_id"]
    assert assistant["citations"][0]["page"] is None
    assert len(assistant["citations"][0]["quote"]) <= 200
    assert client.get(f"/api/chat/sessions/{identifier}").json()["message_count"] == 2
    assert len(client.get(f"/api/chat/sessions/{identifier}/messages").json()) == 2
    assert len(client.get("/api/chat/sessions").json()) == 1
    assert client.patch(f"/api/chat/sessions/{identifier}", json={"title": "复习"}).json()["title"] == "复习"
    assert client.delete(f"/api/chat/sessions/{identifier}").json() == {"ok": True, "deleted_id": identifier, "can_undo": True}
    assert client.get(f"/api/chat/sessions/{identifier}/messages").status_code == 404


def test_scope_inheritance_explicit_empty_and_override(client, document):
    second = client.post("/api/documents/text", json={"title": "其他", "text": "无关的历史资料"}).json()
    session = client.post("/api/chat/sessions", json={"document_ids": [second["id"]]}).json()
    path = f"/api/chat/sessions/{session['id']}/messages"
    assert client.post(path, json={"content": "应力集中"}).json()["assistant_message"]["citations"] == []
    for scope in ([], [document["id"]]):
        # 显式空数组表示全库检索；自动模式按“无资料范围”会走 tutor，这里锁定 material。
        result = client.post(
            path, json={"content": "应力集中", "document_ids": scope, "mode": "material"},
        ).json()
        assert result["assistant_message"]["citations"][0]["document_id"] == document["id"]


def test_invalid_citations_are_removed(client, document, monkeypatch):
    from app.routers.agent import chat as router_chat

    class Stub:
        def chat(self, *args, **kwargs):
            return "资料[1][999][1]"

    monkeypatch.setattr(router_chat, "get_llm", lambda: Stub())
    session = client.post("/api/chat/sessions", json={}).json()
    result = client.post(f"/api/chat/sessions/{session['id']}/messages", json={"content": "应力集中"}).json()
    assert result["assistant_message"]["content"] == "资料[1][1]"
    assert len(result["assistant_message"]["citations"]) == 1


def test_missing_llm_key(client, document, monkeypatch):
    monkeypatch.setenv("TESTING", "0")
    session = client.post("/api/chat/sessions", json={}).json()
    response = client.post(f"/api/chat/sessions/{session['id']}/messages", json={"content": "应力集中"})
    assert response.status_code == 503
    assert response.json() == {"detail": "未配置 DEEPSEEK_API_KEY，请在 .env 中填写后重启"}
    assert client.get(f"/api/chat/sessions/{session['id']}").json()["message_count"] == 0


@pytest.mark.parametrize("succeeds", [True, False])
def test_llm_retries(monkeypatch, succeeds):
    from types import SimpleNamespace
    from app import llm

    monkeypatch.setattr(get_settings(), "deepseek_api_key", "测试密钥")
    instance = llm.LLMClient()
    attempts, sleeps = [], []

    def create(**kwargs):
        attempts.append(kwargs)
        if not succeeds or len(attempts) < 3:
            raise RuntimeError("模拟失败")
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="成功"))])

    monkeypatch.setattr(instance.client.chat.completions, "create", create)
    monkeypatch.setattr(llm.time, "sleep", sleeps.append)
    if succeeds:
        assert instance.chat([], json_mode=True) == "成功"
    else:
        with pytest.raises(LLMError):
            instance.chat([])
    assert len(attempts) == 3 and sleeps == [1, 3]
    assert instance.client.timeout == 120 and instance.client.max_retries == 0
    instance.client.close()


def test_whitespace_only_stream_emits_error_and_does_not_save_messages(client, monkeypatch):
    from app.services.agent import research

    def blank_answer(plan):
        yield " \n\t"

    monkeypatch.setattr(research, "stream_answer", blank_answer)
    session = client.post("/api/chat/sessions", json={}).json()
    path = f"/api/chat/sessions/{session['id']}/messages"

    response = client.post(f"{path}/stream", json={"content": "请讲解导数"})
    assert response.status_code == 200, response.text
    events = response.text.strip().split("\n\n")
    delta = next(frame for frame in events if frame.startswith("event: delta"))
    assert json.loads(delta.splitlines()[1].removeprefix("data: "))["text"] == " \n\t"
    assert events[-1].splitlines()[0] == "event: error"
    error = json.loads(events[-1].splitlines()[1].removeprefix("data: "))
    assert error["detail"] == "模型返回了空内容，请重试"
    assert error["turn_id"] and error["seq"] > 0
    assert not any(event.startswith(("event: meta\n", "event: done\n")) for event in events)
    assert client.get(path).json() == []


@pytest.mark.parametrize("web_search, expected", [
    ("off", "引用[1]"),
    ("fallback", "引用[1][W1]"),
])
def test_citation_cleanup_keeps_local_and_web_indices_separate(web_search, expected):
    from app.services.agent.chat_router_helpers import strip_invalid_citations

    assert strip_invalid_citations(
        "引用[1][9][W1][W9]", {1: {}}, [{"index": 1}], web_search,
    ) == expected
