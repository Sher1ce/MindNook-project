"""用户数据导出 / 导入：包结构、密钥排除、版本/路径/大小校验、备份与回滚。"""

from __future__ import annotations

import hashlib
import io
import json
import re
import sqlite3
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import db
from app.config import get_settings
from app.main import app
from app.models import Subject
from app.services.materials import data_portability as service
from app.services.materials import documents


@pytest.fixture
def data_env(tmp_path, monkeypatch):
    """生产同构目录：<tmp>/data/study.db + <tmp>/data/uploads。"""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    engine = db.make_engine(f"sqlite:///{(data_dir / 'study.db').as_posix()}")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(
        db, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False)
    )
    monkeypatch.setattr(documents, "STORAGE_ROOT", tmp_path)
    with TestClient(app) as test_client:
        yield test_client, data_dir
    engine.dispose()


def _seed(client, data_dir):
    subject = client.post("/api/subjects", json={"name": "数学"}).json()
    document = client.post(
        "/api/documents/text",
        json={
            "title": "材料力学",
            "text": "# 应力集中\n" + "应力集中是局部应力增大的现象，弹性材料遵循胡克定律。" * 60,
            "tags": ["力学"],
        },
    )
    assert document.status_code == 200, document.text
    document = document.json()
    upload_dir = data_dir / "uploads" / "资料"
    upload_dir.mkdir(parents=True)
    (upload_dir / "note.txt").write_text("原始资料：应力集中讲义", encoding="utf-8")
    return subject, document


def _export(client):
    response = client.post("/api/data/export")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    return response.content


def _zip_payload(data: bytes):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        payload = {
            name: archive.read(name)
            for name in names
            if not name.endswith("/")
        }
        manifest = json.loads(payload["manifest.json"])
    return payload, manifest, names


def _rebuild_package(
    data: bytes,
    *,
    changes: dict[str, bytes] | None = None,
    manifest_updates: dict | None = None,
) -> bytes:
    """替换包内文件并重算 entries/SHA-256，用于构造边界测试包。"""
    payload, manifest, _ = _zip_payload(data)
    payload.pop("manifest.json")
    for name, content in (changes or {}).items():
        if content is None:
            payload.pop(name, None)
        else:
            payload[name] = content
    updated = json.loads(json.dumps(manifest))
    if manifest_updates:
        updated.update(manifest_updates)
    entries = []
    for name, content in payload.items():
        entries.append({
            "path": name,
            "size": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
        })
    updated["entries"] = entries
    updated["file_count"] = len(entries)
    updated["uploads_file_count"] = sum(
        1 for entry in entries if entry["path"].startswith("uploads/")
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(updated, ensure_ascii=False))
        for name, content in payload.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _post_import(client, data: bytes, confirm: bool = True):
    return client.post(
        "/api/data/import",
        files={"file": ("data.zip", data, "application/zip")},
        data={"confirm": "true" if confirm else "false"},
    )


def _read_db(path: Path):
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _state(data_dir: Path) -> dict:
    db_path = data_dir / "study.db"
    connection = _read_db(db_path)
    try:
        subjects = [row[0] for row in connection.execute(
            "SELECT name FROM subjects WHERE user_id='local' ORDER BY name"
        )]
        documents = [row[0] for row in connection.execute(
            "SELECT title FROM documents WHERE user_id='local' ORDER BY title"
        )]
        chunks = connection.execute(
            "SELECT count(*) FROM chunks WHERE user_id='local'"
        ).fetchone()[0]
        chunk_sample = connection.execute(
            "SELECT text FROM chunks WHERE user_id='local' ORDER BY document_id, ordinal LIMIT 1"
        ).fetchone()
        other_subjects = [row[0] for row in connection.execute(
            "SELECT name FROM subjects WHERE user_id='other' ORDER BY name"
        )]
    finally:
        connection.close()
    uploads = {
        path.relative_to(data_dir / "uploads").as_posix(): path.read_bytes()
        for path in (data_dir / "uploads").rglob("*")
        if path.is_file()
    } if (data_dir / "uploads").is_dir() else {}
    return {
        "subjects": subjects,
        "documents": documents,
        "chunks": chunks,
        "chunk_sample": chunk_sample[0] if chunk_sample else None,
        "other_subjects": other_subjects,
        "uploads": uploads,
    }


def _import_backups(data_dir: Path) -> list[Path]:
    return sorted((data_dir / "backups").glob("import-*"))


# --------------------------------------------------------------------------- #
# 导出
# --------------------------------------------------------------------------- #
def test_export_info_and_zip_structure_excludes_secrets(data_env, monkeypatch):
    client, data_dir = data_env
    _seed(client, data_dir)
    monkeypatch.setattr(get_settings(), "deepseek_api_key", "sk-test-EXPORT-SECRET-123")
    monkeypatch.setattr(get_settings(), "tavily_api_key", "tvly-test-SECRET-456")

    info = client.get("/api/data/export/info")
    assert info.status_code == 200, info.text
    info = info.json()
    assert set(info) >= {
        "db_size", "uploads_size", "document_count", "subject_count",
        "app_version", "can_export",
    }
    assert info["document_count"] == 1
    assert info["subject_count"] == 1
    assert info["db_size"] > 0
    assert info["uploads_size"] > 0
    assert info["can_export"] is True
    assert info["app_version"] == service.APP_VERSION

    payload, manifest, names = _zip_payload(_export(client))
    assert {"manifest.json", "study.db", "config.json"} <= set(names)
    assert "uploads/资料/note.txt" in names
    assert "uploads/" in names
    assert set(manifest) >= {"app_version", "schema_version", "exported_at", "counts"}
    assert manifest["schema_version"] == service.SCHEMA_VERSION
    assert manifest["counts"]["documents"] == 1
    assert manifest["counts"]["subjects"] == 1
    upload_files = [path for path in (data_dir / "uploads").rglob("*") if path.is_file()]
    assert manifest["counts"]["uploads_files"] == len(upload_files)
    assert manifest["file_count"] == len(manifest["entries"])

    # 数据库快照可独立打开且完整。
    snapshot = data_dir / "exported.db"
    snapshot.write_bytes(payload["study.db"])
    connection = _read_db(snapshot)
    try:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("SELECT count(*) FROM documents").fetchone()[0] == 1
    finally:
        connection.close()

    # 密钥绝不能出现在包内任何文本/JSON 条目里，更不允许整个包字节包含密钥值。
    for name in ("manifest.json", "config.json", "uploads/资料/note.txt"):
        text = payload[name].decode("utf-8")
        assert not re.search(r"api[_-]?key|token|secret|password|credential", text, re.I)
    entire_package = b"".join(payload.values())
    assert b"sk-test-EXPORT-SECRET-123" not in entire_package
    assert b"tvly-test-SECRET-456" not in entire_package
    config = json.loads(payload["config.json"])
    service._assert_no_secret_fields(config)
    assert "theme" in config and "profile" in config


def test_export_info_counts_are_isolated_by_default_user(data_env):
    client, data_dir = data_env
    _seed(client, data_dir)
    with db.SessionLocal() as session:
        session.add(Subject(user_id="other", name="别人的科目"))
        session.commit()

    info = client.get("/api/data/export/info").json()
    assert info["subject_count"] == 1
    assert info["document_count"] == 1

    _, manifest, _ = _zip_payload(_export(client))
    assert manifest["counts"]["subjects"] == 1


# --------------------------------------------------------------------------- #
# 导入成功与备份
# --------------------------------------------------------------------------- #
def test_import_restores_db_uploads_and_creates_backup(data_env):
    client, data_dir = data_env
    _seed(client, data_dir)
    original = _state(data_dir)
    package = _export(client)

    # 导出后制造差异：新增学科、新增资料。
    client.post("/api/subjects", json={"name": "物理"})
    (data_dir / "uploads" / "资料" / "extra.txt").write_text("导出后新增", encoding="utf-8")
    assert _state(data_dir) != original

    response = _post_import(client, package, confirm=True)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["ok"] is True and result["confirmed"] is True
    assert result["counts_match"] is True
    assert result["migrations_run"] is True
    assert result["counts"] == {"subjects": 1, "documents": 1, "chunks": original["chunks"]}

    restored = _state(data_dir)
    assert restored == original

    backups = _import_backups(data_dir)
    assert len(backups) == 1
    backup_dir = backups[0]
    assert (backup_dir / "study.db").is_file()
    assert (backup_dir / "meta.json").is_file()
    assert (backup_dir / "source.zip").is_file()
    assert (backup_dir / "uploads" / "资料" / "extra.txt").is_file()
    meta = json.loads((backup_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["reason"] == "pre-import"
    assert meta["counts"]["subjects"] == 2

    listing = client.get("/api/data/backups").json()
    names = {item["name"] for item in listing["backups"]}
    assert backup_dir.name in names
    assert any(item["kind"] == "export" for item in listing["backups"])


def test_import_dry_run_validates_without_touching_data(data_env):
    client, data_dir = data_env
    _seed(client, data_dir)
    package = _export(client)
    client.post("/api/subjects", json={"name": "物理"})
    before = _state(data_dir)

    response = _post_import(client, package, confirm=False)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["dry_run"] is True and result["valid"] is True
    assert result["confirmed"] is False
    assert _state(data_dir) == before
    assert _import_backups(data_dir) == []


@pytest.mark.parametrize(
    "member_name",
    ["../evil.txt", "/tmp/evil.txt", "C:/evil.txt", "uploads/../../evil.txt"],
)
def test_import_rejects_path_traversal(data_env, tmp_path, member_name):
    client, _ = data_env
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("manifest.json", "{}")
        archive.writestr(member_name, b"pwned")
    response = _post_import(client, buffer.getvalue(), confirm=False)
    assert response.status_code == 400, response.text
    assert "路径" in response.json()["detail"]
    assert not (tmp_path / "evil.txt").exists()


def test_import_rejects_newer_schema_and_newer_app_version(data_env):
    client, data_dir = data_env
    _seed(client, data_dir)
    package = _export(client)

    newer_schema = _rebuild_package(package, manifest_updates={"schema_version": 99})
    response = _post_import(client, newer_schema, confirm=False)
    assert response.status_code == 400
    assert "版本过高" in response.json()["detail"]

    newer_app = _rebuild_package(package, manifest_updates={"app_version": "Beta 99.0"})
    response = _post_import(client, newer_app, confirm=False)
    assert response.status_code == 400
    assert "更高版本" in response.json()["detail"]

    older_app = _rebuild_package(package, manifest_updates={"app_version": "Beta 1.0"})
    response = _post_import(client, older_app, confirm=False)
    assert response.status_code == 200, response.text
    assert response.json()["valid"] is True


def test_import_low_version_runs_migration(data_env):
    client, data_dir = data_env
    _seed(client, data_dir)
    package = _export(client)
    payload, _, _ = _zip_payload(package)
    old_db = data_dir / "old.db"
    old_db.write_bytes(payload["study.db"])
    connection = sqlite3.connect(old_db)
    try:
        connection.execute("ALTER TABLE documents DROP COLUMN warnings")
        connection.commit()
        columns = {row[1] for row in connection.execute("PRAGMA table_info(documents)")}
        assert "warnings" not in columns
    finally:
        connection.close()
    rebuilt = _rebuild_package(
        package,
        changes={"study.db": old_db.read_bytes()},
        manifest_updates={"app_version": "Beta 1.0"},
    )

    response = _post_import(client, rebuilt, confirm=True)
    assert response.status_code == 200, response.text
    assert response.json()["migrations_run"] is True
    connection = _read_db(data_dir / "study.db")
    try:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(documents)")}
    finally:
        connection.close()
    assert "warnings" in columns


def test_import_rejects_oversize_zip_and_uncompressed_bomb(data_env, monkeypatch):
    client, data_dir = data_env
    _seed(client, data_dir)
    package = _export(client)

    with monkeypatch.context() as patch:
        patch.setattr(service, "MAX_ZIP_BYTES", 512)
        response = _post_import(client, b"x" * 4096, confirm=False)
        assert response.status_code == 413
        assert "上限" in response.json()["detail"]

    with monkeypatch.context() as patch:
        patch.setattr(service, "MAX_UNCOMPRESSED_BYTES", 64)
        response = _post_import(client, package, confirm=False)
        assert response.status_code == 413
        assert "解压后" in response.json()["detail"]


def test_import_rejects_secret_config(data_env, caplog):
    client, data_dir = data_env
    _seed(client, data_dir)
    package = _export(client)
    secret_config = json.dumps({"theme": "dark", "api_key": "sk-leaked"}).encode("utf-8")
    rebuilt = _rebuild_package(package, changes={"config.json": secret_config})
    response = _post_import(client, rebuilt, confirm=False)
    assert response.status_code == 400
    assert "敏感字段" in response.json()["detail"]
    assert "data_package_rejected" in caplog.text and "敏感字段" in caplog.text
    assert "sk-leaked" not in caplog.text


def test_import_lock_rejects_concurrent_import_and_export(data_env):
    client, data_dir = data_env
    _seed(client, data_dir)
    package = _export(client)

    with service.operation_lock():
        info = client.get("/api/data/export/info").json()
        assert info["can_export"] is False and info["busy"] is True
        response = _post_import(client, package, confirm=True)
        assert response.status_code == 409
        assert "正在" in response.json()["detail"]
        assert client.post("/api/data/export").status_code == 409

    response = _post_import(client, package, confirm=False)
    assert response.status_code == 200


def test_failed_import_rolls_back_to_pre_import_state(data_env, monkeypatch):
    client, data_dir = data_env
    _seed(client, data_dir)
    package = _export(client)
    client.post("/api/subjects", json={"name": "物理"})
    (data_dir / "uploads" / "资料" / "after.txt").write_text("导入前存在", encoding="utf-8")
    before = _state(data_dir)

    def broken_migrations():
        raise RuntimeError("模拟迁移失败")

    monkeypatch.setattr(service, "_run_migrations", broken_migrations)
    response = _post_import(client, package, confirm=True)
    assert response.status_code == 500, response.text
    detail = response.json()["detail"]
    assert "已回滚" in detail and "导入前备份" in detail
    assert _state(data_dir) == before

    backups = _import_backups(data_dir)
    assert len(backups) == 1
    assert (backups[0] / "study.db").is_file()
    assert (backups[0] / "uploads" / "资料" / "after.txt").is_file()


def test_backups_listing_and_restore_by_name(data_env):
    client, data_dir = data_env
    _seed(client, data_dir)
    original = _state(data_dir)
    _export(client)
    client.post("/api/subjects", json={"name": "物理"})
    mutated = _state(data_dir)
    assert mutated != original

    listing = client.get("/api/data/backups").json()
    export_item = next(item for item in listing["backups"] if item["kind"] == "export")
    assert export_item["restorable"] is True
    assert export_item["app_version"] == service.APP_VERSION

    dry = client.post(f"/api/data/backups/{export_item['name']}/restore", params={"confirm": "false"})
    assert dry.status_code == 200, dry.text
    assert dry.json()["dry_run"] is True
    assert _state(data_dir) == mutated

    response = client.post(
        f"/api/data/backups/{export_item['name']}/restore", params={"confirm": "true"}
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["ok"] is True and result["source"].startswith("backup:")
    assert _state(data_dir) == original
    assert _import_backups(data_dir), "恢复前也必须自动备份当前数据"


def test_restore_rejects_unknown_or_traversal_backup_name(data_env):
    client, _ = data_env
    assert client.post("/api/data/backups/not-exists/restore", params={"confirm": "true"}).status_code == 404
    response = client.post("/api/data/backups/..%2Fstudy.db/restore", params={"confirm": "true"})
    assert response.status_code in {400, 404}


def test_import_preserves_other_users_rows(data_env):
    """包内数据库是全量备份；接口统计仍按 default_user_id 隔离。"""
    client, data_dir = data_env
    _seed(client, data_dir)
    with db.SessionLocal() as session:
        session.add(Subject(user_id="other", name="别人的科目"))
        session.commit()
    package = _export(client)
    client.post("/api/subjects", json={"name": "物理"})

    response = _post_import(client, package, confirm=True)
    assert response.status_code == 200, response.text
    assert _state(data_dir)["other_subjects"] == ["别人的科目"]
    assert client.get("/api/data/export/info").json()["subject_count"] == 1
