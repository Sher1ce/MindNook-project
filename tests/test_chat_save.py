from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select

from app.models import (
    ChatMessage, ChatSession, Document, KnowledgePoint, KnowledgePointDocument, LearningEvent, Subject,
)


@pytest.fixture
def chat_save(db_session):
    subject = Subject(name="材料力学")
    db_session.add(subject)
    db_session.flush()
    document = Document(title="弹性力学讲义", source_type="text", subject_id=subject.id)
    db_session.add(document)
    db_session.flush()
    session = ChatSession(title="应力集中", document_ids=[document.id])
    db_session.add(session)
    db_session.flush()
    citations = [{"index": 1, "document_id": document.id, "document_title": document.title,
                  "locator": "第 3 页", "quote": "局部应力增大"}]
    web = [{"index": 1, "title": "弹性力学", "url": "https://example.org/elasticity",
            "domain": "example.org", "fetched_at": "2026-11-09T00:00:00Z"}]
    message = ChatMessage(
        session_id=session.id, role="assistant",
        content="## 应力集中\n\n**应力集中**是局部应力增大的现象。[1]\n\n第二段详细推导。[W1]",
        citations=citations, web_citations=web,
    )
    db_session.add(message)
    db_session.commit()
    return {"subject": subject, "document": document, "session": session, "message": message,
            "path": f"/api/chat/sessions/{session.id}/messages/{message.id}/save"}


def test_note_persists_answer_and_all_sources(client, db_session, chat_save):
    response = client.post(chat_save["path"], json={"target": "note"})
    assert response.status_code == 200, response.text
    event = db_session.get(LearningEvent, response.json()["event_id"])
    assert event.kind == "note" and event.user_id == "local"
    assert event.subject_id == chat_save["subject"].id
    assert event.detail["text"] == chat_save["message"].content
    assert event.detail["citations"] == chat_save["message"].citations
    assert event.detail["web_citations"] == chat_save["message"].web_citations
    assert event.detail["session_id"] == chat_save["session"].id
    assert event.detail["message_id"] == chat_save["message"].id
    events = client.get("/api/learning/events", params={"subject_id": event.subject_id}).json()
    items = events if isinstance(events, list) else events["items"]
    assert items[0]["id"] == event.id


def test_create_point_in_bound_subject_and_associate_note(client, db_session, chat_save):
    response = client.post(chat_save["path"], json={"target": "knowledge_point", "name": "应力集中"})
    assert response.status_code == 200, response.text
    result = response.json()
    point = db_session.get(KnowledgePoint, result["knowledge_point_id"])
    assert point.user_id == "local" and point.subject_id == chat_save["subject"].id
    assert point.name == "应力集中" and len(point.name) <= 20
    assert point.summary == "应力集中是局部应力增大的现象。"
    assert "第二段" not in point.summary
    assert chat_save["message"].content in point.detail
    assert chat_save["document"].id in point.detail and "https://example.org/elasticity" in point.detail
    event = db_session.get(LearningEvent, result["event_id"])
    assert event.kind == "note" and event.knowledge_point_id == point.id
    assert event.subject_id == point.subject_id
    assert db_session.scalar(select(KnowledgePointDocument.document_id).where(
        KnowledgePointDocument.knowledge_point_id == point.id)) == chat_save["document"].id


@pytest.mark.parametrize("target", ["note", "knowledge_point"])
def test_save_idempotency_and_history_state(client, db_session, chat_save, target):
    first = client.post(chat_save["path"], json={"target": target})
    assert first.status_code == 200, first.text
    second = client.post(chat_save["path"], json={"target": target, "name": "重复保存"})
    assert first.json() == second.json()
    assert db_session.scalar(select(func.count()).select_from(LearningEvent)) == 1
    assert db_session.scalar(select(func.count()).select_from(KnowledgePoint)) == (target == "knowledge_point")
    messages = client.get(f"/api/chat/sessions/{chat_save['session'].id}/messages").json()
    assert messages[0]["saved_targets"] == [target]


def test_each_target_has_its_own_idempotency_key(client, db_session, chat_save):
    note = client.post(chat_save["path"], json={"target": "note"}).json()
    point = client.post(chat_save["path"], json={"target": "knowledge_point"}).json()
    assert note["event_id"] != point["event_id"]
    assert db_session.scalar(select(func.count()).select_from(LearningEvent)) == 2


def test_unbound_requires_subject_but_note_can_be_unclassified(client, db_session, chat_save):
    chat_save["session"].document_ids = []
    db_session.commit()
    assert client.post(chat_save["path"], json={"target": "knowledge_point"}).status_code == 422
    assert db_session.scalar(select(func.count()).select_from(LearningEvent)) == 0
    note = client.post(chat_save["path"], json={"target": "note"}).json()
    assert db_session.get(LearningEvent, note["event_id"]).subject_id is None
    point = client.post(chat_save["path"], json={
        "target": "knowledge_point", "subject_id": chat_save["subject"].id,
    })
    assert point.status_code == 200, point.text


def test_summary_limit_and_explicit_subject_selection(client, db_session, chat_save):
    another = Subject(name="数学")
    db_session.add(another)
    chat_save["message"].content = "首段" * 80 + "\n\n不应出现在摘要中"
    db_session.commit()
    response = client.post(chat_save["path"], json={"target": "knowledge_point", "subject_id": another.id})
    assert response.status_code == 200, response.text
    point = db_session.get(KnowledgePoint, response.json()["knowledge_point_id"])
    assert point.subject_id == another.id and len(point.summary) == 100 and len(point.name) == 20


def test_attach_existing_point_and_user_message(client, db_session, chat_save):
    point = KnowledgePoint(name="已有知识点", subject_id=chat_save["subject"].id, detail="原内容")
    db_session.add(point)
    chat_save["message"].role = "user"
    db_session.commit()
    response = client.post(chat_save["path"], json={"target": "knowledge_point", "knowledge_point_id": point.id})
    assert response.status_code == 200, response.text
    assert response.json()["knowledge_point_id"] == point.id
    db_session.refresh(point)
    assert "原内容" in point.detail and chat_save["message"].content in point.detail
    assert db_session.scalar(select(func.count()).select_from(KnowledgePoint)) == 1


@pytest.mark.parametrize("resource", ["session", "message", "subject", "point", "wrong_session", "missing"])
def test_foreign_or_missing_resources_return_404(client, db_session, chat_save, resource):
    body = {"target": "knowledge_point"}
    path = chat_save["path"]
    if resource in {"session", "message", "subject"}:
        chat_save[resource].user_id = "another-user"
        if resource == "subject":
            body["subject_id"] = chat_save["subject"].id
    elif resource == "point":
        point = KnowledgePoint(name="私有知识点", user_id="another-user")
        db_session.add(point)
        db_session.flush()
        body["knowledge_point_id"] = point.id
    elif resource == "wrong_session":
        other = ChatSession(title="其他对话")
        db_session.add(other)
        db_session.flush()
        path = path.replace(chat_save["session"].id, other.id)
    else:
        path = path.replace(chat_save["message"].id, "missing")
    db_session.commit()
    response = client.post(path, json=body)
    assert response.status_code == 404, response.text
    assert db_session.scalar(select(func.count()).select_from(LearningEvent)) == 0


@pytest.mark.parametrize("body", [
    {"target": "invalid"}, {"target": "knowledge_point", "name": "字" * 21},
    {"target": "knowledge_point", "name": "   "},
])
def test_validation(client, chat_save, body):
    assert client.post(chat_save["path"], json=body).status_code == 422


def test_empty_message_does_not_create_rows(client, db_session, chat_save):
    chat_save["message"].content = " "
    db_session.commit()
    assert client.post(chat_save["path"], json={"target": "note"}).status_code == 422
    assert db_session.scalar(select(func.count()).select_from(LearningEvent)) == 0


@pytest.mark.parametrize("target", ["note", "knowledge_point"])
def test_concurrent_duplicate_saves(client, db_session, chat_save, target):
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post(chat_save["path"], json={"target": target}), range(2)))
    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    assert db_session.scalar(select(func.count()).select_from(LearningEvent)) == 1
    assert db_session.scalar(select(func.count()).select_from(KnowledgePoint)) == (target == "knowledge_point")
