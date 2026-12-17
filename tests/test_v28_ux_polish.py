import base64
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from app import db
from app.models import ChatMessage
from app.services.agent import chat_images, research
from app.services.wisdom import wisdom_router

PNG_BASE64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aM1sAAAAASUVORK5CYII="
)


@pytest.fixture
def messages_url(client):
    response = client.post("/api/chat/sessions", json={})
    assert response.status_code == 200, response.text
    return f"/api/chat/sessions/{response.json()['id']}/messages"


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("empty_scope", [False, True])
def test_image_upload_persists_and_round_trips(client, db_session, messages_url, monkeypatch, tmp_path,
                                              stream, empty_scope):
    monkeypatch.setattr(chat_images, "ROOT_DIR", tmp_path)
    if empty_scope:
        route = SimpleNamespace(
            wisdom_active=True, scope_kind="empty", degraded=True, degraded_reply="未找到资料",
            degraded_reason="scope_empty", decision=SimpleNamespace(action="DIRECT_EXPLAIN", reason_code="scope_empty", allow_answer_reveal=False),
            stage="general", subject_id=None, matched_document_ids=[], diagnosis=None,
        )
        monkeypatch.setattr(wisdom_router, "route_wisdom", lambda *args, **kwargs: route)

    response = client.post(messages_url + ("/stream" if stream else ""), json={
        "content": "请解释这张图", "images": [f"data:image/png;base64,{PNG_BASE64}"], "web_search": "off",
    })
    assert response.status_code == 200, response.text
    if stream:
        assert "event: done\n" in response.text and "event: error\n" not in response.text

    user = db_session.scalar(select(ChatMessage).where(ChatMessage.role == "user"))
    image_url, = user.images_json
    assert image_url.startswith("/api/chat/images/")
    history = client.get(messages_url)
    assert history.status_code == 200, history.text
    assert {item["role"]: item["images"] for item in history.json()} == {"user": [image_url], "assistant": []}
    if not stream:
        assert response.json()["user_message"]["images"] == [image_url]

    fetched = client.get(image_url)
    assert fetched.status_code == 200
    assert fetched.headers["content-type"] == "image/png"
    assert fetched.content == base64.b64decode(PNG_BASE64)


@pytest.mark.parametrize("image_id", ["not-hex", "a" * 31, "a" * 33, "g" * 32, "a" * 32 + "%20", "a" * 32 + ".png"])
def test_image_endpoint_rejects_invalid_ids(client, image_id):
    assert client.get(f"/api/chat/images/{image_id}").status_code == 400


def test_image_endpoint_missing_file(client, monkeypatch, tmp_path):
    monkeypatch.setattr(chat_images, "ROOT_DIR", tmp_path)
    assert client.get(f"/api/chat/images/{'f' * 32}").status_code == 404
    assert not (tmp_path / "data").exists()


def test_image_endpoint_refuses_a_path_resolved_outside_storage(client, monkeypatch, tmp_path):
    monkeypatch.setattr(chat_images, "ROOT_DIR", tmp_path)
    staged = chat_images.stage_chat_images([f"data:image/png;base64,{PNG_BASE64}"])
    image_url, = chat_images.image_urls(staged)
    folder = chat_images._chat_image_dir()
    candidate = folder / f"{staged[0]['image_id']}.png"
    resolve = type(candidate).resolve

    def resolve_outside(path, *args, **kwargs):
        return tmp_path / "outside.png" if path == candidate else resolve(path, *args, **kwargs)

    monkeypatch.setattr(type(candidate), "resolve", resolve_outside)
    assert client.get(image_url).status_code == 404


def test_image_endpoint_refuses_symlink_outside_storage(client, monkeypatch, tmp_path):
    monkeypatch.setattr(chat_images, "ROOT_DIR", tmp_path)
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"private")
    folder = tmp_path / "data" / "uploads" / "chat_images"
    folder.mkdir(parents=True)
    image_id = "a" * 32
    try:
        (folder / f"{image_id}.png").symlink_to(outside)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows 未授予创建符号链接的权限")
        raise
    assert client.get(f"/api/chat/images/{image_id}").status_code == 404


def test_old_messages_are_readable_after_migration(client, messages_url):
    assert client.post(messages_url, json={"content": "旧消息"}).status_code == 200
    with db.engine.begin() as connection:
        connection.execute(text("ALTER TABLE chat_messages DROP COLUMN images_json"))
    db.init_db()
    db.init_db()
    response = client.get(messages_url)
    assert response.status_code == 200, response.text
    assert [item["images"] for item in response.json()] == [[], []]


def test_short_followup_uses_text_stream_with_history(client, messages_url, monkeypatch):
    assert client.post(messages_url, json={"content": "先讲讲应力集中"}).status_code == 200
    monkeypatch.setattr(research.agent_engine, "run_agent", pytest.fail)

    class TextLLM:
        def chat_stream(self, messages):
            assert {"role": "user", "content": "先讲讲应力集中"} in messages
            assert messages[-1] == {"role": "user", "content": "为什么会这样？"}
            yield "因为"
            yield "载荷分布发生变化。"

    monkeypatch.setattr(research, "get_llm", TextLLM)
    response = client.post(f"{messages_url}/stream", json={"content": "为什么会这样？", "web_search": "off"})
    assert response.status_code == 200, response.text
    assert response.text.count("event: delta\n") == 2
    assert "event: done\n" in response.text and "event: error\n" not in response.text
    assert client.get(messages_url).json()[-1]["content"] == "因为载荷分布发生变化。"


def test_text_stream_yields_before_the_model_finishes():
    class TextLLM:
        def chat_stream(self, messages):
            yield "首段"
            next_chunk_requested.append(True)
            yield "尾段"

    next_chunk_requested = []
    plan = research.Plan(session_id=None, question="为什么？", llm=TextLLM())
    answer = research.stream_answer(plan)
    assert next(answer) == "首段"
    assert not next_chunk_requested
    assert list(answer) == ["尾段"]


@pytest.mark.parametrize("patch,stream", [
    ({"images": ["data:image/png;base64,a"]}, True),
    ({"explicit_doc_ids": []}, True),
    ({"explicit_doc_ids": ["doc"]}, True),
    ({"web_search": "always"}, True),
    ({"question": "请出题"}, True),
    ({"question": "问" * 41}, True),
    ({"wisdom_route": SimpleNamespace(wisdom_active=True, scope_kind="restricted", subject_id=None,
                                     matched_document_ids=["doc"], decision=None)}, True),
    ({"wisdom_route": SimpleNamespace(wisdom_active=True, scope_kind="unrestricted", subject_id=None,
                                     decision=SimpleNamespace(action="MICRO_VERIFY", allow_answer_reveal=False))}, True),
    ({}, False),
])
def test_agent_remains_available_for_tool_intent_or_restrictions(monkeypatch, patch, stream):
    calls = []

    def run_agent(*args, **kwargs):
        calls.append(kwargs)
        yield {"stage": "agent_plan"}
        return research.agent_engine.AgentResult()

    monkeypatch.setattr(research.agent_engine, "run_agent", run_agent)
    plan = research.Plan(**({"session_id": None, "question": "为什么？"} | patch))
    assert list(research.prepare_agent(None, plan, user_id="local", stream=stream)) == [{"stage": "agent_plan"}]
    assert calls[0]["stream"] is stream
