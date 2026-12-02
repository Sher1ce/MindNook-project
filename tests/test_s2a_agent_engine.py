import json
import time
from threading import Barrier, Event
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from openai import OpenAI

from app import db
from app.routers.agent import chat as router_chat
from app.config import Settings, get_settings
from app.llm import LLMClient, LLMError
from app.models import Question, Quiz
from app.services.agent import agent_engine, ai_tools, research
from app.services.wisdom import wisdom_router
from app.services.agent.ai_contract import STATUS_OK, result_envelope, utc_now_iso
from app.services.agent.llm import ToolCall, ToolReply
from app.services.wisdom.wisdom_policy import PolicyDecision

MESSAGES = [{"role": "system", "content": "请提供学习引导。"}, {"role": "user", "content": "应力集中"}]
DIAGNOSE = PolicyDecision("DIAGNOSE_STEP", "diagnostic_probe_step", ("neutral_single_step_probe",), 340)


def call(id_, name="search_chunks", **arguments):
    return ToolCall(id_, name, json.dumps(arguments, ensure_ascii=False))


def wrapped(*calls):
    return ToolReply(calls=calls)


def success(data):
    return result_envelope(status=STATUS_OK, data=data, as_of_utc=utc_now_iso())


def chunk(quote="应力集中发生在孔口附近。"):
    return {"doc_id": "doc", "title": "材料力学", "locator": "第 1 页", "text": quote}


def exhaust(iterator):
    stages = []
    while True:
        try:
            stages.append(next(iterator))
        except StopIteration as end:
            return end.value, stages


class ScriptedLLM:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.requests = []
        self.fallbacks = 0

    def chat_with_tools(self, messages, **kwargs):
        self.requests.append((messages, kwargs))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response(messages, **kwargs) if callable(response) else response

    def chat(self, messages):
        self.fallbacks += 1
        return "兼容回答"

    def chat_stream(self, messages):
        yield self.chat(messages)


def test_default_and_configurable_limits():
    settings = Settings(_env_file=None)
    assert (settings.agent_max_steps, settings.agent_max_tool_calls, settings.agent_deadline_seconds) == (6, 12, 45)
    assert Settings(_env_file=None, agent_max_steps=3, agent_max_tool_calls=2).agent_max_steps == 3


def test_parallel_steps_return_tool_ids_and_trim_private_context(db_session, monkeypatch):
    barrier = Barrier(2, timeout=2)

    def read(name, arguments, **kwargs):
        if arguments.get("query") in {"应力集中", "胡克定律"}:
            barrier.wait()
        return success({"items": [chunk(("应力集中\\\"换行\n" * 300)), {"answer": "SECRET"}],
                        "nested": [{"KP_ANALYSIS": "SECRET", "grading_anchors": "SECRET"}]})

    monkeypatch.setattr(ai_tools, "call", read)
    llm = ScriptedLLM(wrapped(call("one", query="应力集中"), call("two", query="胡克定律")),
                      wrapped(call("three", query="弹性")), ToolReply(chunks=("正文[1]",)))
    messages = [MESSAGES[0], {"role": "assistant", "content": "长历史" * 5000}, MESSAGES[-1]]
    callbacks = []
    result, stages = exhaust(agent_engine.run_agent(db_session, llm, messages, user_id="local",
                                                     on_stage=callbacks.append))
    assert result.chunks == ("正文[1]",)
    assert callbacks == stages
    assert [stage["stage"] for stage in stages] == ["agent_plan", "agent_tools", "agent_plan", "agent_tools", "agent_plan"]
    for transcript, _ in llm.requests:
        assert len(json.dumps(transcript, ensure_ascii=False, separators=(",", ":")).encode()) <= agent_engine.MAX_CONTEXT_BYTES
        assert "SECRET" not in str(transcript)
    transcript = llm.requests[-1][0]
    assert transcript[1]["role"] == "assistant"
    assert transcript[1]["content"].startswith("长历史") and transcript[1]["content"].endswith("…")
    assert agent_engine._size(transcript[:3]) <= agent_engine._BASE_BYTES
    assert [message["tool_call_id"] for message in transcript if message["role"] == "tool"] == ["one", "two", "three"]
    assert [message["tool_calls"][0]["id"] for message in transcript if message.get("tool_calls")] == ["one", "three"]
    assert result.citations[1]["locator"] == "第 1 页"


@pytest.mark.parametrize("limit", ["repeated_tool_call", "step_limit", "tool_limit"])
def test_loop_limits_reserve_a_tool_disabled_summary(db_session, monkeypatch, limit):
    settings = get_settings()
    if limit == "step_limit":
        monkeypatch.setattr(settings, "agent_max_steps", 1)
    if limit == "tool_limit":
        monkeypatch.setattr(settings, "agent_max_tool_calls", 1)
    calls = []
    monkeypatch.setattr(ai_tools, "call", lambda *args, **kwargs: calls.append(args) or success({"items": [chunk()]}))
    responses = [wrapped(call("one", query="应力集中"))]
    if limit == "repeated_tool_call":
        responses.append(wrapped(call("one", query="弹性")))
    llm = ScriptedLLM(*responses, ToolReply(chunks=("总结[1]",)))
    result, _ = exhaust(agent_engine.run_agent(db_session, llm, MESSAGES, user_id="local"))
    assert result.chunks == ("总结[1]",)
    assert result.degraded_reason == limit
    assert len(calls) == 1
    transcript, options = llm.requests[-1]
    assert options["allow_tools"] is False
    assert [item["tool_call_id"] for item in transcript if item["role"] == "tool"] == ["one"]
    assert [entry["tool"] for entry in result.tool_trace] == ["search_chunks"]


def test_wall_clock_deadline_falls_back_to_grounded_evidence(db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_deadline_seconds", 0.4)
    monkeypatch.setattr(ai_tools, "call", lambda *args, **kwargs: success({"items": [chunk()]}))
    release = Event()

    def stalls(*args, **kwargs):
        release.wait(3)
        return ToolReply(chunks=("太晚的输出",))

    llm = ScriptedLLM(wrapped(call("one", query="应力集中")), stalls, stalls)
    try:
        started = time.monotonic()
        result, _ = exhaust(agent_engine.run_agent(db_session, llm, MESSAGES, user_id="local"))
        elapsed = time.monotonic() - started
    finally:
        release.set()
    assert elapsed < 1.5
    assert result.degraded_reason == "deadline"
    assert "应力集中发生在孔口附近" in result.chunks[0]
    assert result.citations[1]["document_id"] == "doc"


def test_untrusted_tool_name_is_filtered_even_when_requested(db_session, monkeypatch):
    calls = []
    monkeypatch.setattr(ai_tools, "call", lambda *args, **kwargs: calls.append(args) or success({}))
    llm = ScriptedLLM(wrapped(call("bad", "reveal_answer", answer="秘密"), call("ok", query="应力集中")),
                      ToolReply(chunks=("先找受力变化点。",)))
    result, _ = exhaust(agent_engine.run_agent(db_session, llm, MESSAGES, user_id="local", decision=DIAGNOSE))
    assert result.chunks
    assert [item[0] for item in calls] == ["search_chunks"]
    transcript, kwargs = llm.requests[-1]
    assert "get_mistakes" not in {spec["function"]["name"] for spec in kwargs["tools"]}
    assert "秘密" not in str(transcript)
    denied = next(message for message in transcript if message.get("tool_call_id") == "bad")
    assert json.loads(denied["content"])["reason_code"] == "FORBIDDEN"


@pytest.fixture
def exam_start(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "exam_mode_enabled", True)
    with db.SessionLocal() as session:
        quiz = Quiz(title="考试", document_ids=[], activity_kind="summative")
        session.add(quiz)
        session.flush()
        session.add(Question(quiz_id=quiz.id, ordinal=1, type="true_false", stem="题干",
                             options=[], answer="true", explanation="内部解析", difficulty="medium"))
        session.commit()
        quiz_id = quiz.id

    def start():
        response = client.post(f"/api/quizzes/{quiz_id}/attempts/start", json={"mode": "strict", "time_limit_seconds": 60})
        assert response.status_code == 200, response.text

    return start


@pytest.mark.parametrize("when", ["before_planning", "before_dispatch", "after_dispatch"])
def test_exam_lock_rechecked_during_engine(db_session, monkeypatch, exam_start, when):
    calls = []

    def read(*args, **kwargs):
        calls.append(args)
        if when == "after_dispatch":
            exam_start()
        return success({"items": [chunk("不可返回的资料")]})

    monkeypatch.setattr(ai_tools, "call", read)
    llm = ScriptedLLM(wrapped(call("one", query="应力集中")))
    if when == "before_planning":
        exam_start()

    def stage(event):
        if when == "before_dispatch" and event["stage"] == "agent_tools":
            exam_start()

    with pytest.raises(HTTPException) as failure:
        exhaust(agent_engine.run_agent(db_session, llm, MESSAGES, user_id="local", on_stage=stage))
    assert failure.value.detail["code"] == "EXAM_ACTIVE"
    assert len(llm.requests) == (when != "before_planning")
    assert len(calls) == (when == "after_dispatch")


def chat_path(client, document_ids=()):
    response = client.post("/api/chat/sessions", json={"document_ids": list(document_ids)})
    assert response.status_code == 200, response.text
    return f"/api/chat/sessions/{response.json()['id']}/messages"


def events(response):
    assert response.status_code == 200, response.text
    return [(line[7:], json.loads(data[6:])) for block in response.text.strip().split("\n\n")
            for line, data in [block.splitlines()]]


def install_llm(monkeypatch, llm):
    monkeypatch.setattr(research, "get_llm", lambda: llm)
    monkeypatch.setattr(router_chat, "get_llm", lambda: llm)


@pytest.mark.parametrize("stream", [False, True])
def test_s1_chat_route_uses_scoped_retrieval_and_verified_citations(client, document, monkeypatch, stream):
    wrong = client.post("/api/documents/text", json={"title": "范围外", "text": "# 应力集中\n" + "应力集中如何出现。" * 60}).json()
    route = SimpleNamespace(wisdom_active=True, scope_kind="restricted", decision=DIAGNOSE, hits=[],
                            brief=SimpleNamespace(text=json.dumps({"route_and_action": {"action": "DIAGNOSE_STEP"},
                                                                     "kp_analysis": "SECRET"})),
                            reason="diagnose", stage="general", subject_id=None, diagnosis=None,
                            matched_document_ids=[document["id"]], target_node_id=None, target_subskill_id=None,
                            target_point_id=None, degraded=False, degraded_reason=None)
    monkeypatch.setattr(wisdom_router, "route_wisdom", lambda *args, **kwargs: route)
    monkeypatch.setattr(research, "issue_micro_check", lambda *args, **kwargs: None)
    monkeypatch.setattr(router_chat, "issue_micro_check", lambda *args, **kwargs: None)
    monkeypatch.setattr(get_settings(), "tavily_api_key", "unused-test-key")
    monkeypatch.setattr(research.websearch, "search_for_chat", pytest.fail)

    def final(messages, **kwargs):
        assert kwargs["stream"] is stream
        assert "禁止揭示" in messages[0]["content"]
        assert "SECRET" not in messages[0]["content"]
        replies = [json.loads(item["content"]) for item in messages if item["role"] == "tool"]
        assert replies[0]["status"] == "empty"
        items = replies[1]["data"]["items"]
        assert items and {item["doc_id"] for item in items} == {document["id"]}
        return ToolReply(chunks=(f"先观察受力变化[{items[0]['citation_index']}]", "[999]。"))

    llm = ScriptedLLM(wrapped(call("outside", query="应力集中", document_id=wrong["id"]),
                              call("inside", query="应力集中")), final)
    install_llm(monkeypatch, llm)
    path = chat_path(client, [document["id"]])
    body = {"content": "应力集中", "web_search": "fallback"}
    response = client.post(path + ("/stream" if stream else ""), json=body)
    if stream:
        emitted = events(response)
        assert any(kind == "stage" and payload.get("tools") == ["search_chunks"] for kind, payload in emitted)
        assert any(kind == "done" for kind, _ in emitted)
        assert [kind for kind, _ in emitted].index("wisdom") < [kind for kind, _ in emitted].index("delta")
    else:
        assert response.status_code == 200, response.text
    result = client.get(path).json()[-1]
    assert "[999]" not in result["content"]
    assert result["citations"][0]["document_id"] == document["id"]
    assert result["citations"][0]["locator"]
    assert llm.fallbacks == 0


@pytest.mark.parametrize("stream", [False, True])
def test_chat_falls_back_for_unsupported_provider(client, monkeypatch, stream):
    llm = ScriptedLLM(LLMError("unsupported tools"))
    install_llm(monkeypatch, llm)
    path = chat_path(client)
    response = client.post(path + ("/stream" if stream else ""), json={"content": "你好", "web_search": "off"})
    assert response.status_code == 200
    assert "兼容回答" in response.text
    assert llm.fallbacks == 1


def test_rechecks_exam_immediately_before_persisting(client, monkeypatch, exam_start):
    install_llm(monkeypatch, ScriptedLLM(ToolReply(chunks=("禁止落库的回复",))))
    path = chat_path(client)
    guard = research.guard_chat_persist

    def start_then_guard(session):
        exam_start()
        guard(session)

    monkeypatch.setattr(research, "guard_chat_persist", start_then_guard)
    response = client.post(path, json={"content": "请解释"})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "EXAM_ACTIVE"
    assert "禁止落库的回复" not in response.text
    from sqlalchemy import select
    from app.models import ChatMessage

    with db.SessionLocal() as session:
        assert session.scalars(select(ChatMessage)).all() == []


@pytest.mark.parametrize("stream", [False, True])
def test_openai_sdk_wire_format(client, db_session, stream):
    responses = []

    def provider(request):
        payload = json.loads(request.content)
        responses.append(payload)
        assert payload["thinking"] == {"type": "disabled"}
        assert payload["tools"][0]["type"] == "function"
        one = len(responses) == 1
        tool = {"id": "call_1", "type": "function", "function": {
            "name": "search_knowledge_points", "arguments": '{"query":"应力"}',
        }}
        reason = "tool_calls" if one else "stop"
        if not stream:
            message = {"role": "assistant", "content": None if one else "终稿", "tool_calls": [tool] if one else []}
            return httpx.Response(200, json={"choices": [{"index": 0, "finish_reason": reason, "message": message}]})
        first = {"tool_calls": [{**tool, "index": 0, "function": {"name": tool["function"]["name"],
                                                               "arguments": '{"query":'}}],
                 "content": "过程不输出"} if one else {"content": "终"}
        last = {"tool_calls": [{"index": 0, "function": {"arguments": '"应力"}'}}]} if one else {"content": "稿"}
        frames = [{"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
                  for delta, finish in [(first, None), (last, reason)]]
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              text="".join(f"data: {json.dumps(frame)}\n\n" for frame in frames) + "data: [DONE]\n\n")

    llm = object.__new__(LLMClient)
    llm.model = "deepseek-flash"
    with OpenAI(base_url="https://example.test", api_key="test", max_retries=0,
                http_client=httpx.Client(transport=httpx.MockTransport(provider))) as sdk:
        llm.client = sdk
        result, _ = exhaust(agent_engine.run_agent(db_session, llm, MESSAGES, user_id="local", stream=stream))
    assert "".join(result.chunks) == "终稿"
    assert len(responses) == 2
    assert responses[-1]["messages"][-1]["tool_call_id"] == "call_1"
    assert responses[-1]["messages"][-2]["tool_calls"][0]["function"]["name"] == "search_knowledge_points"
    assert "过程不输出" not in str(responses[-1])
