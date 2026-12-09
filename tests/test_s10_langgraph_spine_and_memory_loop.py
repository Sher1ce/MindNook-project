"""S10 coverage at the model context, worker dispatch, and public SSE boundaries."""

import json
from datetime import timedelta
from threading import Barrier
from time import monotonic

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from test_s2a_agent_engine import (
    DIAGNOSE, MESSAGES, ScriptedLLM, call, chat_path, events, exhaust, install_llm, success, wrapped,
)

from app.models import KnowledgeEvidence, now
from app.models.memory_models import LearnerMemory
from app.services.agent import agent_engine
from app.services.agent.harness_graph import HarnessToolCall, run_harness
from app.services.agent.llm import ToolReply
from app.services.knowledge import memory_bank, memory_self_manage


def _agent(db, question, *, decision=None, config=None):
    llm = ScriptedLLM(ToolReply(chunks=("我们先看定义。",)))
    messages = [MESSAGES[0], {"role": "user", "content": question}]
    result, stages = exhaust(agent_engine.run_agent(
        db, llm, messages, user_id="local", question=question, decision=decision, harness_config=config,
    ))
    assert result.chunks == ("我们先看定义。",)
    assert [stage["stage"] for stage in stages] == ["agent_plan"]
    return llm.requests[0][0][0]["content"]


def _seed(db):
    rows = [
        LearnerMemory(user_id="local", tier="core", title="极限薄弱", summary="容易混淆左右极限",
                      created_at=now() - timedelta(days=12)),
        LearnerMemory(user_id="local", tier="core", title="讲解顺序偏好", summary="先看例题再推导"),
        LearnerMemory(user_id="local", tier="core", title="旧偏好", summary="过期内容", status="superseded"),
        LearnerMemory(user_id="other", tier="core", title="他人偏好", summary="其他用户内容"),
    ]
    db.add_all(rows)
    db.commit()
    return rows[0].id


def test_memory_wakes_before_context_and_respects_explicit_notes_and_guard(db_session, monkeypatch):
    weak_id = _seed(db_session)
    prompt = _agent(db_session, "请回顾极限的定义")
    assert all(word in prompt for word in ("容易混淆左右极限", "先看例题再推导", f"memory:{weak_id}"))
    assert "其他用户内容" not in prompt and "过期内容" not in prompt

    def unexpected(*args):
        pytest.fail("wakeup queried with explicit notes or a restricted decision")

    monkeypatch.setattr(memory_bank, "wakeup_harness_notes", unexpected)
    assert "极限薄弱" not in _agent(db_session, "请回顾极限的定义", config={"harness_notes": []})
    explicit = {"source_ref": "memory:manual", "summary": "仅用泰勒公式"}
    assert "仅用泰勒公式" not in _agent(db_session, "请回顾极限的定义", decision=DIAGNOSE,
                                      config={"harness_notes": [explicit]})
    assert "极限薄弱" not in _agent(db_session, "请回顾极限的定义", decision=DIAGNOSE)


def test_wakeup_bounds_and_read_failure(db_session, monkeypatch):
    db_session.add_all([
        LearnerMemory(user_id="local", tier="core", title=f"偏好 {index}", summary='"偏好说明' * 50)
        for index in range(6)
    ])
    db_session.commit()
    notes = memory_bank.wakeup_harness_notes(sessionmaker(bind=db_session.get_bind()), "local")
    assert len(notes) == 4 and len(json.dumps(notes, ensure_ascii=False, separators=(",", ":"))) <= 400

    def unavailable(*args):
        raise RuntimeError("memory lookup failed")

    monkeypatch.setattr(memory_bank, "wakeup_candidates", unavailable)
    assert "学情记忆是待参考数据" not in _agent(db_session, "请回顾极限的定义")


def test_memory_curator_is_sent_with_material_worker_in_mixed_read_batch():
    barrier = Barrier(2, timeout=4)

    def read(value):
        barrier.wait()
        return success(value), 1.0

    state = run_harness({
        "calls": [
            HarnessToolCall(0, "query_learner_memory", lambda: read("memory")),
            HarnessToolCall(1, "get_mastery", lambda: (success("mastery"), 1.0)),
            HarnessToolCall(2, "list_documents", lambda: read("documents")),
        ],
        "deadline": monotonic() + 6, "results": [{}, {}, {}], "durations": [0.0] * 3,
    })
    assert [result["data"] for result in state["results"]] == ["memory", "mastery", "documents"]
    assert [event["subagent_id"] for event in state["events"] if event["node"] == "subagent"] == [
        "memory_curator", "material_reader",
    ]


def test_batch_passes_role_events_to_stage_callback(db_session, monkeypatch):
    def read(name, *args, **kwargs):
        return success({"items": []})

    monkeypatch.setattr(agent_engine.ai_tools, "call", read)
    llm = ScriptedLLM(wrapped(call("mem", "query_learner_memory"), call("docs", "list_documents")),
                      ToolReply(chunks=("已核对。",)))
    observed = []
    _, yielded = exhaust(agent_engine.run_agent(db_session, llm, MESSAGES, user_id="local", on_stage=observed.append))
    assert yielded == observed
    roles = [event for event in observed if event["stage"] == "agent_subagent"]
    assert [(role["subagent_id"], role["node"], role["status"]) for role in roles] == [
        ("memory_curator", "subagent", "ok"), ("material_reader", "subagent", "ok"),
    ]
    assert roles[0]["summary"] == "记忆顾问" and roles[0]["duration_ms"] >= 0


def test_public_sse_emits_real_tool_worker_stages_before_answer_and_omits_them_for_greeting(client, monkeypatch):
    def answer(messages, **kwargs):
        tool_messages = [json.loads(msg["content"]) for msg in messages if msg["role"] == "tool"]
        assert len(tool_messages) == 2
        assert all(msg["status"] in {"ok", "empty"} for msg in tool_messages)
        return ToolReply(chunks=("已经核对。",))

    llm = ScriptedLLM(wrapped(call("mem", "query_learner_memory"), call("docs", "list_documents")), answer)
    install_llm(monkeypatch, llm)
    path = chat_path(client) + "/stream"
    response = client.post(path, json={"content": "检索我的学习记忆并列出已有资料", "web_search": "off"})
    wire = list(events(response))
    assert response.status_code == 200 and any(kind == "done" for kind, _ in wire), response.text
    live = [(i, payload) for i, (kind, payload) in enumerate(wire)
            if kind == "stage" and payload["stage"] == "agent_subagent"]
    assert [payload["subagent"] for _, payload in live] == ["memory_curator", "material_reader"]
    assert max(i for i, _ in live) < next(i for i, (kind, _) in enumerate(wire) if kind == "delta")
    assert all(payload["status"] == "done" and "graph_status" in payload for _, payload in live)

    greeting = client.post(path, json={"content": "你好", "web_search": "off"})
    assert any(kind == "done" for kind, _ in events(greeting)), greeting.text
    assert all("subagent_id" not in payload for kind, payload in events(greeting) if kind == "stage")


def test_post_turn_reconciles_signals_and_skips_restricted_turns(db_session, monkeypatch):
    actions = []
    decide = memory_self_manage.decide_memory_action

    def track(candidate, existing):
        decision = decide(candidate, existing)
        actions.append(decision.action)
        return decision

    monkeypatch.setattr("app.services.knowledge.memory_lifecycle.decide_memory_action", track)
    _agent(db_session, "我总是搞混左右极限，需要再看看定义")
    _agent(db_session, "我总是搞混左右极限，需要再看看定义")
    _agent(db_session, "我总是搞混左右极限，尤其是分段函数")
    _agent(db_session, "以后请先举例再讲定义")
    _agent(db_session, "以后请先讲定义再举例")
    _agent(db_session, "我总是不会算隐函数求导", decision=DIAGNOSE)
    assert actions == ["ADD", "NOOP", "MERGE", "ADD", "UPDATE"]
    memories = list(db_session.scalars(select(LearnerMemory)))
    assert len(memories) == 2 and any("分段函数" in row.summary and "看看定义" in row.summary for row in memories)
    assert any(row.summary == "以后请先讲定义再举例" for row in memories)
    assert db_session.scalar(select(KnowledgeEvidence.id)) is None


def test_post_turn_write_failure_rolls_back_without_interrupting_reply(db_session, monkeypatch):
    create = memory_bank.create_memory

    def fail_after_flush(*args, **kwargs):
        create(*args, **kwargs)
        raise RuntimeError("memory write failed after flush")

    monkeypatch.setattr(memory_bank, "create_memory", fail_after_flush)
    _agent(db_session, "我总是不会算隐函数求导")
    assert db_session.scalar(select(LearnerMemory.id)) is None


def test_short_direct_stream_consolidates_after_chat_commit(client, db_session, monkeypatch):
    llm = ScriptedLLM()
    install_llm(monkeypatch, llm)
    path = chat_path(client) + "/stream"
    question = "以后请先举例再讲定义"
    response = client.post(path, json={"content": question, "web_search": "off"})
    assert any(kind == "done" for kind, _ in events(response)), response.text
    assert not llm.requests and db_session.scalar(select(LearnerMemory.summary)) == question
