from sqlalchemy import event

from app.models import AiNote, ChatMessage, ChatSession, Document, Subject, now


def test_workspace(client, db_session):
    db = db_session
    subject = Subject(name="Notebook")
    db.add(subject)
    db.flush()
    sid = subject.id
    chats = [ChatSession(subject_id=sid) for _ in range(21)]
    db.add_all(chats)
    db.flush()
    db.add(ChatSession(subject_id=sid, deleted_at=now()))
    db.add_all(ChatMessage(session_id=chats[-1].id, role="user", content="hello") for _ in range(2))
    for i in range(31):
        db.add(Document(subject_id=sid, title=str(i), source_type="text", ocr_state={"total_pages": 3}))
    for status, origin in [("draft", "ai_draft"), ("confirmed", "ai_draft"), ("draft", "manual")]:
        db.add(AiNote(subject_id=sid, status=status, chapter_key=origin + status, title="A",
                      content_json={}, citations_json=[], scope_json={"origin": origin}))
    db.commit()
    queries = []

    def capture(conn, cursor, statement, *args):
        queries.append(statement.lower())

    event.listen(db.get_bind(), "before_cursor_execute", capture)
    try:
        result = client.get(f"/api/subjects/{sid}/workspace").json()
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", capture)
    messages = [q for q in queries if "chat_messages" in q]
    assert len(messages) == 1 and "group by" in messages[0]
    assert not any(q.lstrip().startswith(("update ", "insert ", "delete ")) for q in queries)
    assert result["notebook_mode"] == "study"
    assert [s["id"] for s in result["sessions"]] == [c.id for c in chats[:0:-1]]
    assert [s["message_count"] for s in result["sessions"]] == [2] + [0] * 19
    assert [d["title"] for d in result["materials"]] == list(map(str, range(30, 0, -1)))
    assert result["materials"][0]["page_count"] == 3
    assert result["materials_count"] == 31
    assert result["notes_count"] == 3
    assert result["ai_draft_notes_count"] == 1


def test_mode(client, db_session):
    blocks = [dict(key="materials", label="Resources", enabled=True, order=0)]
    subject = Subject(name="Legacy", layout_json=blocks)
    db_session.add(subject)
    db_session.commit()
    root = f"/api/subjects/{subject.id}"
    assert client.get(root + "/workspace").json()["layout_blocks"] == blocks
    for mode in ("project", "project", "study"):
        result = client.put(root + "/mode", json={"notebook_mode": mode}).json()
        assert result["ok"] and result["notebook_mode"] == mode
        assert result["workspace"]["layout_blocks"] == blocks
        assert client.put(root + "/layout", json={"blocks": blocks}).json()["notebook_mode"] == mode
        assert client.get(root + "/workspace").json()["notebook_mode"] == mode
    assert client.put(root + "/mode", json={"notebook_mode": "other"}).status_code == 422


def test_create(client, db_session, document):
    for mode in ("study", "project"):
        payload = {"name": mode}
        if mode == "project":
            payload["notebook_mode"] = mode
        sid = client.post("/api/subjects", json=payload).json()["id"]
        assert client.get(f"/api/subjects/{sid}/workspace").json()["notebook_mode"] == mode
    url = "/api/chat/sessions"
    chat = client.post(url, json={"subject_id": sid}).json()
    assert chat["scope_mode"] == "auto" and chat["subject_id"] == sid
    assert next(c for c in client.get(url).json() if c["id"] == chat["id"])["subject_id"] == sid
    data = dict(subject_id=sid, scope_mode="selected", document_ids=[document["id"]])
    selected = client.post(url, json=data).json()
    assert all(selected[k] == v for k, v in data.items())
    foreign = Subject(name="Other", user_id="someone-else")
    db_session.add(foreign)
    db_session.commit()
    assert client.post(url, json={"subject_id": foreign.id}).status_code == 404
    assert client.put(f"/api/subjects/{foreign.id}/mode", json={"notebook_mode": "project"}).status_code == 404
