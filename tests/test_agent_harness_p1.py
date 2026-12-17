"""Database actions and run reload integration."""
import json

import pytest
from sqlalchemy import select

from app.models import ChatSession, ChatCardDraft, Course, CourseLesson, Quiz, Question, AgentRun
from app.routers.agent import chat
from app.services.agent import action_database, action_executor, action_policy, ai_tools, research
from app.services.agent.llm import ToolCall, ToolReply

BASE = "/api/agent/runs"
CARD = dict(kind="card", title="test", content="front", back="answer")
DRAFT = "save_note_or_card_draft"


@pytest.fixture
def sid(db_session):
    row = ChatSession(user_id="local", title="test")
    db_session.add(row)
    db_session.commit()
    return row.id


def proposal(db, sid, name=DRAFT, args=CARD):
    return action_executor.propose(db, sid, "local", "goal", name, args)


def url(p):
    return BASE + "/" + p["run_id"]


def approve(client, p, code=200):
    r = client.post(url(p) + "/confirm", json=dict(confirmation_id=p["confirmation_id"], decision="approve"))
    assert r.status_code == code, r.text
    return r.json()


@pytest.mark.parametrize("name,args", [
    (DRAFT, CARD),
    (DRAFT, dict(kind="note", title="draft", content="content")),
    ("remember_learner_memory", dict(title="style", summary="brief")),
    ("create_study_course", dict(title="calculus", goal="limits")),
    ("save_text_to_library", dict(title="book", content=("Chapter one. " * 20).strip())),
    ("create_english_study_plan", dict(book="CET4", target_per_week=100)),
])
def test_actions(client, db_session, sid, name, args):
    assert ai_tools.call(name, args, user_id="local")["status"] == "forbidden"
    p = proposal(db_session, sid, name, args)
    preview = p["preview"]
    assert preview["changes"] == args and preview["target_label"]
    assert preview["expected_version"] and preview["result_hash"] and not preview["reversible"]
    assert client.get(url(p)).json()["confirmation_status"] == "pending"
    result = approve(client, p)
    assert result["verification"]["verified"]
    approve(client, p, 409)
    assert client.post(url(p) + "/undo", json={"step_id": p["step_id"]}).status_code == 403
    detail = client.get(url(p)).json()
    assert detail["confirmation_status"] == "approved"
    assert detail["steps"][0]["verification"]["verified"]
    assert [e["event_type"] for e in detail["events"]] == [
        "confirmation_required", "artifact_changed", "verification_result"]


def test_course_edits(client, db_session, sid):
    db = db_session
    course = Course(user_id="local", title="course")
    db.add(course)
    db.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, title="first", order_index=1)
    db.add(lesson)
    db.commit()
    args = dict(course_id=course.id, lesson_id=lesson.id, content_md="new text")
    p = proposal(db, sid, "upsert_lesson_content", args)
    lesson.title = "external"
    db.commit()
    approve(client, p, 409)
    p = proposal(db, sid, "upsert_lesson_content", args)
    approve(client, p)
    db.refresh(lesson)
    assert lesson.content_md == "new text"
    p = proposal(db, sid, "update_course_outline", dict(course_id=course.id,
                 lessons=[dict(lesson_id=lesson.id, title="renamed"), dict(title="second")]))
    assert p["preview"]["replaces_entire_outline"]
    approve(client, p)
    db.refresh(lesson)
    assert lesson.title == "renamed"


def test_drill_and_grade(client, db_session, sid):
    quiz = Quiz(user_id="local", title="quiz", document_ids=[])
    db_session.add(quiz)
    db_session.flush()
    db_session.add(Question(user_id="local", quiz_id=quiz.id, ordinal=1, type="single_choice",
                            stem="question", options=[], answer="A"))
    db_session.commit()
    p = proposal(db_session, sid, "pull_mistake_drill", {"limit": 1})
    item = approve(client, p)["verification"]["result"]["items"][0]
    assert "answer" not in item
    grade = proposal(db_session, sid, "grade_and_record", dict(drill_id=item["drill_id"], answer="A"))
    assert approve(client, grade)["verification"]["result"]["correct"]


def test_atomic_failure_and_cancel(client, db_session, sid, monkeypatch):
    p = proposal(db_session, sid)
    with monkeypatch.context() as m:
        m.setattr(action_database, "verify", lambda *a: False)
        approve(client, p, 409)
    assert db_session.scalar(select(ChatCardDraft)) is None
    assert client.get(url(p)).json()["confirmation_status"] == "pending"
    with monkeypatch.context() as m:
        m.setattr(action_policy.exam_mode, "active_for", lambda db: object())
        approve(client, p, 409)
    assert client.post(url(p) + "/cancel").json()["status"] == "cancelled"
    approve(client, p, 409)
    assert db_session.scalar(select(ChatCardDraft)) is None


def test_list_filters_and_owner(client, db_session, sid):
    p = proposal(db_session, sid)
    client.post(url(p) + "/cancel")
    other = proposal(db_session, sid)
    db_session.add(AgentRun(session_id=sid, user_id="other", goal="private", status="cancelled"))
    db_session.commit()
    assert len(client.get(BASE).json()["runs"]) == 2
    assert client.get(BASE, params={"limit": 1}).json()["runs"][0]["run_id"] == other["run_id"]
    rows = client.get(BASE, params={"session_id": sid, "status": "cancelled"}).json()["runs"]
    assert [r["run_id"] for r in rows] == [p["run_id"]]
    assert client.get(BASE + "?session_id=other").json()["runs"] == []
    assert client.get(BASE + "?limit=101").status_code == 422


def test_chat_reload(client, sid, monkeypatch):
    class Model:
        def chat_with_tools(self, messages, **kwargs):
            return ToolReply(calls=(ToolCall("c1", DRAFT, json.dumps(CARD)),))

        def chat(self, messages):
            return "draft"

    for module in (research, chat):
        monkeypatch.setattr(module, "get_llm", Model)
    path = f"/api/chat/sessions/{sid}/messages"
    body = {"content": "请帮我保存为复习卡片草稿", "web_search": "off"}
    response = client.post(path, json=body)
    p = response.json()["confirmation_required"]
    assert p, response.text
    pending = client.get(path).json()[-1]
    assert pending["confirmation_required"]["confirmation_id"] == p["confirmation_id"] and pending["run_id"] == p["run_id"]
    approve(client, p)
    done = client.get(path).json()[-1]
    assert done["verification"]["verified"] and done["run_status"] == "completed"
    assert done["confirmation_required"] is None


def test_workspace_undo_reload(client, db_session, sid):
    p = proposal(db_session, sid, "workspace_write", dict(path="undo.md", content="new"))
    approve(client, p)
    assert client.post(url(p) + "/undo", json={"step_id": p["step_id"]}).status_code == 200
    detail = client.get(url(p)).json()
    assert detail["status"] == "undone" and detail["verification"]["actual_hash"] == "missing"
    assert [item["seq"] for item in detail["events"]] == [1, 2, 3, 4, 5]


def test_registry_blocks_direct_writes(db_session):
    from app.services.agent.ai_contract import ToolError
    for name, policy in action_policy.POLICIES.items():
        assert policy.confirmation and policy.effect == "write"
        with pytest.raises(ToolError):
            ai_tools.TOOLS[name].handler(db_session, "local", None)


def confirmed_result(client, name, args):
    from app import db
    sid = client.post("/api/chat/sessions", json={}).json()["id"]
    with db.SessionLocal() as session:
        pending = proposal(session, sid, name, args)
    return approve(client, pending)["verification"]["result"]
