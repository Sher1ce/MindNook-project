"""Sequential approvals through the HTTP and chat boundaries."""
import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import AgentConfirmation, ChatSession, ChatCardDraft, now
from app.routers.agent import chat
from app.services.agent import action_executor, action_policy, action_store, research, workspace
from app.services.agent.llm import ToolCall, ToolReply

DRAFT = "save_note_or_card_draft"
CARD = dict(kind="card", title="test", content="front", back="answer")


@pytest.fixture
def sid(db_session):
    row = ChatSession(user_id="local", title="plan")
    db_session.add(row)
    db_session.commit()
    return row.id


def plan(db, sid):
    return action_executor.propose_plan(db, sid, "local", "notes", [
        dict(tool_name="workspace_write", args=dict(path="a.md", content=value))
        for value in ("one", "two")])


def url(p):
    return "/api/agent/runs/" + p["run_id"]


def approve(client, p, code=200):
    r = client.post(url(p) + "/confirm", json=dict(confirmation_id=p["confirmation_id"], decision="approve"))
    assert r.status_code == code, r.text
    return r.json()


def retry(client, p, code=200):
    r = client.post(url(p) + "/retry", json=dict(step_id=p["step_id"]))
    assert r.status_code == code, r.text
    return r.json()


def test_advance_refresh_and_complete(client, db_session, sid):
    p = plan(db_session, sid)
    initial = client.get(url(p)).json()
    assert [(s["seq"], s["status"]) for s in initial["steps"]] == [(1, "waiting_confirmation"), (2, "pending")]
    assert initial["steps"][1]["confirmation_status"] is None
    assert len(list(db_session.scalars(select(AgentConfirmation)))) == 1
    assert initial["pending_confirmation"] == p
    retry(client, p, 409)
    first = approve(client, p)
    assert first["status"] == "waiting_confirmation" and first["verification"]["verified"]
    second = first["next_confirmation"]
    assert second["step_id"] == initial["steps"][1]["step_id"]
    assert "-one" in second["preview"]["diff"]
    assert workspace.read_file("a.md") == "one"
    approve(client, p, 409)
    mid = client.get(url(p)).json()
    assert mid["pending_confirmation"] == second
    assert (mid["steps_completed"], mid["steps_total"]) == (1, 2)
    assert mid["steps"][0]["verification"]["verified"]
    result = approve(client, second)
    assert result["status"] == "completed" and result["next_confirmation"] is None
    assert workspace.read_file("a.md") == "two"
    end = client.get(url(p)).json()
    assert end["steps_completed"] == 2 and end["summary"] and not end["pending_confirmation"]
    assert end["events"][-1]["event_type"] == "run_completed"
    retry(client, second, 409)


def test_chat_plan_reload(client, sid, monkeypatch, db_session):
    class Model:
        def chat_with_tools(self, messages, **kwargs):
            return ToolReply(calls=tuple(ToolCall("c" + n, DRAFT, json.dumps(dict(CARD, title=n)))
                                         for n in ("1", "2")))

        def chat(self, messages):
            return "draft"

    for module in (research, chat):
        monkeypatch.setattr(module, "get_llm", Model)
    path = f"/api/chat/sessions/{sid}/messages"
    body = {"content": "请帮我保存两张复习卡片草稿", "web_search": "off", "client_turn_id": "plan-test-123456"}
    p = client.post(path, json=body).json()["confirmation_required"]
    second = approve(client, p)["next_confirmation"]
    message = client.get(path).json()[-1]
    assert (message["steps_completed"], message["steps_total"]) == (1, 2)
    assert message["confirmation_required"] == second
    assert client.post(path, json=body).json()["confirmation_required"] == second
    approve(client, second)
    done = client.get(path).json()[-1]
    assert done["steps_completed"] == 2 and done["confirmation_required"] is None
    assert sorted(db_session.scalars(select(ChatCardDraft.title))) == ["1", "2"]


def test_retry_expired(client, db_session, sid, monkeypatch):
    p = approve(client, plan(db_session, sid))["next_confirmation"]
    db_session.get(AgentConfirmation, p["confirmation_id"]).expires_at = now() - timedelta(minutes=1)
    db_session.commit()
    assert client.get(url(p)).json()["pending_confirmation"] is None
    approve(client, p, 409)
    with monkeypatch.context() as m:
        m.setattr(action_policy.exam_mode, "active_for", lambda db: object())
        retry(client, p, 409)
    workspace.write_file("a.md", "external")
    response = retry(client, p)
    assert [e["event_type"] for e in response["events"]] == ["step_retried", "confirmation_required"]
    fresh = response["next_confirmation"]
    assert fresh["confirmation_id"] != p["confirmation_id"] and fresh["step_id"] == p["step_id"]
    assert "-external" in fresh["preview"]["diff"]
    approve(client, p, 409)
    assert approve(client, fresh)["status"] == "completed"


def test_failed_refresh_resume(client, db_session, sid):
    p = action_executor.propose_plan(db_session, sid, "local", "mixed", [
        dict(tool_name=DRAFT, args=CARD),
        dict(tool_name="workspace_write", args=dict(path="a.md", content="two"))])
    workspace.write_file("a.md", "two")
    assert approve(client, p)["status"] == "failed"
    detail = client.get(url(p)).json()
    assert detail["steps_completed"] == 1 and detail["steps"][1]["status"] == "failed"
    workspace.write_file("a.md", "edited")
    fresh = retry(client, dict(p, step_id=detail["steps"][1]["step_id"]))["next_confirmation"]
    assert approve(client, fresh)["status"] == "completed"
    assert len(list(db_session.scalars(select(ChatCardDraft)))) == 1


def test_owner_and_cancel(client, db_session, sid, monkeypatch):
    p = plan(db_session, sid)
    with monkeypatch.context() as m:
        m.setattr(action_store, "current_user_id", lambda: "other")
        assert client.get(url(p)).status_code == 404
        retry(client, p, 404)
        approve(client, p, 404)
    assert client.post(url(p) + "/cancel").status_code == 200
    assert all(s["status"] == "cancelled" for s in client.get(url(p)).json()["steps"])
    retry(client, p, 409)


def test_execution_conflict_retries_only_current_step(client, db_session, sid):
    second = approve(client, plan(db_session, sid))["next_confirmation"]
    workspace.write_file("a.md", "manual")
    approve(client, second, 409)
    detail = client.get(url(second)).json()
    assert [s["status"] for s in detail["steps"]] == ["completed", "failed"]
    assert detail["pending_confirmation"] is None
    fresh = retry(client, second)["next_confirmation"]
    assert "-manual" in fresh["preview"]["diff"]
    approve(client, second, 409)
    assert approve(client, fresh)["status"] == "completed"
    assert workspace.read_file("a.md") == "two"
