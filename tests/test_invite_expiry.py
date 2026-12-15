"""Tests for configurable and editable invite code expiration."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest

from app import config, db
from app.main import create_app
from app.services.platform import auth_admin


@pytest.fixture
def admin_client(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    db_url = f"sqlite:///{(data_dir / 'invite-test.db').as_posix()}"
    config.get_settings.cache_clear()
    with monkeypatch.context() as patch:
        for name, value in {
            "AUTH_ENABLED": "true",
            "AUTH_SECRET_KEY": "invite-test-secret",
            "AUTH_COOKIE_SECURE": "false",
            "AUTH_TRUST_PROXY": "false",
            "ADMIN_USERNAME": "invite_admin",
            "ADMIN_PASSWORD": "Admin-test-password",
            "INITIAL_INVITE_CODE": "",
            "DEFAULT_USER_ID": "local",
            "DATABASE_URL": db_url,
        }.items():
            patch.setenv(name, value)
        patch.setattr(config, "ROOT_DIR", tmp_path)
        patch.setattr(config, "BUNDLE_DIR", tmp_path)
        patch.setattr(config, "ENV_FILE", env_file)
        config.get_settings.cache_clear()
        with TestClient(create_app()) as client:
            res = client.post(
                "/api/auth/login",
                json={"username": "invite_admin", "password": "Admin-test-password"},
                headers={"Origin": "http://testserver"},
            )
            assert res.status_code == 200
            yield client
    config.get_settings.cache_clear()
    db.engine.dispose()


def test_update_invite_expiry_uses_and_permanent(admin_client: TestClient):
    headers = {"Origin": "http://testserver"}
    future = (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat()
    created = admin_client.post(
        "/api/auth/invites",
        json={"code": "JUDGE-2026", "label": "评委", "max_uses": 3, "expires_at": future},
        headers=headers,
    )
    assert created.status_code == 200
    assert created.json()["expires_at"] is not None

    # Extend to 48 hours and bump max_uses to 5
    extended = (datetime.now(timezone.utc) + timedelta(hours=48)).isoformat()
    patched = admin_client.patch(
        "/api/auth/invites/JUDGE-2026",
        json={"expires_at": extended, "max_uses": 5},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["max_uses"] == 5

    # Switch to permanent (expires_at=None)
    perm = admin_client.patch(
        "/api/auth/invites/JUDGE-2026",
        json={"expires_at": None},
        headers=headers,
    )
    assert perm.status_code == 200
    assert perm.json()["expires_at"] is None

    # Past expiration is rejected with 400
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    bad = admin_client.patch(
        "/api/auth/invites/JUDGE-2026",
        json={"expires_at": past},
        headers=headers,
    )
    assert bad.status_code == 400

    # Non-existent invite returns 404
    missing = admin_client.patch(
        "/api/auth/invites/NOT-EXIST",
        json={"expires_at": None},
        headers=headers,
    )
    assert missing.status_code == 404


def test_update_invite_rejects_max_uses_below_used_count(admin_client: TestClient):
    headers = {"Origin": "http://testserver"}
    created = admin_client.post(
        "/api/auth/invites",
        json={"code": "USED-CODE", "max_uses": 5},
        headers=headers,
    )
    assert created.status_code == 200

    # Redeem twice (use a separate login session after registering so admin_client stays admin)
    for idx in range(2):
        reg = admin_client.post(
            "/api/auth/register",
            json={"username": f"judge_{idx}", "password": "Judge-password-1", "invite_code": "USED-CODE"},
            headers=headers,
        )
        assert reg.status_code == 200

    relogin = admin_client.post(
        "/api/auth/login",
        json={"username": "invite_admin", "password": "Admin-test-password"},
        headers=headers,
    )
    assert relogin.status_code == 200

    with db.SessionLocal() as session:
        inv = auth_admin.list_invites(session)
        assert any(i["code"] == "USED-CODE" and i["used_count"] == 2 for i in inv)

    # Cannot shrink max_uses below used_count (2)
    too_low = admin_client.patch(
        "/api/auth/invites/USED-CODE",
        json={"max_uses": 1},
        headers=headers,
    )
    assert too_low.status_code == 400
