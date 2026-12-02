"""用户数据导出：manifest 构建、SQLite 快照、uploads 收集与 ZIP 写入。"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path

from ...config import get_settings
from .data_common import (
    APP_VERSION,
    CONFIG_ENTRY,
    DB_ENTRY,
    MANIFEST_NAME,
    MANIFEST_VERSION,
    MAX_ZIP_BYTES,
    SCHEMA_VERSION,
    UPLOADS_DIR,
    DataPortabilityError,
    _current_db_path,
    _database_disk_size,
    _local_iso,
    _open_readonly,
    _runtime_attr,
    _scan_uploads,
    _snapshot_database,
    _unique_path,
    _uploads_stats,
    _user_counts,
    backups_dir,
    is_busy,
    operation_lock,
    sha256_file,
    uploads_dir,
)
from .data_guard import _assert_no_secret_fields


def _build_config(snapshot_db: Path) -> dict:
    """只导出白名单内的非敏感配置；环境变量与 API Key 永远不在此处。"""
    user_id = get_settings().default_user_id
    profile = {
        "goal": "期末",
        "level": "未设置",
        "preference": "先思路",
        "daily_minutes": 30,
    }
    review_daily_quota = 10
    quote_preferences = {"quote_categories": "all", "quote_enabled": True}
    connection = _open_readonly(snapshot_db)
    try:
        row = connection.execute(
            "SELECT goal, level, preference, daily_minutes FROM profiles WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if row:
            profile = {
                "goal": row[0], "level": row[1],
                "preference": row[2], "daily_minutes": row[3],
            }
        row = connection.execute(
            "SELECT review_daily_quota FROM user_settings WHERE user_id = ?", (user_id,)
        ).fetchone()
        if row and isinstance(row[0], int):
            review_daily_quota = row[0]
        row = connection.execute(
            "SELECT quote_categories, quote_enabled FROM quote_preferences WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if row:
            quote_preferences = {
                "quote_categories": row[0],
                "quote_enabled": bool(row[1]),
            }
    except sqlite3.Error:
        # 配置是锦上添花，旧库缺表不应阻断数据导出（数据库/上传资料仍完整）。
        pass
    finally:
        connection.close()
    config = {
        "app_version": APP_VERSION,
        "schema_version": SCHEMA_VERSION,
        "exported_at": _local_iso(),
        # 主题保存在前端 localStorage，后端无持久化字段；保留占位便于未来扩展。
        "theme": None,
        "profile": profile,
        "review_daily_quota": review_daily_quota,
        "quote_preferences": quote_preferences,
    }
    _assert_no_secret_fields(config)
    return config


# --------------------------------------------------------------------------- #
# 导出
# --------------------------------------------------------------------------- #
def export_info() -> dict:
    db_path = _current_db_path()
    if not db_path.is_file():
        raise DataPortabilityError("数据库不存在，无法导出", 400)
    user_id = get_settings().default_user_id
    counts = _user_counts(db_path, user_id)
    upload_count, uploads_bytes = _uploads_stats(uploads_dir())
    busy = is_busy()
    return {
        "db_size": _database_disk_size(db_path),
        "uploads_size": uploads_bytes,
        "document_count": counts["documents"],
        "subject_count": counts["subjects"],
        "app_version": APP_VERSION,
        "schema_version": SCHEMA_VERSION,
        "can_export": not busy,
        "busy": busy,
        "backup_dir": str(backups_dir()),
        "upload_file_count": upload_count,
        "chunk_count": counts["chunks"],
    }


def create_export_package() -> dict:
    """生成 ZIP 并保存到 data/backups/export-*.zip，返回下载所需摘要。"""
    started = time.perf_counter()
    with operation_lock():
        db_path = _current_db_path()
        if not db_path.is_file():
            raise DataPortabilityError("数据库不存在，无法导出", 400)
        backup_root = backups_dir()
        stage_dir = Path(tempfile.mkdtemp(prefix=".export-stage-", dir=backup_root))
        temp_zip = backup_root / f".export-tmp-{os.getpid()}-{time.time_ns()}.zip"
        try:
            snapshot_db = stage_dir / DB_ENTRY
            _snapshot_database(db_path, snapshot_db)
            user_id = get_settings().default_user_id
            counts = _user_counts(snapshot_db, user_id)
            upload_entries, upload_dirs, uploads_bytes = _scan_uploads(uploads_dir())
            config = _build_config(snapshot_db)
            _assert_no_secret_fields(config)
            config_path = stage_dir / CONFIG_ENTRY
            config_path.write_text(
                json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            db_entry = {
                "path": DB_ENTRY,
                "size": snapshot_db.stat().st_size,
                "sha256": sha256_file(snapshot_db),
            }
            config_entry = {
                "path": CONFIG_ENTRY,
                "size": config_path.stat().st_size,
                "sha256": sha256_file(config_path),
            }
            entries = [db_entry, config_entry, *upload_entries]
            manifest = {
                "manifest_version": MANIFEST_VERSION,
                "app_version": APP_VERSION,
                "schema_version": SCHEMA_VERSION,
                "exported_at": _local_iso(),
                "counts": {
                    "subjects": counts["subjects"],
                    "documents": counts["documents"],
                    "chunks": counts["chunks"],
                    "uploads_files": len(upload_entries),
                    "uploads_bytes": uploads_bytes,
                    "database_bytes": db_entry["size"],
                },
                "database": db_entry,
                "file_count": len(entries),
                "database_file_count": 1,
                "uploads_file_count": len(upload_entries),
                "total_bytes": sum(entry["size"] for entry in entries),
                "entries": entries,
            }
            manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
            _assert_no_secret_fields(manifest)

            try:
                with zipfile.ZipFile(
                    temp_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True
                ) as archive:
                    archive.writestr(MANIFEST_NAME, manifest_bytes)
                    archive.writestr(CONFIG_ENTRY, config_path.read_bytes())
                    archive.write(snapshot_db, DB_ENTRY)
                    for directory in upload_dirs:
                        if not directory.endswith("/"):
                            directory += "/"
                        archive.writestr(zipfile.ZipInfo(directory), b"")
                    for entry in upload_entries:
                        relative = entry["path"][len(f"{UPLOADS_DIR}/"):]
                        archive.write(uploads_dir() / relative, entry["path"])
            except OSError as exc:
                raise DataPortabilityError(f"导出包写入失败：{exc}", 500) from exc

            max_zip_bytes = _runtime_attr("MAX_ZIP_BYTES", MAX_ZIP_BYTES)
            if temp_zip.stat().st_size > max_zip_bytes:
                raise DataPortabilityError(
                    f"导出包超过 {max_zip_bytes // (1024 * 1024)}MB 上限，请先清理上传资料", 413
                )
            with zipfile.ZipFile(temp_zip) as archive:
                broken = archive.testzip()
                if broken:
                    raise DataPortabilityError(f"导出 ZIP 校验失败：{broken}", 500)
                stored_manifest = json.loads(archive.read(MANIFEST_NAME).decode("utf-8"))
                if stored_manifest.get("file_count") != manifest["file_count"]:
                    raise DataPortabilityError("导出 ZIP 的 manifest 文件数不一致", 500)

            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            final_zip = _unique_path(backup_root / f"export-{stamp}.zip")
            os.replace(temp_zip, final_zip)
            return {
                "name": final_zip.name,
                "path": str(final_zip),
                "size": final_zip.stat().st_size,
                "created_at": manifest["exported_at"],
                "app_version": APP_VERSION,
                "schema_version": SCHEMA_VERSION,
                "counts": manifest["counts"],
                "file_count": manifest["file_count"],
                "uploads_file_count": len(upload_entries),
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
            }
        finally:
            shutil.rmtree(stage_dir, ignore_errors=True)
            if temp_zip.exists():
                temp_zip.unlink(missing_ok=True)


__all__ = [
    "_build_config",
    "export_info",
    "create_export_package",
]
