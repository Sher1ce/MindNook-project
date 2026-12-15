"""Offline action harness integration tests."""
import json
from datetime import timedelta

import pytest
from fastapi import HTTPException

from app.models import AgentConfirmation, ChatSession, now
from app.routers.agent import chat
from app.services.agent import action_executor, action_policy, ai_tools, research, workspace
from app.services.agent.action_verify import version
from app.services.agent.llm import ToolCall, ToolReply


@pytest.fixture
def sid(db_session):
    session = ChatSession(user_id="local", title="notes")
    db_session.add(session)
    db_session.commit()
    return session.id


def propose(db, sid):
    return action_executor.propose(db, sid, "local", "create", "workspace_write",
                                   {"path": "new.md", "content": "hello"})


def endpoint(p):
    return "/api/agent/runs/" + p["run_id"]


def approve(client, p):
    return client.post(endpoint(p) + "/confirm", json={"confirmation_id": p["confirmation_id"], "decision": "approve"})


@pytest.mark.parametrize("stream", [False, True])
def test_chat_read_patch_verify_undo(client, sid, monkeypatch, stream):
    workspace.write_file("a.md", "before\n")
    calls = []

    class Model:
        def chat_with_tools(self, messages, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                name, args = "workspace_read", {"path": "a.md"}
            else:
                data = json.loads(messages[-1]["content"])["data"]
                assert data["content"] == "before\n"
                name = "workspace_patch"
                args = dict(path="a.md", target="before", replacement="after", expected_hash=data["hash"])
            return ToolReply(calls=(ToolCall("c" + str(len(calls)), name, json.dumps(args)),))

        def chat(self, messages):
            return "notes"

    for module in (research, chat):
        monkeypatch.setattr(module, "get_llm", Model)
    path = f"/api/chat/sessions/{sid}/messages" + ("/stream" if stream else "")
    body = {"content": "请修改工作区笔记 a.md 中的 before 为 after", "web_search": "off", "client_turn_id": "note-test-123456"}
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    if stream:
        assert "event: done" in response.text, response.text
        p = next(json.loads(block.splitlines()[1][6:]) for block in response.text.split("\n\n")
                 if block.startswith("event: confirmation_required"))
    else:
        p = response.json()["confirmation_required"]
    replay = client.post(path, json=body)
    assert p["confirmation_id"] in replay.text
    assert len(calls) == 2
    assert "-before\n+after" in p["preview"]["diff"]
    assert workspace.read_file("a.md") == "before\n"
    result = approve(client, p)
    assert result.status_code == 200, result.text
    assert result.json()["verification"]["verified"]
    assert workspace.read_file("a.md") == "after\n"
    assert approve(client, p).status_code == 409
    assert p["confirmation_id"] not in client.post(path, json=body).text
    url = endpoint(p)
    assert client.get(url).json()["status"] == "completed"
    undo = {"step_id": p["step_id"]}
    assert client.post(url + "/undo", json=undo).json()["verification"]["verified"]
    assert workspace.read_file("a.md") == "before\n"
    assert client.post(url + "/undo", json=undo).status_code == 409
    events = client.get(url + "/events?after=1").json()["events"]
    assert [e["event_type"] for e in events] == ["artifact_changed", "verification_result"] * 2


@pytest.mark.parametrize("field", ["action_id", "session_id", "user_id", "args_json", "expected_version", "expires_at"])
def test_binding(client, db_session, sid, field):
    p = propose(db_session, sid)
    row = db_session.get(AgentConfirmation, p["confirmation_id"])
    value = {"args_json": {"path": "new.md", "content": "tampered"}, "expires_at": now() - timedelta(days=1)}
    setattr(row, field, value.get(field, "other"))
    db_session.commit()
    assert approve(client, p).status_code == 409
    assert not workspace.list_files()


def test_conflict_and_cancel(client, db_session, sid):
    p = propose(db_session, sid)
    workspace.write_file("new.md", "external")
    assert approve(client, p).status_code == 409
    assert client.post(endpoint(p) + "/cancel").status_code == 200
    assert approve(client, p).status_code == 409
    assert workspace.read_file("new.md") == "external"


def test_create_undo_conflict(client, db_session, sid):
    p = propose(db_session, sid)
    assert approve(client, p).json()["verification"]["actual_hash"] == version("hello")
    workspace.write_file("new.md", "modified")
    url = endpoint(p) + "/undo"
    assert client.post(url, json={"step_id": p["step_id"]}).status_code == 409
    assert workspace.read_file("new.md") == "modified"
    workspace.write_file("new.md", "hello")
    assert client.post(url, json={"step_id": p["step_id"]}).json()["verification"]["actual_hash"] == "missing"
    assert not workspace.list_files()


def test_policy_and_exam(client, db_session, sid, monkeypatch):
    with pytest.raises(HTTPException) as exc:
        action_policy.enforce(db_session, "workspace_write", restricted=True)
    assert exc.value.status_code == 403
    ai_tools.call("workspace_write", {"path": "new.md", "content": "bad"}, user_id="local")
    assert not workspace.list_files()
    p = propose(db_session, sid)
    monkeypatch.setattr(action_policy.exam_mode, "active_for", lambda db: object())
    assert approve(client, p).status_code == 409
    assert not workspace.list_files()


def test_approval_race(client, db_session, sid):
    from concurrent.futures import ThreadPoolExecutor
    p = propose(db_session, sid)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: approve(client, p), range(2)))
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert len(client.get(endpoint(p) + "/events").json()["events"]) == 3


@pytest.mark.parametrize("target,expected", [("aa", version("aaa")), ("missing", version("aaa")), ("aaa", "stale")])
def test_invalid_patch(db_session, sid, target, expected):
    workspace.write_file("a.md", "aaa")
    with pytest.raises(HTTPException) as exc:
        action_executor.propose(db_session, sid, "local", "patch", "workspace_patch",
                                dict(path="a.md", target=target, replacement="b", expected_hash=expected))
    assert exc.value.status_code == 409
    assert workspace.read_file("a.md") == "aaa"
