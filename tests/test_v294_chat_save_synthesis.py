import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.llm import LLMNotConfigured
from app.models import ChatMessage, ChatSession, KnowledgeEvidence, KnowledgePoint, LearningEvent, Subject
from app.services.agent import chat_save, workspace
from app.services.wisdom import wisdom_observations
from app.models.wisdom_models import WisdomObservation


@pytest.fixture
def saved_message(db_session):
    subject = Subject(name="材料力学")
    session = ChatSession(title="应力集中")
    db_session.add_all([subject, session])
    db_session.flush()
    for number in range(10):
        db_session.add(ChatMessage(session_id=session.id, role="user", content=f"前文-{number}"))
    db_session.add(ChatMessage(session_id=session.id, role="assistant", content=" \n\t\u3000"))
    db_session.add(ChatMessage(session_id=session.id, user_id="other", role="user", content="其他用户"))
    message = ChatMessage(session_id=session.id, role="assistant", content="## 应力集中\n\n局部应力增大。[1]")
    db_session.add(message)
    db_session.flush()
    db_session.add(ChatMessage(session_id=session.id, role="user", content="未来消息"))
    other = ChatSession(title="另一会话")
    db_session.add(other)
    db_session.flush()
    db_session.add(ChatMessage(session_id=other.id, role="user", content="其他会话"))
    db_session.commit()
    path = f"/api/chat/sessions/{session.id}/messages/{message.id}/save"
    return subject, session, message, path


@pytest.mark.parametrize(("target", "instruction", "title_limit", "summary_limit"), [
    ("note", "复习打印", 80, 200),
    ("knowledge_point", "考点", 20, 100),
])
def test_preview_synthesizes_recent_owned_context(
    client, db_session, monkeypatch, saved_message, target, instruction, title_limit, summary_limit,
):
    subject, _, message, path = saved_message
    generated = {"title": "题" * 85, "summary": "概" * 205, "content": "## 核心结论\n\n局部应力增大。"}
    llm = Mock()
    llm.chat_once.return_value = json.dumps(generated, ensure_ascii=False)
    monkeypatch.setattr(chat_save, "get_llm", lambda: llm)

    response = client.post(f"{path}/preview", json={"target": target, "subject_id": subject.id})

    assert response.status_code == 200, response.text
    assert response.json() == {
        "title": generated["title"][:title_limit], "summary": generated["summary"][:summary_limit],
        "content": generated["content"], "synthesized": True,
    }
    llm.chat_once.assert_called_once()
    args, kwargs = llm.chat_once.call_args
    system, context = args[0]
    assert system["role"] == "system" and instruction in system["content"]
    assert context == {
        "role": "user",
        "content": "\n\n".join([f"[user]\n前文-{i}" for i in range(3, 10)]
                               + [f"[assistant]\n{message.content}"]),
    }
    assert kwargs["temperature"] == 0.2 and kwargs["json_mode"] is True
    assert db_session.scalar(select(func.count()).select_from(LearningEvent)) == 0
    assert db_session.scalar(select(func.count()).select_from(WisdomObservation)) == 0


def test_preview_caps_long_utf8_context(client, db_session, monkeypatch, saved_message):
    _, session, message, path = saved_message
    prior = db_session.scalar(select(ChatMessage).where(
        ChatMessage.session_id == session.id, ChatMessage.content == "前文-9",
    ))
    prior.content = "旧" * 5000
    message.content = "应力🙂" * 2000
    db_session.commit()
    llm = Mock()
    llm.chat_once.return_value = '{"title":"应力","summary":"摘要","content":"## 结论"}'
    monkeypatch.setattr(chat_save, "get_llm", lambda: llm)

    response = client.post(f"{path}/preview", json={"target": "note"})

    assert response.status_code == 200 and response.json()["synthesized"] is True
    messages = llm.chat_once.call_args.args[0]
    assert sum(len(item["content"].encode("utf-8")) for item in messages) <= 8192
    context = messages[1]["content"]
    assert "前文-3" in context and "\ufffd" not in context
    assert context.endswith(f"[assistant]\n{'应力🙂' * 400}")


@pytest.mark.parametrize("failure", ["unconfigured", "timeout", "invalid_json", "empty_field"])
def test_preview_degrades_to_local_content(client, monkeypatch, saved_message, failure):
    _, _, message, path = saved_message
    get_llm = Mock()
    if failure == "unconfigured":
        get_llm.side_effect = LLMNotConfigured("not configured")
    elif failure == "timeout":
        get_llm.return_value.chat_once.side_effect = TimeoutError("deadline")
    elif failure == "invalid_json":
        get_llm.return_value.chat_once.return_value = "不是 JSON"
    else:
        get_llm.return_value.chat_once.return_value = '{"title":" ","summary":"摘要","content":"正文"}'
    monkeypatch.setattr(chat_save, "get_llm", get_llm)

    response = client.post(f"{path}/preview", json={"target": "knowledge_point"})

    assert response.status_code == 200, response.text
    assert response.json() == {
        "title": "应力集中", "summary": "局部应力增大。", "content": message.content, "synthesized": False,
    }


def test_preview_checks_message_scope_before_llm(client, db_session, monkeypatch, saved_message):
    _, session, _, path = saved_message
    other = db_session.scalar(select(ChatSession).where(ChatSession.id != session.id))
    get_llm = Mock()
    monkeypatch.setattr(chat_save, "get_llm", get_llm)

    response = client.post(f"{path.replace(session.id, other.id)}/preview", json={"target": "note"})

    assert response.status_code == 404
    get_llm.assert_not_called()


def assert_observation(db_session, event, session, message, summary, point_ids):
    observation = db_session.scalars(select(WisdomObservation)).one()
    assert observation.user_id == session.user_id
    assert observation.origin_kind == "chat_save" and observation.origin_key == f"chat_save:{event.id}"
    assert observation.message_id == message.id and observation.verification == "verified"
    assert observation.evidence_id is None
    assert observation.detail_json == {
        "subject_id": event.subject_id, "session_id": session.id,
        "source_type": "assistant_save", "summary": summary, "point_ids": point_ids,
    }
    assert db_session.scalar(select(func.count()).select_from(KnowledgeEvidence)) == 0


def test_saves_edited_note_to_database_and_real_workspace(client, db_session, monkeypatch, tmp_path, saved_message):
    subject, session, message, path = saved_message
    monkeypatch.setattr(workspace, "get_settings", lambda: SimpleNamespace(data_dir=tmp_path))
    body = {
        "target": "note", "subject_id": subject.id, "title": "应力/应变", "summary": "应力与应变的区别。",
        "content": "## 核心结论\n\n应变衡量相对形变。", "save_to_workspace": True,
    }

    response = client.post(path, json=body)
    retry = client.post(path, json={**body, "content": "错误的重复保存正文"})

    assert response.status_code == 200, response.text
    assert retry.json() == response.json()
    event = db_session.get(LearningEvent, response.json()["event_id"])
    assert event.detail["text"] == body["content"] and event.detail["title"] == body["title"]
    assert event.subject_id == subject.id and event.knowledge_point_id is None
    assert workspace.list_files() == ["对话笔记/应力_应变.md"]
    assert workspace.read_file("对话笔记/应力_应变.md") == f"# 应力_应变\n\n{body['content']}"
    assert_observation(db_session, event, session, message, body["summary"], [])


@pytest.mark.parametrize("name", [None, "用户命名"])
def test_saves_synthesized_knowledge_point(client, db_session, saved_message, name):
    subject, session, message, path = saved_message
    body = {
        "target": "knowledge_point", "subject_id": subject.id, "name": name,
        "title": "应力集中及其在弹性材料构件几何突变区域的形成条件", "summary": "几何突变会引起局部应力增大。",
        "content": "## 考点\n\n比较峰值应力和名义应力。",
    }

    response = client.post(path, json=body)

    assert response.status_code == 200, response.text
    point = db_session.get(KnowledgePoint, response.json()["knowledge_point_id"])
    event = db_session.get(LearningEvent, response.json()["event_id"])
    assert point.name == (name or body["title"][:20]) and point.subject_id == subject.id
    assert point.summary == body["summary"] and point.detail.startswith(body["content"] + "\n\n来源引用：")
    assert event.knowledge_point_id == point.id and event.detail["text"] == body["content"]
    assert event.detail["title"] == body["title"]
    assert_observation(db_session, event, session, message, body["summary"], [point.id])


def test_workspace_failure_preserves_save(client, db_session, monkeypatch, saved_message):
    _, session, message, path = saved_message
    write_file = Mock(side_effect=workspace.WorkspaceError("无法写入"))
    monkeypatch.setattr(workspace, "write_file", write_file)

    response = client.post(path, json={"target": "note", "save_to_workspace": True})

    assert response.status_code == 200, response.text
    write_file.assert_called_once()
    event = db_session.get(LearningEvent, response.json()["event_id"])
    assert event.detail["text"] == message.content
    observation = db_session.scalars(select(WisdomObservation)).one()
    assert observation.user_id == session.user_id and observation.message_id == message.id


def test_observation_error_rolls_back_save_before_workspace_sync(client, db_session, monkeypatch, saved_message):
    subject, _, _, path = saved_message
    emit = Mock(side_effect=IntegrityError("insert", {}, RuntimeError("conflict")))
    write_file = Mock()
    monkeypatch.setattr(wisdom_observations, "emit_domain_signal", emit)
    monkeypatch.setattr(workspace, "write_file", write_file)

    response = client.post(path, json={
        "target": "knowledge_point", "subject_id": subject.id, "save_to_workspace": True,
    })

    assert response.status_code == 409, response.text
    emit.assert_called_once()
    write_file.assert_not_called()
    for model in (LearningEvent, KnowledgePoint, WisdomObservation):
        assert db_session.scalar(select(func.count()).select_from(model)) == 0
