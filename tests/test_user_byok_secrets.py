import base64
import json
import socket

import httpx
import pytest
import test_s3_cloud_auth

from app import config, db, llm
from app.models.auth_models import AuthUserSecret
from app.services.agent import research, websearch
from app.services.platform import auth_service
from app.services.platform.auth_context import bind_user_context
from app.services.platform.user_llm_secrets import (
    build_user_llm_override,
    decrypt_secret,
    encrypt_secret,
    resolve_effective_llm_config,
)
from test_s3_cloud_auth import expect, new_chat, send_message, web_search

admin = test_s3_cloud_auth.admin
members = test_s3_cloud_auth.members
server = test_s3_cloud_auth.server

MY_CONFIG = "/api/system/my-llm-config"
SHARED_CONFIG = "/api/system/llm-config"


def test_authenticated_encryption(monkeypatch):
    monkeypatch.setattr(auth_service, "_secret", lambda: b"k" * 32)
    value = "personal 密钥 with a long value covering several HMAC blocks"
    encrypted = encrypt_secret(value, scope=b"alice/deepseek")
    assert encrypted != encrypt_secret(value, scope=b"alice/deepseek")
    assert decrypt_secret(encrypted, scope=b"alice/deepseek") == value
    with pytest.raises(ValueError):
        decrypt_secret(encrypted, scope=b"bob/deepseek")
    for malformed in ("v2:" + encrypted[3:], "v1:!", "v1:AA=="):
        with pytest.raises(ValueError):
            decrypt_secret(malformed)
    for index in (0, 16, -1):
        raw = bytearray(base64.urlsafe_b64decode(encrypted[3:]))
        raw[index] ^= 1
        tampered = "v1:" + base64.urlsafe_b64encode(raw).decode("ascii")
        with pytest.raises(ValueError):
            decrypt_secret(tampered, scope=b"alice/deepseek")


def test_personal_settings_lifecycle_and_isolation(server, admin, members):
    client, user_id = members[0]
    other, other_id = members[1]
    _, new_client = server
    expect(new_client().get(MY_CONFIG), 401)
    assert expect(client.get(MY_CONFIG)).json()["effective_source"] == "none"
    expect(admin[0].put(SHARED_CONFIG, json={
        "api_key": "shared-deepseek-secret", "tavily_api_key": "shared-tavily-secret",
        "model": "shared-model", "fast_model": "shared-fast",
    }))
    personal = {
        "api_key": "alice-deepseek-secret", "tavily_api_key": "alice-tavily-secret",
        "base_url": "https://models.example.com/v1", "model": "alice-model", "vision_model": "alice-vision",
    }
    response = expect(client.put(MY_CONFIG, json=personal))
    first = response.json()
    assert first["effective_source"] == first["tavily_effective_source"] == "personal"
    assert first["configured"] and first["tavily_configured"]
    assert first["api_key_masked"] and first["tavily_key_masked"]
    assert first["vision_enabled"] and first["vision_model"] == "alice-vision"
    assert first["fast_model"] == "shared-fast"
    assert personal["api_key"] not in response.text and personal["tavily_api_key"] not in response.text
    assert expect(client.get(MY_CONFIG)).json() == first
    second = expect(other.get(MY_CONFIG)).json()
    assert second["effective_source"] == second["tavily_effective_source"] == "shared"
    assert second["model"] == "shared-model" and second["base_url"] != first["base_url"]
    assert second["api_key_masked"] == second["tavily_key_masked"] == ""

    with db.SessionLocal() as session:
        row = session.get(AuthUserSecret, user_id)
        assert row.deepseek_api_key_enc.startswith("v1:") and row.tavily_api_key_enc.startswith("v1:")
        assert build_user_llm_override(session, other_id) is None
        override = build_user_llm_override(session, user_id)
    with bind_user_context(user_id, llm_override=override):
        resolved = resolve_effective_llm_config()
        assert resolved.api_key == personal["api_key"] and resolved.tavily_api_key == personal["tavily_api_key"]
        assert resolved.base_url == personal["base_url"] and resolved.model == "alice-model"
        assert resolved.pin_public_endpoint
        with bind_user_context(other_id):
            assert resolve_effective_llm_config().api_key == "shared-deepseek-secret"
        assert resolve_effective_llm_config().api_key == personal["api_key"]

    patched = expect(client.put(MY_CONFIG, json={"api_key": " ", "model": "new-model"})).json()
    assert patched["model"] == "new-model" and patched["api_key_masked"] == first["api_key_masked"]
    assert patched["tavily_key_masked"] == first["tavily_key_masked"]
    cleared = expect(client.put(MY_CONFIG, json={"clear_api_key": True})).json()
    assert not cleared["configured"] and cleared["effective_source"] == "shared"
    assert cleared["tavily_effective_source"] == "personal"
    deleted = expect(client.delete(MY_CONFIG)).json()
    assert not deleted["tavily_configured"] and deleted["tavily_effective_source"] == "shared"
    assert expect(client.get(MY_CONFIG)).json() == deleted
    with db.SessionLocal() as session:
        assert session.get(AuthUserSecret, user_id) is None


def test_disabled_fallback_preserves_admin_and_independent_personal_sources(admin, members):
    admin_client, _ = admin
    first, _ = members[0]
    second, second_id = members[1]
    result = expect(admin_client.put(SHARED_CONFIG, json={
        "api_key": "shared-key", "tavily_api_key": "shared-search", "allow_shared_llm_fallback": False,
    })).json()
    assert result["allow_shared_llm_fallback"] is False
    assert "ALLOW_SHARED_LLM_FALLBACK=false" in config.ENV_FILE.read_text(encoding="utf-8")
    assert expect(admin_client.put(SHARED_CONFIG, json={})).json()["allow_shared_llm_fallback"] is False
    shared = expect(admin_client.get(MY_CONFIG)).json()
    assert shared["effective_source"] == shared["tavily_effective_source"] == "shared"
    empty = expect(second.get(MY_CONFIG)).json()
    assert empty["effective_source"] == empty["tavily_effective_source"] == "none"
    with bind_user_context(second_id):
        effective = resolve_effective_llm_config()
        assert effective.api_key == effective.tavily_api_key == ""
    personal = expect(first.put(MY_CONFIG, json={"api_key": "private-llm"})).json()
    assert personal["effective_source"] == "personal" and personal["tavily_effective_source"] == "none"
    search = expect(second.put(MY_CONFIG, json={"tavily_api_key": "private-search"})).json()
    assert search["effective_source"] == "none" and search["tavily_effective_source"] == "personal"
    assert expect(second.put(MY_CONFIG, json={"clear_tavily_key": True})).json()["tavily_effective_source"] == "none"


def test_personal_credentials_bypass_only_their_quotas(admin, members, monkeypatch):
    first, first_id = members[0]
    expect(admin[0].put(SHARED_CONFIG, json={"api_key": "shared-llm", "tavily_api_key": "shared-web"}))
    seen = []

    def post(url, *, json, timeout):
        seen.append(json["api_key"])
        return httpx.Response(200, json={"results": [
            {"title": "Example", "url": "https://example.com", "content": "A substantive study note with sufficient context for a usable search result. " * 4},
        ]}, request=httpx.Request("POST", url))

    monkeypatch.setattr(websearch.httpx, "post", post)
    session_id = new_chat(first, "BYOK")
    expect(send_message(first, session_id, "Use shared", web_search="fallback"))
    expect(send_message(first, session_id, "Shared exhausted"), 429)
    assert seen == ["shared-web"]
    expect(first.put(MY_CONFIG, json={"api_key": "personal-llm"}))
    expect(send_message(first, session_id, "Still answer"))
    expect(web_search(first), 429)
    expect(first.put(MY_CONFIG, json={"tavily_api_key": "personal-web"}))
    for _ in range(2):
        reply = expect(send_message(first, session_id, "Use personal", web_search="fallback"))
        assert reply.json()
        expect(web_search(first))
    assert seen == ["shared-web"] + ["personal-web"] * 4
    with db.SessionLocal() as session:
        override = build_user_llm_override(session, first_id)
        with bind_user_context(first_id, llm_override=override):
            assert research.reserve_usage(session, 0)
        assert auth_service.daily_usage(session, first_id) == {"chat": 1, "web": 1}


def test_account_deletion_removes_provider_secrets(admin, members):
    first, user_id = members[0]
    expect(first.put(MY_CONFIG, json={"api_key": "alice-key"}))
    with db.SessionLocal() as session:
        assert session.get(AuthUserSecret, user_id) is not None
    expect(admin[0].delete(f"/api/auth/users/{user_id}"))
    expect(first.get(MY_CONFIG), 401)
    with db.SessionLocal() as session:
        assert session.get(AuthUserSecret, user_id) is None


@pytest.mark.parametrize("server", [False], indirect=True)
def test_local_mode_uses_saved_key_in_llm_client(server, monkeypatch):
    client, _ = server
    expect(client.put(MY_CONFIG, json={"api_key": "local-personal", "model": "local-personal-model"}))
    assert expect(client.get(MY_CONFIG)).json()["effective_source"] == "personal"
    with db.SessionLocal() as session:
        override = build_user_llm_override(session, "local")
    monkeypatch.delenv("TESTING")
    with bind_user_context("local", llm_override=override):
        client_llm = llm.get_llm()
        assert client_llm.client.api_key == "local-personal"
        assert client_llm.model == "local-personal-model"
        client_llm.client.close()
    assert expect(client.delete(MY_CONFIG)).json()["effective_source"] == "none"


def test_custom_cloud_provider_connections_pin_public_https(admin, members, monkeypatch):
    first, user_id = members[0]
    expect(first.put(MY_CONFIG, json={"base_url": "http://models.example.com", "api_key": "byok"}), 422)
    expect(first.put(MY_CONFIG, json={
        "base_url": "https://models.example.com/v1", "api_key": "byok",
    }))
    with db.SessionLocal() as session:
        override = build_user_llm_override(session, user_id)
    address = "93.184.215.14"
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443)),
    ])
    seen = []

    def handle(_, request):
        request.read()
        seen.append((request.url.host, request.headers["host"], request.extensions["sni_hostname"]))
        assert request.headers["authorization"] == "Bearer byok"
        assert json.loads(request.content)["model"] == "deepseek-chat"
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    with bind_user_context(user_id, llm_override=override):
        client = llm.LLMClient()
        assert client.chat_with_usage([{"role": "user", "content": "hello"}])["content"] == "OK"
        client.client.close()
    assert seen == [(address, "models.example.com", "models.example.com")]
    address = "127.0.0.1"
    request = httpx.Request("POST", "https://models.example.com/v1/chat/completions")
    with pytest.raises(httpx.ConnectError):
        list(llm.public_provider_requests(request))
