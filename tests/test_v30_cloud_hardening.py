"""Tests for v3.0 cloud pre-launch security and operational hardening."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app import config as app_config
from backend.app.main import create_app
from backend.app.services.auth_service import bootstrap_cloud_auth


def test_bootstrap_rejects_placeholder_secrets(monkeypatch, tmp_path):
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("AUTH_SECRET_KEY", "CHANGE_ME_32_BYTE_HEX_SECRET")
    monkeypatch.setenv("ADMIN_PASSWORD", "StrongPass123!")
    app_config.get_settings.cache_clear()
    try:
        with pytest.raises(ValueError, match="AUTH_SECRET_KEY"):
            bootstrap_cloud_auth(None)  # type: ignore[arg-type]
    finally:
        app_config.get_settings.cache_clear()


def test_cloud_mode_disables_openapi_and_redacts_health(monkeypatch, tmp_path):
    db_file = tmp_path / "cloud_hardening.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("AUTH_SECRET_KEY", "a" * 64)
    monkeypatch.setenv("TASK_TOKEN_SECRET", "b" * 64)
    monkeypatch.setenv("ADMIN_PASSWORD", "StrongPass123!")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-chat")
    app_config.get_settings.cache_clear()
    try:
        app = create_app(dist_dir=tmp_path / "no-dist")
        with TestClient(app) as client:
            assert client.get("/docs").status_code == 404
            assert client.get("/openapi.json").status_code == 404
            res = client.get("/api/health")
            assert res.status_code == 200
            body = res.json()
            assert body["status"] == "ok"
            assert body["db"] == "ok"
            assert body["llm"]["model"] == ""
            assert body["embeddings"]["model"] == ""
    finally:
        app_config.get_settings.cache_clear()


def test_write_env_updates_falls_back_to_data_env_when_readonly(monkeypatch, tmp_path):
    ro_env = tmp_path / ".env"
    ro_env.write_text("DEEPSEEK_MODEL=old\n", encoding="utf-8")
    data_env = tmp_path / "data" / "runtime.env"
    monkeypatch.setattr(app_config, "ENV_FILE", ro_env)
    monkeypatch.setattr(app_config, "DATA_ENV_FILE", data_env)
    monkeypatch.setattr(app_config.os, "access", lambda path, mode: False)

    written = app_config.write_env_updates({"DEEPSEEK_MODEL": "deepseek-chat"}, sync_environ=False)
    assert written == data_env
    assert "DEEPSEEK_MODEL=deepseek-chat" in data_env.read_text(encoding="utf-8")
