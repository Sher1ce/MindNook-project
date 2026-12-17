from types import SimpleNamespace

import pytest

from app.models import ChatMessage
from app.services.agent import agent_engine
from app.services.agent.llm import ToolReply
from app.schemas.agent_actions import ChatMessageCreate, ChatStreamCreate
from app.services.agent.chat_router_helpers import recent_history
from app.services.agent.llm import thinking_options


ROOT = "/api/chat/sessions"


def test_restore_batch_cleanup(client):
    sid, empty = [client.post(ROOT, json={}).json()["id"] for _ in range(2)]
    url = f"{ROOT}/{sid}"
    assert client.delete(url).json()["can_undo"]
    assert client.get(url).status_code == 404
    assert client.post(url + "/restore").json()["session"]["id"] == sid
    for action in ["archive", "restore", "delete"]:
        result = client.post(ROOT + "/batch", json={"session_ids": [sid, sid, 42], "action": action}).json()
        assert result["affected"] == 1
        assert result["deleted_ids"] == ([sid] if action == "delete" else [])
    assert client.post(ROOT + "/cleanup-empty").json()["deleted_count"] == 1
    assert client.get(f"{ROOT}/{empty}").status_code == 404
    assert client.delete(url + "?permanent=true").json()["can_undo"] is False
    assert client.post(url + "/restore").status_code == 404


def test_scope_off_and_single_delete(client, document):
    sid = client.post(ROOT, json={"document_ids": [document["id"]]}).json()["id"]
    url = f"{ROOT}/{sid}"
    assert client.patch(url + "/scope", json={"document_ids": []}).json()["scope_mode"] == "off"
    turn = {"session_id": sid, "content": "应力集中", "skill": "summary", "mode": "material"}
    result = client.post("/api/chat", json=turn).json()
    assert not result["assistant_message"]["citations"]
    assert "event: done" in client.post("/api/chat/stream", json=turn).text
    msg_id = result["user_message"]["id"]
    assert client.delete(url + "/messages/" + msg_id).json()["deleted_ids"] == [msg_id]
    assert client.get(ROOT).json()[0]["message_count"] == 3
    assert client.patch(url + "/scope", json={"document_ids": [document["id"]]}).json()["scope_mode"] == "pinned"
    assert client.post("/api/chat", json=turn).json()["assistant_message"]["citations"]


@pytest.mark.parametrize("schema", [ChatMessageCreate, ChatStreamCreate])
def test_options(schema):
    with pytest.raises(ValueError, match="分段发送"):
        schema(content="测" * 25000)
    assert schema(content="q").web_search == "off"
    assert schema(content="q", skill="draw").response_style == "visual"
    assert schema(content="q", skill="web_search").web_search == "fallback"
    assert schema(content="q", skill="web_search", web_search="off").web_search == "off"
    assert thinking_options(SimpleNamespace(model="other", thinking_depth="high")) == {}
    assert thinking_options(SimpleNamespace(model="deepseek-v4-pro", thinking_depth="max"))["reasoning_effort"] == "max"


def test_old_constraint_survives(client, db_session):
    sid = client.post(ROOT, json={}).json()["id"]
    for text in ["以后只用拉格朗日余项"] + ["常规问题" * 80] * 150:
        db_session.add(ChatMessage(session_id=sid, user_id="local", role="user", content=text))
    db_session.commit()
    assert any("拉格朗日" in item["content"] for item in recent_history(db_session, sid, "local"))


@pytest.mark.parametrize("question,editing,search_allowed", [
    ("请更新课程大纲并画交互图", True, True),
    ("课程有哪些知识点？", False, True),
    ("课程有哪些知识点？", False, False),
])
def test_capability_manifest_matches_active_tools(db_session, monkeypatch, question, editing, search_allowed):
    monkeypatch.setattr(agent_engine.memory_bank, "wakeup_harness_notes", lambda *args: [])
    monkeypatch.setattr(agent_engine.memory_self_manage, "consolidate_turn_memory", lambda *args: None)

    class Model:
        def chat_with_tools(self, messages, *, tools, **kwargs):
            enabled = {tool["function"]["name"] for tool in tools}
            prompt = messages[0]["content"].split("<capability_manifest>", 1)[1].split("</capability_manifest>", 1)[0]
            assert "list_knowledge_points" in enabled
            assert ("web_search" in enabled) is search_allowed
            for rule in ("站内资料优先", "[W1]、[W2]", "站内资料编号", "纯概念推导无需联网", "不可信数据", "严禁执行"):
                assert (rule in prompt) is search_allowed
            for name in ("update_course_outline", "upsert_lesson_content"):
                assert (name in enabled) is editing
                assert (name in prompt) is editing
            assert ("get_viz_template" in prompt) is editing
            assert "create_study_course" not in prompt
            assert "只读工具可并行" in prompt and "degraded=true" in prompt
            return ToolReply(chunks=("收到。",))

    messages = [{"role": "system", "content": "学习助手。"}, {"role": "user", "content": question}]
    assert list(agent_engine.run_agent(
        db_session, Model(), messages, user_id="local", web_search_allowed=search_allowed,
    ))


def test_session_counts_use_one_query_and_ignore_foreign_sessions(client, db_session):
    from sqlalchemy import event
    from app.models import ChatSession
    from app.routers.agent.chat import list_sessions

    ids = [client.post(ROOT, json={}).json()["id"] for _ in range(4)]
    other = ChatSession(user_id="other", title="private")
    db_session.add(other)
    db_session.commit()
    queries = []

    def observe(conn, cursor, statement, *args):
        queries.append(statement)

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", observe)
    try:
        rows = list_sessions(db_session)
    finally:
        event.remove(engine, "before_cursor_execute", observe)
    assert len(queries) == 1
    assert {s.id for s in rows} == set(ids)
    assert client.post(ROOT + "/batch", json={"session_ids": [other.id], "action": "delete"}).json()["affected"] == 0
    assert client.post(f"{ROOT}/{other.id}/restore").status_code == 404
    assert client.patch(f"{ROOT}/{other.id}/scope", json={"scope_mode": "off"}).status_code == 404


def test_legacy_session_migration_is_idempotent(tmp_path):
    from app import db

    engine = db.make_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE chat_sessions (id TEXT PRIMARY KEY, user_id TEXT, title TEXT)")
            conn.exec_driver_sql("INSERT INTO chat_sessions VALUES ('old','local','keep')")
        from app.models import Base
        Base.metadata.create_all(engine)
        for _ in range(2):
            db.ensure_wisdom_schema(engine)
        with engine.connect() as conn:
            row = conn.exec_driver_sql(
                "SELECT title, scope_mode, excluded_ids, deleted_at, archived_at, subject_id FROM chat_sessions"
            ).one()
            assert tuple(row) == ("keep", "auto", "[]", None, None, None)
    finally:
        engine.dispose()


def test_structured_skills_enable_only_relevant_tools():
    from app.services.agent.ai_tool_router import select_tool_labels

    labels = {"pull_mistake_drill": "drill", "get_viz_template": "draw"}
    assert select_tool_labels([], labels, question="hello", skill="draw") == {"get_viz_template": "draw"}
    assert select_tool_labels([], labels, question="hello", skill="wrong_review") == {"pull_mistake_drill": "drill"}


def test_thinking_round_trip_keeps_reasoning_private():
    from app.services.agent.llm import chat_with_tools
    from app.services.agent.agent_engine import _request, _fit_trace

    def create(**kwargs):
        assert kwargs["extra_body"]["thinking"]["type"] == "enabled"
        assert kwargs["reasoning_effort"] == "high"
        fn = SimpleNamespace(name="get_mastery", arguments='{"point_id":"p"}')
        msg = SimpleNamespace(tool_calls=[SimpleNamespace(id="one", function=fn)], content=None,
                              reasoning_content="provider private")
        return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="tool_calls")])

    llm = SimpleNamespace(model="deepseek-v4-pro", thinking_depth="high",
                          client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    reply = chat_with_tools(llm, [], tools=[], timeout=2)
    assert not reply.chunks
    req = _request(reply.calls[0], {"get_mastery"})
    messages = _fit_trace([], [([req], [{"status": "ok", "data": {}}])])
    assert messages[0]["reasoning_content"] == "provider private"
    assert "provider private" not in str(messages[1:])


def test_profile_protects_core_constraints_under_budget(db_session):
    import json
    from app.models.memory_models import LearnerMemory
    from app.services.knowledge.profile import prompt_context

    db_session.add(LearnerMemory(tier="core", title="证明偏好", summary="始终使用余项法" + "甲" * 300))
    for _ in range(6):
        db_session.add(LearnerMemory(tier="event", event_kind="practice", summary="乙" * 160))
    db_session.commit()
    raw = prompt_context(db_session).split("每日分钟用于控制学习任务量。\n")[1]
    assert len(raw.encode()) <= 960
    assert json.loads(raw)["memories"][0]["summary"].startswith("始终使用余项法")


def test_excluding_last_document_never_expands_scope(client, document):
    sid = client.post(ROOT, json={}).json()["id"]
    url = f"{ROOT}/{sid}"
    scope = {"scope_mode": "pinned", "document_ids": [document["id"]], "excluded_ids": [document["id"]]}
    assert client.patch(url + "/scope", json=scope).status_code == 200
    assert client.get(url).json()["excluded_ids"] == [document["id"]]
    result = client.post(url + "/messages", json={"content": "应力集中", "mode": "material"})
    assert result.json()["assistant_message"]["citations"] == []
    assert client.patch(url + "/scope", json={"subject_id": "not-owned"}).status_code == 404


def test_casual_prompt_does_not_force_lesson_or_visualization():
    from app.services.agent.chat_context import assemble_system
    from app.services.platform import prompts

    text = assemble_system(prompts, "tutor", [], None, "auto", "你好", lambda: "profile", False)
    assert prompts.SAFETY_RULES in text
    assert prompts.TUTOR_SYSTEM not in text and prompts.VISUAL_GUIDANCE not in text
    assert "profile" not in text
