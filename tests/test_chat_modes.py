"""T31 双模式后端测试：auto 判定、tutor 结构、material 原文话术与 mode_used。"""
import json

import pytest

from app import router_chat
from app.config import get_settings
from app.services import prompts, research, websearch

TUTOR_HEADINGS = (
    "## 审题", "## 思路", "## 分步解答", "## 答案", "## 易错点", "## 涉及知识点",
)
TUTOR_ANSWER = """## 审题
求函数 $f(x)=x^2$ 在 $x=1$ 处的导数。

## 思路
利用幂函数的求导公式，再代入 $x=1$。

## 分步解答
1. 由 $f'(x)=2x$。
2. 代入 $x=1$，得 $f'(1)=2$。

## 答案
$f'(1)=2$。[通用]

## 易错点
求导时不要漏掉系数 2。

## 涉及知识点
- 导数定义
- 幂函数求导
"""
MATERIAL_ANSWER = "应力集中是局部应力增大的现象[1]。"


class ChatStub:
    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append(messages)
        return self.answer

    def chat_stream(self, messages, **kwargs):
        self.calls.append(messages)
        for index in range(0, len(self.answer), 5):
            yield self.answer[index:index + 5]


class SearchStub:
    def __init__(self):
        self.calls = []
        self.results = []

    def __call__(self, query, max_results=5, timeout=8.0):
        self.calls.append({"query": query, "max_results": max_results, "timeout": timeout})
        return [dict(item) for item in self.results]


class FetchStub:
    def __init__(self):
        self.calls = []

    def __call__(self, url, timeout=8.0):
        self.calls.append(url)
        return {
            "url": url, "title": "网页标题", "text": "网页正文讲的是解题方法与步骤，可用于参考。",
            "fetched_at": "2026-11-08T00:00:00+00:00",
        }


def parse_events(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    events = []
    for block in response.text.split("\n\n"):
        if not block.strip():
            continue
        name, payload = None, []
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[len("event: "):]
            elif line.startswith("data: "):
                payload.append(line[len("data: "):])
        assert name is not None
        events.append((name, json.loads("\n".join(payload))))
    return events


def deltas(events):
    return "".join(data["text"] for name, data in events if name == "delta")


def single(events, name):
    values = [data for event, data in events if event == name]
    assert len(values) == 1, (name, values)
    return values[0]


@pytest.fixture
def stream_path(client):
    response = client.post("/api/chat/sessions", json={})
    assert response.status_code == 200, response.text
    return f"/api/chat/sessions/{response.json()['id']}/messages/stream"


@pytest.fixture
def messages_path(stream_path):
    return stream_path.removesuffix("/stream")


@pytest.fixture
def stream_llm(monkeypatch):
    def install(answer):
        stub = ChatStub(answer)
        monkeypatch.setattr(research, "get_llm", lambda: stub)
        return stub
    return install


@pytest.fixture
def chat_llm(monkeypatch):
    def install(answer):
        stub = ChatStub(answer)
        monkeypatch.setattr(router_chat, "get_llm", lambda: stub)
        return stub
    return install


# ---------- auto 判定 ----------

@pytest.mark.parametrize("requested,documents,expected", [
    ("auto", ["doc-1"], "material"),
    ("auto", [], "tutor"),
    ("auto", None, "tutor"),
    ("material", [], "material"),
    ("material", ["doc-1"], "material"),
    ("tutor", [], "tutor"),
    ("tutor", ["doc-1"], "tutor"),
])
def test_resolve_mode(requested, documents, expected):
    assert research.resolve_mode(requested, documents) == expected


def test_stream_auto_with_documents_uses_material(client, document, stream_path, stream_llm):
    stub = stream_llm(MATERIAL_ANSWER)
    events = parse_events(client.post(stream_path, json={
        "content": "应力集中是什么？", "document_ids": [document["id"]], "web_search": "off",
    }))
    meta = single(events, "meta")

    assert meta["mode_used"] == "material"
    assert deltas(events) == MATERIAL_ANSWER
    assert single(events, "citations")["citations"][0]["document_id"] == document["id"]

    system = stub.calls[0][0]["content"]
    assert system.startswith(prompts.MATERIAL_SYSTEM)
    assert "\n资料上下文：\n[1] " in system
    for heading in TUTOR_HEADINGS:
        assert heading not in system


def test_stream_auto_without_documents_uses_tutor(client, stream_path, stream_llm):
    stub = stream_llm(TUTOR_ANSWER)
    events = parse_events(client.post(stream_path, json={
        "content": "求 x^2 在 x=1 处的导数", "web_search": "off",
    }))
    meta = single(events, "meta")

    assert meta["mode_used"] == "tutor"
    assert deltas(events) == TUTOR_ANSWER

    system = stub.calls[0][0]["content"]
    assert system.startswith(prompts.TUTOR_SYSTEM)
    assert prompts.TUTOR_NO_CONTEXT in system
    for heading in TUTOR_HEADINGS:
        assert heading in system
        assert heading in TUTOR_ANSWER
    assert "资料中未找到" not in system
    assert "资料中没有" not in system
    assert "[通用]" in system and "[W1]" in system


@pytest.mark.parametrize("requested,use_document", [("material", False), ("tutor", True)])
def test_stream_explicit_mode_overrides_auto(
    client, document, stream_path, stream_llm, requested, use_document,
):
    stream_llm(TUTOR_ANSWER if requested == "tutor" else MATERIAL_ANSWER)
    body = {"content": "应力集中是什么？", "web_search": "off", "mode": requested}
    if use_document:
        body["document_ids"] = [document["id"]]
    meta = single(parse_events(client.post(stream_path, json=body)), "meta")
    assert meta["mode_used"] == requested


def test_auto_uses_inherited_session_documents(client, document, stream_llm):
    session = client.post("/api/chat/sessions", json={"document_ids": [document["id"]]}).json()
    stream_llm(MATERIAL_ANSWER)
    path = f"/api/chat/sessions/{session['id']}/messages/stream"
    meta = single(parse_events(client.post(path, json={
        "content": "应力集中是什么？", "web_search": "off",
    })), "meta")
    assert meta["mode_used"] == "material"


# ---------- tutor 仍走研究助理联网编排 ----------

def test_tutor_mode_still_researches_web(client, document, stream_path, stream_llm, monkeypatch):
    monkeypatch.setattr(get_settings(), "tavily_api_key", "test-key")
    search, fetch = SearchStub(), FetchStub()
    search.results = [{
        "title": "求导方法", "url": "https://example.com/derivative",
        "snippet": "幂函数求导方法", "score": 0.9,
    }]
    monkeypatch.setattr(websearch, "search_for_chat", search)
    monkeypatch.setattr(websearch, "fetch_page", fetch)
    monkeypatch.setattr(research, "rewrite_queries", lambda question, llm=None: ["求导方法"])

    answer = TUTOR_ANSWER.replace("利用幂函数的求导公式，再代入 $x=1$。",
                                  "网页给出了求导方法[W1]，再代入 $x=1$。[通用]")
    stub = stream_llm(answer)
    events = parse_events(client.post(stream_path, json={
        "content": "资料外的求导题", "document_ids": [document["id"]], "mode": "tutor",
    }))
    meta = single(events, "meta")

    assert meta["mode_used"] == "tutor"
    assert meta["web_search_used"] is True
    assert len(search.calls) == 1 and fetch.calls
    assert [item["index"] for item in single(events, "citations")["web_citations"]] == [1]
    assert deltas(events) == answer

    system = stub.calls[0][0]["content"]
    assert system.startswith(prompts.TUTOR_SYSTEM)
    assert prompts.TUTOR_WEB in system
    for heading in TUTOR_HEADINGS:
        assert heading in system


# ---------- 非流式 ----------

def test_non_stream_auto_with_documents_uses_material(client, document, messages_path, chat_llm):
    stub = chat_llm(MATERIAL_ANSWER)
    result = client.post(messages_path, json={
        "content": "应力集中是什么？", "document_ids": [document["id"]],
    }).json()

    assert result["mode_used"] == "material"
    assert result["assistant_message"]["content"] == MATERIAL_ANSWER
    assert result["assistant_message"]["citations"][0]["index"] == 1
    system = stub.calls[0][0]["content"]
    assert system.startswith(prompts.MATERIAL_SYSTEM)
    assert "## 审题" not in system


def test_non_stream_auto_without_documents_uses_tutor(client, messages_path, chat_llm):
    stub = chat_llm(TUTOR_ANSWER)
    result = client.post(messages_path, json={"content": "求 x^2 在 x=1 处的导数"}).json()

    assert result["mode_used"] == "tutor"
    assert result["assistant_message"]["content"] == TUTOR_ANSWER
    system = stub.calls[0][0]["content"]
    assert system.startswith(prompts.TUTOR_SYSTEM)
    for heading in TUTOR_HEADINGS:
        assert heading in system


def test_legacy_non_stream_request_without_mode_keeps_material_prompt(
    client, document, messages_path, chat_llm,
):
    stub = chat_llm("旧回答[1]")
    body = {"content": "应力集中是什么？", "document_ids": [document["id"]]}
    assert "mode" not in body
    result = client.post(messages_path, json=body).json()

    assert result["mode_used"] == "material"
    assert result["assistant_message"]["content"] == "旧回答[1]"
    assert result["assistant_message"]["citations"][0]["index"] == 1
    system = stub.calls[0][0]["content"]
    # 旧请求（无 mode 字段、带资料）与双模式前的 material 提示词逐字一致。
    assert system.startswith(prompts.CHAT + "\n资料上下文：\n[1] ")


def test_non_stream_rejects_invalid_mode(client, messages_path):
    response = client.post(messages_path, json={"content": "问题", "mode": "weird"})
    assert response.status_code == 422
    assert client.get(messages_path).json() == []


# ---------- 提示词隔离 ----------

def test_material_prompt_never_uses_tutor_structure_or_refusal_conflict():
    for heading in TUTOR_HEADINGS:
        assert heading not in prompts.MATERIAL_SYSTEM
    assert "资料中未找到" in prompts.MATERIAL_SYSTEM
    assert "[1][2]" in prompts.MATERIAL_SYSTEM
    assert "[通用知识]" in prompts.MATERIAL_SYSTEM

    assert "资料中未找到" not in prompts.TUTOR_SYSTEM
    assert "资料中没有" not in prompts.TUTOR_SYSTEM
    assert "[通用]" in prompts.TUTOR_SYSTEM
    assert "[W1]" in prompts.TUTOR_SYSTEM
    positions = [prompts.TUTOR_SYSTEM.index(heading) for heading in TUTOR_HEADINGS]
    assert positions == sorted(positions)
