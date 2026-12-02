"""Tests for v3.0 cloud pre-launch security and operational hardening."""
from __future__ import annotations

import builtins
import errno
from pathlib import Path

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import config as app_config, db
from app.main import create_app
from app.services.platform.auth_service import COOKIE_NAME, bootstrap_cloud_auth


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
    engine = db.make_engine(f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("AUTH_SECRET_KEY", "a" * 64)
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "false")
    monkeypatch.setenv("AUTH_TRUST_PROXY", "false")
    monkeypatch.setenv("TASK_TOKEN_SECRET", "b" * 64)
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "StrongPass123!")
    monkeypatch.setenv("INITIAL_INVITE_CODE", "")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-chat")
    monkeypatch.setenv("EMBEDDING_MODEL", "test-embedding-model")
    monkeypatch.setattr(app_config, "DATA_ENV_FILE", tmp_path / "runtime.env")
    app_config.get_settings.cache_clear()
    try:
        app = create_app(dist_dir=tmp_path / "no-dist")
        with TestClient(app, headers={"Origin": "http://testserver"}) as client:
            assert client.get("/docs").status_code == 404
            assert client.get("/openapi.json").status_code == 404

            def assert_models(llm="", embedding=""):
                response = client.get("/api/health")
                assert response.status_code == 200
                body = response.json()
                assert body["status"] == body["db"] == "ok"
                assert body["llm"]["model"] == llm
                assert body["embeddings"]["model"] == embedding

            assert_models()
            login = client.post("/api/auth/login", json={"username": "admin", "password": "StrongPass123!"})
            assert login.status_code == 200
            token = login.cookies[COOKIE_NAME]
            assert_models("deepseek-chat", "test-embedding-model")
            invites = client.get("/api/auth/invites")
            assert invites.status_code == 200
            assert invites.json() == []

            encoded, signature = token.split(".")
            first = "B" if signature[0] == "A" else "A"
            client.cookies.clear()
            client.cookies.set(COOKIE_NAME, f"{encoded}.{first}{signature[1:]}")
            assert_models()

            client.cookies.set(COOKIE_NAME, token)
            assert client.post("/api/auth/logout").status_code == 200
            client.cookies.clear()
            client.cookies.set(COOKIE_NAME, token)
            assert_models()
    finally:
        app_config.get_settings.cache_clear()
        engine.dispose()


def test_write_env_updates_falls_back_to_data_env_when_readonly(monkeypatch, tmp_path):
    ro_env = tmp_path / ".env"
    ro_env.write_text("DEEPSEEK_MODEL=old\n", encoding="utf-8")
    data_env = tmp_path / "data" / "runtime.env"
    monkeypatch.setattr(app_config, "ENV_FILE", ro_env)
    monkeypatch.setattr(app_config, "DATA_ENV_FILE", data_env)
    monkeypatch.setattr(app_config.os, "access", lambda path, mode: False)
    monkeypatch.setenv("DEEPSEEK_MODEL", "compose-default")

    try:
        written = app_config.write_env_updates({"DEEPSEEK_MODEL": "saved-model"}, sync_environ=False)
        assert written == data_env
        assert app_config.get_settings().deepseek_model == "saved-model"

        # Continue updating the active file even if .env becomes writable.
        monkeypatch.setattr(app_config.os, "access", lambda path, mode: True)
        written = app_config.write_env_updates({"VISION_MODEL": ""}, sync_environ=False)
        assert written == data_env
        assert ro_env.read_text(encoding="utf-8") == "DEEPSEEK_MODEL=old\n"
        assert dotenv_values(data_env) == {"DEEPSEEK_MODEL": "saved-model", "VISION_MODEL": ""}
    finally:
        app_config.get_settings.cache_clear()


def test_reload_skips_unreadable_dotenv_and_prioritizes_managed_runtime_values(monkeypatch, tmp_path):
    bundle_dir = tmp_path / "bundle"
    bundle_dir.mkdir()
    bundle_env = bundle_dir / ".env"
    bundle_env.write_text("EMBEDDING_MODEL=bundled-embedding\n", encoding="utf-8")
    unreadable_env = tmp_path / ".env"
    unreadable_env.write_text("DEEPSEEK_MODEL=unreadable-model\n", encoding="utf-8")
    data_env = tmp_path / "runtime.env"
    data_env.write_text("deepseek_model=saved-model\nVISION_MODEL=\nAUTH_ENABLED=false\n", encoding="utf-8")
    monkeypatch.setattr(app_config, "BUNDLE_DIR", bundle_dir)
    monkeypatch.setattr(app_config, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(app_config, "ENV_FILE", unreadable_env)
    monkeypatch.setattr(app_config, "DATA_ENV_FILE", data_env)
    monkeypatch.setenv("DEEPSEEK_MODEL", "compose-default")
    monkeypatch.setenv("VISION_MODEL", "compose-vision")
    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    real_open = builtins.open

    def permission_checked_open(file, *args, **kwargs):
        if file == unreadable_env:
            raise PermissionError(errno.EACCES, "Permission denied", file)
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", permission_checked_open)
    try:
        app_config.get_settings.cache_clear()
        settings = app_config.get_settings()
        assert settings.deepseek_model == "saved-model"
        assert settings.vision_model == ""
        assert settings.auth_enabled is True
        assert settings.embedding_model == "bundled-embedding"
    finally:
        app_config.get_settings.cache_clear()


def test_cloud_deployment_defaults():
    root = Path(__file__).resolve().parents[1]
    assert dotenv_values(root / ".env.cloud.example")["INITIAL_INVITE_CODE"] == ""
    compose = (root / "docker-compose.yml").read_text(encoding="utf-8")
    assert "env_file: .env" in compose
    assert ":/app/.env" not in compose
