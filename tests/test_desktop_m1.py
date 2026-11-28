import os
import socket
import sys

import pytest

from app import config
from app.config import get_settings, mask_secret, resolve_bundle_dir, resolve_runtime_root, write_env_updates
from app.llm import get_fast_llm
import desktop_main
from scripts import build_desktop


def test_mask_secret_and_env_preservation(tmp_path):
    assert mask_secret("") == ""
    assert mask_secret("short123") == "****"
    assert mask_secret("sk-1234567890abcdef") == "sk-****cdef"

    env_path = tmp_path / ".env"
    env_path.write_text("# 注释保留\nCUSTOM_FLAG=keep_me\nDEEPSEEK_API_KEY=old_key\n", encoding="utf-8")
    write_env_updates(
        {"DEEPSEEK_API_KEY": "sk-new-secret-9999", "DEEPSEEK_MODEL": "deepseek-chat"},
        env_path=env_path,
        sync_environ=False,
    )
    text = env_path.read_text(encoding="utf-8")
    assert "# 注释保留" in text
    assert "CUSTOM_FLAG=keep_me" in text
    assert "DEEPSEEK_API_KEY=sk-new-secret-9999" in text
    assert "DEEPSEEK_MODEL=deepseek-chat" in text


@pytest.mark.parametrize("newline", ["\r", "\n", "\r\n"])
def test_write_env_updates_rejects_newlines_before_modifying_file_or_environment(tmp_path, monkeypatch, newline):
    env_path = tmp_path / ".env"
    env_path.write_text("DEEPSEEK_API_KEY=file-key\n", encoding="utf-8")
    before = env_path.read_bytes()
    monkeypatch.setenv("DEEPSEEK_API_KEY", "process-key")

    with pytest.raises(ValueError, match="DEEPSEEK_MODEL 不能包含换行符"):
        write_env_updates({"DEEPSEEK_API_KEY": "replacement", "DEEPSEEK_MODEL": f"model{newline}EXTRA=1"}, env_path)

    assert env_path.read_bytes() == before
    assert os.environ["DEEPSEEK_API_KEY"] == "process-key"


@pytest.mark.parametrize("new_key", [None, "", "new-provider-key"])
def test_llm_config_base_url_change_replaces_or_clears_old_key(client, tmp_path, monkeypatch, new_key):
    temp_env = tmp_path / ".env"
    temp_env.write_text(
        "# keep this comment\nCUSTOM='unrelated\nvalue'\nDEEPSEEK_API_KEY=old-file-key\n"
        "export 'deepseek_api_key'=old-duplicate-key\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "ENV_FILE", temp_env)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "old-process-key")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    get_settings.cache_clear()
    body = {"base_url": "https://new-provider.example/v1", "model": "test-model"}
    if new_key is not None:
        body["api_key"] = new_key

    response = client.put("/api/system/llm-config", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["base_url"] == body["base_url"]
    assert response.json()["configured"] is bool(new_key)
    assert os.environ["DEEPSEEK_API_KEY"] == (new_key or "")
    text = temp_env.read_text(encoding="utf-8")
    assert "old-" not in text
    assert "# keep this comment\nCUSTOM='unrelated\nvalue'\n" in text
    monkeypatch.delenv("DEEPSEEK_API_KEY")
    get_settings.cache_clear()
    assert get_settings().deepseek_api_key == (new_key or "")
    get_settings.cache_clear()


def test_path_decoupling_frozen_and_override(tmp_path, monkeypatch):
    custom_data = tmp_path / "custom-data"
    monkeypatch.setenv("STUDY_AGENT_DATA_DIR", str(custom_data))
    assert resolve_runtime_root() == custom_data.resolve()
    monkeypatch.delenv("STUDY_AGENT_DATA_DIR", raising=False)

    fake_meipass = tmp_path / "meipass"
    fake_exe_dir = tmp_path / "app_dir"
    fake_appdata = tmp_path / "localappdata"
    fake_meipass.mkdir()
    fake_exe_dir.mkdir()
    fake_appdata.mkdir()

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe_dir / "AI-learner.exe"))
    monkeypatch.setenv("LOCALAPPDATA", str(fake_appdata))

    assert resolve_bundle_dir() == fake_meipass.resolve()
    assert resolve_runtime_root() == (fake_appdata / "AI-learner").resolve()

    (fake_exe_dir / "portable.flag").write_text("portable=1\n", encoding="utf-8")
    assert resolve_runtime_root() == fake_exe_dir.resolve()


def test_llm_config_endpoints_and_single_key_vision(client, tmp_path, monkeypatch):
    temp_env = tmp_path / ".env"
    monkeypatch.setattr(config, "ENV_FILE", temp_env)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("VISION_MODEL", raising=False)
    get_settings.cache_clear()

    initial = client.get("/api/system/llm-config")
    assert initial.status_code == 200
    assert initial.json()["configured"] is False

    saved = client.put("/api/system/llm-config", json={
        "api_key": "sk-deepseek-v4-secret-8888",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-v4",
        "vision_enabled": True,
        "tavily_api_key": "tvly-search-key-7777",
    })
    assert saved.status_code == 200
    payload = saved.json()
    assert payload["configured"] is True
    assert payload["api_key_masked"] == "sk-****8888"
    assert "sk-deepseek-v4-secret-8888" not in saved.text
    assert payload["model"] == "deepseek-v4"
    assert payload["vision_enabled"] is True
    assert payload["vision_model"] == "deepseek-v4"
    assert payload["tavily_configured"] is True
    assert payload["tavily_key_masked"] == "tvl****7777"

    # Empty api_key preserves existing saved key while updating other fields
    updated = client.put("/api/system/llm-config", json={
        "api_key": "",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-chat",
        "vision_enabled": False,
    })
    assert updated.status_code == 200
    assert updated.json()["configured"] is True
    assert updated.json()["api_key_masked"] == "sk-****8888"
    assert updated.json()["vision_enabled"] is False
    assert updated.json()["vision_model"] == ""

    # Clear key explicitly
    cleared = client.put("/api/system/llm-config", json={
        "clear_api_key": True,
        "clear_tavily_key": True,
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-chat",
        "vision_enabled": False,
    })
    assert cleared.status_code == 200
    assert cleared.json()["configured"] is False
    assert cleared.json()["tavily_configured"] is False

    invalid = client.put("/api/system/llm-config", json={
        "base_url": "ftp://invalid.example",
        "model": "deepseek-chat",
        "vision_enabled": False,
    })
    assert invalid.status_code == 422


@pytest.mark.parametrize("use_runtime_env", [False, True])
def test_llm_config_fast_model_save_and_clear(client, tmp_path, monkeypatch, use_runtime_env):
    env_file = tmp_path / ".env"
    runtime_env = tmp_path / "data" / "runtime.env"
    env_file.write_text("DEEPSEEK_FAST_MODEL=legacy-fast\n", encoding="utf-8")
    if use_runtime_env:
        runtime_env.parent.mkdir()
        runtime_env.touch()
    monkeypatch.setattr(config, "BUNDLE_DIR", tmp_path)
    monkeypatch.setattr(config, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(config, "ENV_FILE", env_file)
    monkeypatch.setattr(config, "DATA_ENV_FILE", runtime_env)
    for key in config.MANAGED_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("TESTING")
    get_settings.cache_clear()

    path = "/api/system/llm-config"
    body = {"api_key": "offline-key", "model": "main-model"}
    target = runtime_env if use_runtime_env else env_file
    try:
        for fast_model, stored in (("  custom-fast  ", "custom-fast"), ("", "")):
            saved = client.put(path, json={**body, "fast_model": fast_model})
            assert saved.status_code == 200, saved.text
            assert saved.json()["fast_model"] == stored
            assert f"DEEPSEEK_FAST_MODEL={stored}" in target.read_text(encoding="utf-8").splitlines()

            get_settings.cache_clear()
            loaded = client.get(path)
            assert loaded.status_code == 200, loaded.text
            assert loaded.json()["fast_model"] == stored
            assert get_fast_llm().model == (stored or body["model"])

        before = target.read_bytes()
        invalid = client.put(path, json={**body, "fast_model": "model\nEXTRA=1"})
        assert invalid.status_code == 422, invalid.text
        assert target.read_bytes() == before
    finally:
        get_settings.cache_clear()


def test_desktop_port_and_packaging_command():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
        occupied.bind(("127.0.0.1", 0))
        busy_port = occupied.getsockname()[1]
        assigned = desktop_main.find_free_port("127.0.0.1", preferred=busy_port)
        assert assigned > 0

    cmd = build_desktop.build_pyinstaller_command(onefile=False, console=False, name="AI-learner")
    joined = " ".join(cmd)
    assert "PyInstaller" in joined
    assert "desktop_main.py" in joined
    assert "frontend/dist" in joined
    assert "cet_words.json" in joined
