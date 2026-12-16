import json

import pytest

from app.models import Artifact, ChatSession, Course, CourseLesson, Document
from app.services.agent import chat_router_helpers as streams, research, workspace
from test_agent_harness_p0 import approve, endpoint, propose
from test_research_stream import StubLLM


@pytest.fixture
def session_id(db_session):
    session = ChatSession(user_id="local", title="test")
    db_session.add(session)
    db_session.commit()
    return session.id


def test_workflows(client, db_session, session_id):
    run = propose(db_session, session_id)
    course = Course(title="math", engine_version=4, user_id="local")
    doc = Document(title="scan", source_type="pdf", user_id="local", status="ready",
                   ocr_state=dict(total_pages=2, indexed_pages=1, pending_pages=[2]))
    other = Document(title="private", source_type="pdf", user_id="other")
    db_session.add_all([doc, other, course])
    db_session.flush()
    db_session.add(CourseLesson(course_id=course.id, title="one", user_id="local", gen_status="pending"))
    db_session.commit()
    items = client.get("/api/workflows").json()["items"]
    by_kind = {item["kind"]: item for item in items}
    assert by_kind["agent_run"]["origin"]["run_id"] == run["run_id"]
    assert by_kind["agent_run"]["capabilities"]["confirm"]
    assert by_kind["lesson"]["status"] == by_kind["course"]["status"] == "queued"
    assert by_kind["document"]["status"] == "needs_attention"
    assert by_kind["document"]["progress"] == {"completed": 1, "total": 2}
    assert all(i["title"] != "private" for i in items)
    assert client.get("/api/workflows/document:" + other.id).status_code == 404
    assert client.get("/api/workflows/document:" + doc.id).json() == by_kind["document"]


def test_revise(client, db_session, session_id):
    old = propose(db_session, session_id)
    url = endpoint(old) + "/revise"
    body = dict(confirmation_id=old["confirmation_id"], expected_revision=old["revision"],
                override_payload={"content": "changed"})
    assert client.post(url, json=body | dict(expected_revision="old")).status_code == 409
    assert client.post(url, json=body | dict(override_payload={"path": "other.md"})).status_code == 422
    new = client.post(url, json=body).json()
    assert new["revision"] != old["revision"] and "changed" in new["preview"]["diff"]
    assert approve(client, old).status_code == 409
    assert approve(client, new).status_code == 200
    assert workspace.read_file("new.md") == "changed"


def test_revise_drift(client, db_session, session_id):
    old = propose(db_session, session_id)
    workspace.write_file("new.md", "external")
    body = dict(confirmation_id=old["confirmation_id"], expected_revision=old["revision"],
                override_payload={"content": "changed"})
    assert client.post(endpoint(old) + "/revise", json=body).status_code == 409
    assert workspace.read_file("new.md") == "external"


@pytest.mark.parametrize("kind", ["workspace-document", "note-draft", "lecture", "interactive-html", "viz-scene"])
def test_versions(client, db_session, kind):
    item = client.post("/api/artifacts", json=dict(title="x", kind=kind, content="one")).json()
    url = "/api/artifacts/" + item["id"] + "/revisions"
    base = item["current_revision_id"]
    body = dict(base_revision_id=base, content={"text": "two"})
    saved = client.post(url, json=body).json()
    assert client.post(url, json=body).status_code == 409
    assert client.get(url + "/" + base).json()["content"] == "one"
    assert client.get(url + "/" + saved["current_revision_id"]).json()["content"] == body["content"]
    assert len(client.get(url).json()["revisions"]) == 2
    db_session.get(Artifact, item["id"]).user_id = "other"
    db_session.commit()
    assert client.get(url).status_code == client.post(url, json=body).status_code == 404


def frames(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_resume(client, session_id, monkeypatch):
    monkeypatch.setattr(research, "get_llm", lambda: StubLLM("a long reply"))
    events = frames(client.post(f"/api/chat/sessions/{session_id}/messages/stream", json={"content": "hello"}))
    key = events[0]["turn_id"]
    assert events[-1]["message_id"] == key
    url = "/api/agent/turns/" + key + "/stream?after=2"
    assert frames(client.get(url)) == events[2:]
    streams._turns["local", key].expire()
    assert frames(client.get(url))[0]["text"] == "a long reply"
    assert client.get("/api/agent/turns/unknown/stream").status_code == 404


def test_buffer_snapshot():
    turn = streams.TurnBuffer(("local", "test"), "session")
    for _ in range(300):
        turn.publish(streams._sse("delta", {"text": "x"}))
    batch, closed = turn.batch(1)
    assert not closed and len(batch) == 1
    assert batch[0][0] == 300 and "x" * 300 in batch[0][1]


def test_disconnected_reader_can_reattach(client, session_id):
    import asyncio
    from contextvars import copy_context
    from threading import Event

    release = Event()

    def generate():
        yield streams._sse("delta", {"text": "first"})
        assert release.wait(5)
        yield streams._sse("delta", {"text": "second"})

    async def disconnect():
        reader = streams.start_turn("local", session_id, "inflight", copy_context(), generate())
        assert "first" in await anext(reader)
        await reader.aclose()

    try:
        asyncio.run(disconnect())
        release.set()
        response = client.get("/api/agent/turns/inflight/stream?after=1")
        assert frames(response) == [dict(turn_id="inflight", seq=2, text="second")]
    finally:
        release.set()
        streams._turns["local", "inflight"].expire()
