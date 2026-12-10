from contextlib import nullcontext
from threading import Event
from types import SimpleNamespace

import pytest
import test_s2a_agent_engine
from fastapi import HTTPException

from app.config import get_settings
from app.llm import LLMClient
from app.services.agent import agent_engine, ai_tools, llm as tool_llm
from test_s2a_agent_engine import (
    DIAGNOSE, MESSAGES, chat_path, chunk, events, exhaust, install_llm, success,
)

exam_start = test_s2a_agent_engine.exam_start


class Stream(nullcontext):
    def __iter__(self):
        return iter(self.enter_result)


def frame(text=None, *, calls=None, reason=None):
    return SimpleNamespace(choices=[SimpleNamespace(
        delta=SimpleNamespace(content=text, tool_calls=calls), finish_reason=reason,
    )])


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_max_steps", 1)
    monkeypatch.setattr(ai_tools, "call", lambda *args, **kwargs: success({"items": [chunk()]}))

    def build(answer, *, direct=False):
        def create(*, tool_choice, **kwargs):
            assert kwargs["stream"]
            if tool_choice == "none" or direct:
                return Stream(answer())
            call = SimpleNamespace(index=0, id="one", function=SimpleNamespace(
                name="search_chunks", arguments='{"query":"应力集中"}',
            ))
            return Stream([frame("过程文字", calls=[call], reason="tool_calls")])

        llm = object.__new__(LLMClient)
        llm.model = "test"
        llm.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        return llm

    return build


@pytest.mark.parametrize("direct", [False, True])
def test_first_delta_arrives_while_provider_waits_for_second_chunk(db_session, provider, direct):
    waiting = Event()
    release = Event()

    def answer():
        yield frame("首段")
        waiting.set()
        assert release.wait(5), "首段未能在第二段放行前到达"
        yield frame("次段[1]", reason="stop")

    result, _ = exhaust(agent_engine.run_agent(
        db_session, provider(answer, direct=direct), MESSAGES, user_id="local", stream=True,
    ))
    assert bool(result.tool_trace) is not direct
    try:
        assert next(result.chunks) == "首段"
        assert waiting.wait(2)
        assert not release.is_set()
        release.set()
        assert list(result.chunks) == ["次段[1]"]
    finally:
        release.set()
        result.chunks.close()


def test_first_turn_keeps_a_split_visualization_fence_together(db_session, provider):
    def answer():
        yield frame("引言\n`")
        yield frame("``interactive-html\n<svg/>")
        yield frame("\n```", reason="stop")

    result, _ = exhaust(agent_engine.run_agent(
        db_session, provider(answer, direct=True), MESSAGES, user_id="local", stream=True,
    ))
    assert list(result.chunks) == ["引言\n", "```interactive-html\n<svg/>\n```"]


@pytest.mark.parametrize("partial", [False, True])
def test_expired_provider_event_is_rejected(monkeypatch, partial):
    clock = iter([0, 0, 2] if partial else [0, 2])
    monkeypatch.setattr(tool_llm, "monotonic", lambda: next(clock))
    frames = [frame("首段")] if partial else []
    llm = SimpleNamespace(model="test")

    def create(**kwargs):
        return Stream([*frames, frame("超时内容", reason="stop")])

    llm.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    received = []
    with pytest.raises(TimeoutError):
        tool_llm.chat_with_tools(llm, [], tools=[], timeout=1, stream=True, allow_tools=False,
                                 on_delta=received.append)
    assert received == (["首段"] if partial else [])


@pytest.mark.parametrize("when", ["before_stream", "between_chunks"])
def test_exam_lock_blocks_new_deltas(db_session, provider, exam_start, when):
    def answer():
        yield frame("首段")
        yield frame("锁考后正文", reason="stop")

    result, _ = exhaust(agent_engine.run_agent(
        db_session, provider(answer), MESSAGES, user_id="local", stream=True,
    ))
    if when == "between_chunks":
        assert next(result.chunks) == "首段"
    exam_start()
    with pytest.raises(HTTPException) as error:
        next(result.chunks)
    assert error.value.detail["code"] == "EXAM_ACTIVE"


def test_restricted_answer_keeps_buffered_path(db_session, provider):
    def answer():
        yield frame("先观察题设。", reason="stop")

    result, _ = exhaust(agent_engine.run_agent(
        db_session, provider(answer), MESSAGES, user_id="local", stream=True, decision=DIAGNOSE,
    ))
    assert result.chunks == ("先观察题设。",)


@pytest.mark.parametrize("outcome", ["complete", "before_first", "after_first"])
def test_sse_final_stream_validates_citations_and_only_persists_completed_answers(
    client, document, provider, monkeypatch, outcome,
):
    def answer():
        if outcome == "before_first":
            raise TimeoutError
        yield frame("首段[9")
        if outcome == "after_first":
            raise TimeoutError
        yield frame("99][2]", reason="stop")

    install_llm(monkeypatch, provider(answer))
    path = chat_path(client, [document["id"]])
    result = events(client.post(path + "/stream", json={
        "content": "请检索应力集中相关资料", "document_ids": [document["id"]],
    }))
    text = "".join(payload["text"] for kind, payload in result if kind == "delta")
    assert "[999]" not in text and "过程文字" not in text
    if outcome == "after_first":
        assert text == "首段"
        assert result[-1][0] == "error"
        assert client.get(path).json() == []
    else:
        assert result[-1][0] == "done"
        if outcome == "complete":
            assert text == "首段[2]"
        else:
            assert "应力集中发生在孔口附近。" in text
        assert client.get(path).json()[-1]["content"] == text
