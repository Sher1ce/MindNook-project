"""Real chat routes with the isolated TestClient database and offline model."""
import json

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import db


@pytest.mark.parametrize("first", ["/stream", ""])
def test_committed_turn_replays_across_transports(client, first, monkeypatch):
    from app.routers.agent import chat

    session = client.post("/api/chat/sessions", json={}).json()
    path = f"/api/chat/sessions/{session['id']}/messages"
    body = {"content": "请解释极限", "client_turn_id": "turn-1", "web_search": "off"}
    initial = client.post(path + first, json=body)
    assert initial.status_code == 200
    saved = client.get(path).json()
    assert len(saved) == 2
    assert [row["client_turn_id"] for row in saved] == ["turn-1"] * 2
    user, answer = saved
    if first:
        events = [json.loads(line[6:]) for line in initial.text.splitlines() if line.startswith("data: ")]
        assert events and all(event["client_turn_id"] == "turn-1" for event in events)
    # Simulate loss of the terminal event. A replay must skip quota and generation.
    monkeypatch.setattr(chat, "check_and_reserve_chat_quota", lambda _: pytest.fail("charged twice"))
    retry = client.post(path + "/stream", json=body)
    assert "event: done" in retry.text
    done = json.loads(retry.text.split("event: done\ndata: ")[1])
    assert (done["user_message_id"], done["message_id"]) == (user["id"], answer["id"])
    fallback = client.post(path, json=body).json()
    assert fallback["assistant_message"]["id"] == answer["id"]
    assert client.post(path, json={**body, "content": "另一问"}).status_code == 409
    assert client.get(path).json() == saved


def test_turn_unique_per_role_and_session(client):
    body = {"content": "相同问题", "client_turn_id": "shared"}
    for _ in range(2):
        session = client.post("/api/chat/sessions", json={}).json()
        path = f"/api/chat/sessions/{session['id']}/messages"
        assert client.post(path, json=body).status_code == 200
        assert client.post(path, json={**body, "client_turn_id": "second"}).status_code == 200
        with pytest.raises(IntegrityError), db.engine.begin() as conn:
            conn.execute(text("UPDATE chat_messages SET client_turn_id='shared' WHERE client_turn_id='second'"))
        assert len(client.get(path).json()) == 4


def test_failed_edited_turn_preserves_original_and_followups(client, monkeypatch):
    from app.services.agent import research

    session = client.post("/api/chat/sessions", json={}).json()
    path = f"/api/chat/sessions/{session['id']}/messages"
    for content in ("原问题", "后续提问"):
        assert client.post(path, json={"content": content}).status_code == 200
    original = client.get(path).json()
    monkeypatch.setattr(research, "stream_answer", lambda _: iter(()))
    response = client.post(path + "/stream", json={"content": "编辑稿", "client_turn_id": "edited"})
    assert "event: error" in response.text
    assert client.get(path).json() == original


def test_legacy_history_survives_repeat_migration(client):
    session = client.post("/api/chat/sessions", json={}).json()
    path = f"/api/chat/sessions/{session['id']}/messages"
    assert client.post(path, json={"content": "旧记录"}).status_code == 200
    before = client.get(path).json()
    # Only the disposable test fixture database is changed.
    with db.engine.begin() as conn:
        conn.execute(text("DROP INDEX uq_chat_turn_role"))
        conn.execute(text("ALTER TABLE chat_messages DROP COLUMN client_turn_id"))
        conn.execute(text("ALTER TABLE chat_messages DROP COLUMN turn_digest"))
    db.init_db()
    db.init_db()
    assert client.get(path).json() == before
    assert client.post(path, json={"content": "新记录", "client_turn_id": "after-migration"}).status_code == 200
    assert len(client.get(path).json()) == 4
