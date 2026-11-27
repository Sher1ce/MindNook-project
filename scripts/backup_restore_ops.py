"""Archive verification and low-level restore operations for backup_restore."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath


MANIFEST_NAME = "manifest.json"
DB_ENTRY = "db/study.db"
UPLOADS_DIR = "uploads"
MANIFEST_VERSION = 1
CHUNK_SIZE = 1024 * 1024


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(CHUNK_SIZE)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _check_zip_members(archive: zipfile.ZipFile) -> None:
    names = archive.namelist()
    if len(names) != len(set(names)):
        raise RuntimeError("ZIP 内存在重复条目，拒绝恢复")
    for info in archive.infolist():
        name = info.filename
        if "\\" in name:
            raise RuntimeError(f"ZIP 条目包含非法路径分隔符：{name}")
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts:
            raise RuntimeError(f"ZIP 条目越界：{name}")
        if not path.parts or path.parts[0] not in {MANIFEST_NAME, "db", UPLOADS_DIR}:
            raise RuntimeError(f"ZIP 含未知顶层条目：{name}")
        if stat.S_ISLNK(info.external_attr >> 16):
            raise RuntimeError(f"ZIP 含符号链接，拒绝恢复：{name}")


def _validate_manifest(manifest: dict) -> None:
    if not isinstance(manifest, dict):
        raise RuntimeError("manifest.json 不是对象")
    if manifest.get("manifest_version") != MANIFEST_VERSION:
        raise RuntimeError(f"不支持的 manifest 版本：{manifest.get('manifest_version')}")
    entries = manifest.get("entries")
    if not isinstance(entries, list) or not entries:
        raise RuntimeError("manifest.json 缺少 entries")
    if manifest.get("file_count") != len(entries):
        raise RuntimeError("manifest.json 的 file_count 与 entries 数量不一致")
    paths = [entry.get("path") for entry in entries]
    if len(paths) != len(set(paths)):
        raise RuntimeError("manifest.json 存在重复文件路径")
    db_entries = [entry for entry in entries if entry.get("path") == DB_ENTRY]
    if len(db_entries) != 1:
        raise RuntimeError("manifest.json 必须且只能包含一个 db/study.db")
    upload_entries = [entry for entry in entries if entry.get("path") != DB_ENTRY]
    for entry in entries:
        entry_path = PurePosixPath(str(entry.get("path", "")))
        if entry_path.is_absolute() or ".." in entry_path.parts:
            raise RuntimeError(f"manifest.json 含非法路径：{entry.get('path')}")
    if any(not str(entry.get("path", "")).startswith(f"{UPLOADS_DIR}/") for entry in upload_entries):
        raise RuntimeError("manifest.json 含未知文件路径")
    if manifest.get("uploads_file_count", len(upload_entries)) != len(upload_entries):
        raise RuntimeError("manifest.json 的 uploads_file_count 不一致")
    for entry in entries:
        digest = entry.get("sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise RuntimeError(f"manifest.json 中 SHA-256 非法：{entry.get('path')}")
        if not isinstance(entry.get("size"), int) or entry["size"] < 0:
            raise RuntimeError(f"manifest.json 中文件大小非法：{entry.get('path')}")


def _verify_stage(stage_dir: Path, manifest: dict, raw_manifest: bytes) -> None:
    manifest_path = stage_dir / MANIFEST_NAME
    if not manifest_path.is_file() or manifest_path.read_bytes() != raw_manifest:
        raise RuntimeError("暂存目录中的 manifest.json 与压缩包不一致")
    expected = {MANIFEST_NAME, *(entry["path"] for entry in manifest["entries"])}
    actual = {
        path.relative_to(stage_dir).as_posix()
        for path in stage_dir.rglob("*")
        if path.is_file()
    }
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        raise RuntimeError(f"解压文件清单不一致：缺少 {missing[:5]}，多出 {extra[:5]}")
    for entry in manifest["entries"]:
        path = stage_dir / entry["path"]
        if path.stat().st_size != entry["size"]:
            raise RuntimeError(f"文件大小校验失败：{entry['path']}")
        if sha256_file(path) != entry["sha256"]:
            raise RuntimeError(f"SHA-256 校验失败：{entry['path']}")


def _assert_db_writable(db_path: Path) -> None:
    if not db_path.exists():
        return
    connection = sqlite3.connect(db_path, timeout=10)
    try:
        connection.execute("PRAGMA busy_timeout=10000")
        connection.execute("BEGIN IMMEDIATE")
        connection.rollback()
    except sqlite3.Error as exc:
        raise RuntimeError(f"数据库当前不可写（可能仍有服务在运行，请先停止服务）：{exc}") from exc
    finally:
        connection.close()


def _swap_uploads(stage_dir: Path, uploads_dir: Path, backup_dir: Path) -> str | None:
    old_uploads: str | None = None
    if uploads_dir.exists():
        old_root = Path(tempfile.mkdtemp(prefix=".restore-old-", dir=backup_dir))
        old_path = old_root / UPLOADS_DIR
        try:
            os.replace(uploads_dir, old_path)
        except OSError as exc:
            raise RuntimeError(f"无法移动现有 uploads（可能被占用，请先停止服务）：{exc}") from exc
        old_uploads = str(old_path)
    staged_uploads = stage_dir / UPLOADS_DIR
    if staged_uploads.is_dir():
        shutil.move(str(staged_uploads), str(uploads_dir))
    else:
        uploads_dir.mkdir(parents=True, exist_ok=True)
    return old_uploads


def _restore_database(staged_db: Path, target_db: Path) -> None:
    target_db.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(f"{staged_db.resolve().as_uri()}?mode=ro", uri=True, timeout=20)
    target = None
    try:
        target = sqlite3.connect(target_db, timeout=20)
        target.execute("PRAGMA busy_timeout=20000")
        source.backup(target)
        target.commit()
        try:
            target.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass
        integrity = target.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise RuntimeError(f"恢复后数据库完整性校验失败：{integrity[0] if integrity else 'unknown'}")
    finally:
        if target is not None:
            target.close()
        source.close()
