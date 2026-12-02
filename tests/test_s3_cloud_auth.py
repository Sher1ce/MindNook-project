import base64
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from functools import partial
from io import BytesIO
from threading import Barrier
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app import config, db
from app.routers.materials import search as router_search
from app.routers.system import system as router_system
from app.main import create_app
from app.models import LearningEvent
from app.services.agent import ai_tools, chat_images, workspace
from app.services.teaching import analogies
from app.services.platform import auth_admin, auth_service
from app.services.materials import documents
from app.services.review import retention
from app.services.platform.auth_context import bind_user_context

ORIGIN = "http://testserver"
COOKIE = "mn_session"
ADMIN = "test_admin"
ADMIN_PASSWORD = "Admin-test-password"
MEMBER_PASSWORD = "Member-test-password"


@pytest.fixture
def server(request, tmp_path, monkeypatch):
    enabled = getattr(request, "param", True)
    env_file = tmp_path / ".env"
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    db_url = f"sqlite:///{(data_dir / 'cloud-test.db').as_posix()}"

    config.get_settings.cache_clear()
    try:
        with monkeypatch.context() as patch:
            for name, value in {
                "AUTH_ENABLED": str(enabled),
                "AUTH_SECRET_KEY": "local-test-secret-only",
                "AUTH_COOKIE_SECURE": "false",
                "AUTH_TRUST_PROXY": "false",
                "ADMIN_USERNAME": ADMIN,
                "ADMIN_PASSWORD": ADMIN_PASSWORD,
                "INITIAL_INVITE_CODE": "",
                "DEFAULT_USER_ID": "local",
                "DATABASE_URL": db_url,
                "MEMBER_DAILY_CHAT_LIMIT": "1",
                "MEMBER_DAILY_WEB_LIMIT": "1",
                "EXAM_MODE_ENABLED": "false",
                "ORCHESTRATOR_ENABLED": "false",
            }.items():
                patch.setenv(name, value)
            patch.setattr(config, "ROOT_DIR", tmp_path)
            patch.setattr(config, "BUNDLE_DIR", tmp_path)
            patch.setattr(config, "ENV_FILE", env_file)
            patch.setattr(router_system, "ROOT_DIR", tmp_path)
            # Use the real writer without updating the process environment.
            for key in ("DEEPSEEK_API_KEY", "TAVILY_API_KEY", "DEEPSEEK_MODEL", "DEEPSEEK_BASE_URL", "VISION_MODEL"):
                patch.delenv(key, raising=False)
            patch.setattr(router_system, "write_env_updates", partial(config.write_env_updates, sync_environ=False))
            for module, attr in (
                (auth_admin, "ROOT_DIR"), (workspace, "ROOT_DIR"),
                (chat_images, "ROOT_DIR"), (documents, "STORAGE_ROOT"),
            ):
                patch.setattr(module, attr, tmp_path)
            patch.setattr(ai_tools, "_BUDGETS", {})
            patch.setattr(auth_service, "_attempts", {})
            patch.setattr(auth_service, "_pending", {})
            patch.setattr(auth_service, "_last_prune", 0.0)
            engine = db.make_engine(config.get_settings().resolved_database_url())
            patch.setattr(db, "engine", engine)
            patch.setattr(db, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
            try:
                app = create_app(dist_dir=tmp_path / "no-frontend")
                with ExitStack() as stack:
                    def new_client():
                        client = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})
                        stack.callback(client.close)
                        return client

                    client = stack.enter_context(new_client())
                    yield client, new_client
            finally:
                engine.dispose()
    finally:
        config.get_settings.cache_clear()


def expect(response, status=200):
    assert response.status_code == status, response.text
    return response


def login(client, username, password):
    response = expect(client.post("/api/auth/login", json={"username": username, "password": password}))
    assert response.cookies.get(COOKIE)
    payload = response.json()
    assert payload["authenticated"] is True
    assert payload["user"]["username"] == username
    return payload["user"]


def create_invite(admin, max_uses=1):
    return expect(admin.post("/api/auth/invites", json={"max_uses": max_uses})).json()["code"]


def register(client, username, code):
    return client.post("/api/auth/register", json={
        "username": username, "password": MEMBER_PASSWORD, "invite_code": code,
    })


@pytest.fixture
def admin(server):
    client, _ = server
    user = login(client, ADMIN, ADMIN_PASSWORD)
    assert user["role"] == "admin"
    return client, user["user_id"]


@pytest.fixture
def members(server, admin):
    _, new_client = server
    code = create_invite(admin[0], max_uses=2)
    accounts = []
    for username in ("member_a", "member_b"):
        client = new_client()
        response = expect(register(client, username, code))
        assert response.cookies.get(COOKIE)
        user = response.json()["user"]
        assert user["role"] == "member"
        accounts.append((client, user["user_id"]))
    return accounts


def new_chat(client, title, document_ids=()):
    return expect(client.post("/api/chat/sessions", json={
        "title": title, "document_ids": list(document_ids),
    })).json()["id"]


def send_message(client, session_id, content, **extra):
    return client.post(f"/api/chat/sessions/{session_id}/messages", json={"content": content, **extra})


def web_search(client):
    return client.post("/api/search/web", json={"query": "study materials"})


@pytest.mark.parametrize("server", [False], indirect=True)
def test_desktop_without_cookie(server):
    client, _ = server
    assert expect(client.get("/api/auth/status")).json() == {
        "auth_enabled": False, "authenticated": False, "user": None, "quota": None,
    }
    assert COOKIE not in client.cookies
    expect(client.get("/api/subjects"))


def test_cloud_requires_authentication(server):
    client, _ = server
    status = expect(client.get("/api/auth/status")).json()
    assert status["auth_enabled"] is True
    assert status["authenticated"] is False
    for path in ("/api/subjects", "/api/chat/sessions", "/api/workspace/files"):
        expect(client.get(path), 401)


def test_bootstrap_and_atomic_invite_redemption(server, admin):
    _, new_client = server
    admin_client, admin_id = admin
    status = expect(admin_client.get("/api/auth/status")).json()
    assert status["user"]["user_id"] == admin_id
    assert status["user"]["role"] == "admin"
    code = create_invite(admin_client)
    clients = [new_client(), new_client()]
    barrier = Barrier(2, timeout=5)

    def claim(index):
        barrier.wait()
        return register(clients[index], f"redeemer_{index}", code)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(claim, range(2)))
    assert sorted(result.status_code for result in results) == [200, 400]
    for client, response in zip(clients, results, strict=True):
        if response.status_code == 200:
            assert response.cookies.get(COOKIE)
            expect(client.get("/api/subjects"))
        else:
            assert COOKIE not in response.cookies
    invite = expect(admin_client.get("/api/auth/invites")).json()[0]
    assert invite["code"] == code
    assert invite["used_count"] == invite["max_uses"] == 1
    expect(register(new_client(), "late_redeemer", code), 400)
    revoked = create_invite(admin_client)
    expect(admin_client.delete(f"/api/auth/invites/{revoked}"))
    expect(register(new_client(), "revoked_redeemer", revoked), 400)


def test_logout_and_password_changes_revoke_sessions(server, admin, members):
    _, new_client = server
    member, user_id = members[0]

    def copy_session():
        stale = new_client()
        stale.cookies.set(COOKIE, member.cookies[COOKIE])
        expect(stale.get("/api/subjects"))
        return stale

    login(member, "member_a", MEMBER_PASSWORD)
    old = copy_session()
    expect(member.post("/api/auth/logout"))
    assert COOKIE not in member.cookies
    expect(old.get("/api/subjects"), 401)

    login(member, "member_a", MEMBER_PASSWORD)
    old = copy_session()
    updated_password = "Updated-test-password"
    expect(member.post("/api/auth/password", json={
        "old_password": MEMBER_PASSWORD, "new_password": updated_password,
    }))
    assert COOKIE not in member.cookies
    expect(old.get("/api/subjects"), 401)
    login(member, "member_a", updated_password)

    old = copy_session()
    reset_password = "Reset-test-password"
    expect(admin[0].patch(f"/api/auth/users/{user_id}", json={"new_password": reset_password}))
    expect(old.get("/api/subjects"), 401)
    expect(member.post("/api/auth/login", json={"username": "member_a", "password": updated_password}), 401)
    login(member, "member_a", reset_password)
    expect(member.get("/api/subjects"))


def test_csrf_and_sliding_login_window(server, admin, monkeypatch):
    client, _ = server
    expect(admin[0].post("/api/subjects", json={"name": "blocked"}, headers={"Origin": "https://other.invalid"}), 403)
    assert expect(admin[0].get("/api/subjects")).json() == []

    clock = SimpleNamespace(stamp=1_000.0)
    monkeypatch.setattr(auth_service, "time", SimpleNamespace(time=time.time, monotonic=lambda: clock.stamp))
    body = {"username": ADMIN, "password": "incorrect-password"}
    expect(client.post("/api/auth/login", json=body), 401)
    clock.stamp += 2
    for _ in range(9):
        expect(client.post("/api/auth/login", json=body), 401)
    blocked = expect(client.post("/api/auth/login", json=body), 429)
    assert int(blocked.headers["Retry-After"]) > 0
    # Only the first failure leaves the moving window here.
    clock.stamp += 299
    expect(client.post("/api/auth/login", json=body), 401)
    expect(client.post("/api/auth/login", json=body), 429)


def test_three_account_resource_isolation(admin, members):
    owners = [admin, *members]
    with BytesIO() as output:
        with Image.new("RGB", (2, 2), "white") as image:
            image.save(output, format="PNG")
        pixels = output.getvalue()
    data_url = "data:image/png;base64," + base64.b64encode(pixels).decode("ascii")
    resources = []
    for index, (client, _) in enumerate(owners):
        label = f"Study {index}"
        subject_id = expect(client.post("/api/subjects", json={"name": label})).json()["id"]
        document_id = expect(client.post("/api/documents/text", json={
            "subject_id": subject_id, "title": label, "text": f"Private study material {index}.",
        })).json()["id"]
        session_id = new_chat(client, label, [document_id])
        message = expect(send_message(client, session_id, label, images=[data_url])).json()["user_message"]
        for name in ("notes.md", f"private-{index}.md"):
            expect(client.put("/api/workspace/file", json={"path": name, "content": label}))
        resources.append((subject_id, document_id, session_id, message))

    for index, (client, _) in enumerate(owners):
        subject_id, document_id, session_id, message = resources[index]
        for path, own_id in (
            ("/api/subjects", subject_id), ("/api/documents", document_id), ("/api/chat/sessions", session_id),
        ):
            assert [item["id"] for item in expect(client.get(path)).json()] == [own_id]
        messages = expect(client.get(f"/api/chat/sessions/{session_id}/messages")).json()
        assert {item["role"] for item in messages} == {"user", "assistant"}
        assert next(item for item in messages if item["role"] == "user")["id"] == message["id"]
        assert expect(client.get(message["images"][0])).content == pixels
        assert expect(client.get("/api/workspace/files")).json()["files"] == ["notes.md", f"private-{index}.md"]
        assert expect(client.get("/api/workspace/file", params={"path": "notes.md"})).json()["content"] == f"Study {index}"

        for other, (subject, document, session, other_message) in enumerate(resources):
            if other == index:
                continue
            expect(client.patch(f"/api/subjects/{subject}", json={"name": "blocked"}), 404)
            expect(client.get(f"/api/documents/{document}"), 404)
            expect(client.get(f"/api/chat/sessions/{session}"), 404)
            expect(client.get(f"/api/chat/sessions/{session}/messages"), 404)
            expect(client.get(other_message["images"][0]), 404)
            expect(client.get("/api/workspace/file", params={"path": f"private-{other}.md"}), 404)


def test_ai_tool_budget_is_per_user(admin, members):
    path = "/api/ai/tools/get_review_due"
    body = {"budget_session_id": "same-budget-session"}
    first, second = (account[0] for account in members)
    for _ in range(8):
        assert expect(first.post(path, json=body)).json()["status"] == "empty"
    assert expect(first.post(path, json=body)).json()["reason_code"] == "BUDGET_EXCEEDED"
    for client in (admin[0], second):
        assert expect(client.post(path, json=body)).json()["status"] == "empty"


def test_admin_routes_and_member_config_redaction(admin, members):
    admin_client, _ = admin
    member, _ = members[0]
    path = "/api/system/llm-config"
    payload = {"model": "test-model", "api_key": "test-llm-secret", "tavily_api_key": "test-web-secret"}
    expect(member.put(path, json=payload), 403)
    config_admin = expect(admin_client.put(path, json=payload)).json()
    assert config_admin["can_edit"] is True
    assert config_admin["model"] == payload["model"]
    assert config_admin["api_key_masked"] and config_admin["tavily_key_masked"] and config_admin["data_dir"]
    config_member = expect(member.get(path)).json()
    assert config_member["can_edit"] is False
    for field in ("api_key_masked", "tavily_key_masked", "data_dir"):
        assert config_member[field] == ""

    for route in ("/api/system/orchestrator/stats", "/api/auth/invites", "/api/auth/users", "/api/auth/admin/overview"):
        expect(member.get(route), 403)
        expect(admin_client.get(route))
    expect(member.post("/api/data/export"), 403)
    exported = expect(admin_client.post("/api/data/export"))
    with ZipFile(BytesIO(exported.content)) as archive:
        assert {"manifest.json", "study.db", "config.json"} <= set(archive.namelist())


def test_daily_quotas_and_admin_overview(admin, members, monkeypatch):
    def search(query, max_results):
        return [{"title": query, "url": "https://example.invalid/", "snippet": "test", "score": 1.0}]

    monkeypatch.setattr(router_search, "search_web", search)
    admin_client, admin_id = admin
    (first, first_id), (second, second_id) = members
    document_id = expect(first.post("/api/documents/text", json={
        "title": "Notes", "text": "Local study notes.",
    })).json()["id"]
    first_chat = new_chat(first, "A", [document_id])
    expect(send_message(first, first_chat, "First"))
    expect(send_message(first, first_chat, "Blocked"), 429)
    assert len(expect(first.get(f"/api/chat/sessions/{first_chat}/messages")).json()) == 2
    expect(web_search(first))
    expect(web_search(first), 429)
    expect(send_message(second, new_chat(second, "B"), "Independent"))
    expect(web_search(second))
    admin_chat = new_chat(admin_client, "Admin")
    for _ in range(3):
        expect(send_message(admin_client, admin_chat, "Unlimited"))
        expect(web_search(admin_client))

    overview = expect(admin_client.get("/api/auth/admin/overview")).json()
    assert {field: overview["totals"][field] for field in (
        "users", "active_users", "documents", "chat_sessions", "chat_messages",
    )} == {"users": 3, "active_users": 3, "documents": 1, "chat_sessions": 3, "chat_messages": 10}
    stats = {row["user_id"]: row for row in overview["users"]}
    assert set(stats) == {first_id, second_id, admin_id}
    for user_id, expected in (
        (first_id, (1, 1, 1, 1, 2)), (second_id, (1, 1, 0, 1, 2)), (admin_id, (0, 0, 0, 1, 6)),
    ):
        row = stats[user_id]
        assert tuple(row[field] for field in (
            "daily_chat_used", "daily_web_used", "documents_count", "sessions_count", "messages_count",
        )) == expected
    assert stats[admin_id]["daily_chat_limit"] is None
    assert stats[admin_id]["daily_web_limit"] is None


def test_user_deletion_and_admin_guards(admin, members):
    admin_client, admin_id = admin
    first, first_id = members[0]
    admin_path = f"/api/auth/users/{admin_id}"
    expect(admin_client.delete(admin_path), 400)
    expect(admin_client.patch(admin_path, json={"role": "member"}), 400)
    expect(admin_client.patch(admin_path, json={"is_active": False}), 400)

    # Exercise the last-admin deletion guard beyond the earlier self-delete guard.
    # A request can retain an identity bound before the actor's admin role was revoked.
    with bind_user_context(first_id, "admin"), db.SessionLocal() as session:
        with pytest.raises(HTTPException) as denied:
            auth_admin.delete_user(session, admin_id)
        assert denied.value.status_code == 400

    expect(first.put("/api/workspace/file", json={"path": "member.md", "content": "member notes"}))
    expect(admin_client.delete(f"/api/auth/users/{first_id}"))
    assert first_id not in {row["user_id"] for row in expect(admin_client.get("/api/auth/users")).json()}
    expect(first.get("/api/subjects"), 401)
    expect(first.post("/api/auth/login", json={"username": "member_a", "password": MEMBER_PASSWORD}), 401)


def test_learning_event_idempotency_is_per_user(members):
    user_ids = {user_id for _, user_id in members}
    # Identical source inputs detect an event key that forgets the request owner.
    block = SimpleNamespace(id=None)
    analogy = SimpleNamespace(id="same-analogy", subject_id=None)
    with db.SessionLocal() as session:
        for user_id in user_ids:
            with bind_user_context(user_id):
                analogies.record_teaching_usage(session, block, [analogy])
                analogies.record_teaching_usage(session, block, [analogy])
        session.commit()
        events = session.scalars(select(LearningEvent).where(LearningEvent.kind == "note")).all()
        assert {event.user_id for event in events} == user_ids
        assert len(events) == len({event.idempotency_key for event in events}) == 2
    assert len({retention._wrong_source(user_id, None, None, "same-question", None) for user_id in user_ids}) == 2
