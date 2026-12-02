"""用户数据导入与本地备份恢复。

包校验（委托 data_guard）→ 版本兼容 → 导入前备份 → 恢复 DB/uploads →
迁移 → 完整性校验；任一步失败按导入前备份回滚。另含备份列表/恢复入口。
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

from ... import db
from ...config import get_settings
from .data_common import (
    APP_VERSION,
    CHUNK_SIZE,
    DB_ENTRY,
    MANIFEST_NAME,
    MAX_ZIP_BYTES,
    SCHEMA_VERSION,
    UPLOADS_DIR,
    DataPortabilityError,
    _copy_tree,
    _current_db_path,
    _local_iso,
    _replace_uploads,
    _restore_database,
    _runtime_attr,
    _snapshot_database,
    _unique_dir,
    _user_counts,
    _validate_database_file,
    backups_dir,
    operation_lock,
    uploads_dir,
)
from .data_guard import (
    _extract_verified,
    _inspect_package,
    _read_package_config,
    _version_tuple,
)

logger = logging.getLogger(__name__)


def _dry_run_summary(manifest: dict, package_size: int, *, source: str) -> dict:
    db_size = next(
        (entry["size"] for entry in manifest["entries"] if entry["path"] == DB_ENTRY), 0
    )
    return {
        "confirmed": False,
        "dry_run": True,
        "valid": True,
        "source": source,
        "app_version": manifest["app_version"],
        "schema_version": manifest["schema_version"],
        "exported_at": manifest["exported_at"],
        "counts": manifest["counts"],
        "file_count": manifest["file_count"],
        "uploads_file_count": manifest.get("uploads_file_count", 0),
        "package_size": package_size,
        "database_size": db_size,
        "would_backup": True,
    }


# --------------------------------------------------------------------------- #
# 导入 / 恢复
# --------------------------------------------------------------------------- #
def _create_pre_import_backup(
    db_path: Path, live_uploads: Path, *, reason: str, source_label: str
) -> dict:
    """覆盖前自动备份；返回目录、meta 与数据库快照路径。"""
    backup_root = backups_dir()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = _unique_dir(backup_root / f"import-{stamp}")
    try:
        _snapshot_database(db_path, backup_dir / DB_ENTRY)
        _copy_tree(live_uploads, backup_dir / UPLOADS_DIR)
        user_id = get_settings().default_user_id
        counts = _user_counts(backup_dir / DB_ENTRY, user_id)
        size_bytes = sum(
            path.stat().st_size for path in backup_dir.rglob("*") if path.is_file()
        )
        meta = {
            "tool": "backend/app/services/materials/data_portability.py",
            "app_version": APP_VERSION,
            "schema_version": SCHEMA_VERSION,
            "created_at": _local_iso(),
            "reason": reason,
            "source": source_label,
            "counts": counts,
            "database_size": (backup_dir / DB_ENTRY).stat().st_size,
            "size_bytes": size_bytes,
            "file_count": sum(1 for path in backup_dir.rglob("*") if path.is_file()),
        }
        (backup_dir / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return {"name": backup_dir.name, "path": str(backup_dir), **meta}
    except Exception as exc:
        logger.error("import_backup_failed reason=%s error=%s", reason, type(exc).__name__)
        shutil.rmtree(backup_dir, ignore_errors=True)
        raise


def _run_migrations() -> None:
    """包装 db.init_db，测试可 monkeypatch 模拟迁移失败以验证回滚。"""
    db.init_db()


def _rollback(
    backup_dir: Path, db_path: Path, live_uploads: Path, original_exc: Exception
) -> None:
    errors: list[str] = []
    try:
        db.engine.dispose()
    except Exception as exc:  # noqa: BLE001 - 回滚阶段尽量继续
        logger.warning("import_rollback_engine_dispose_failed stage=before_restore error=%s",
                       type(exc).__name__)
    backup_db = backup_dir / DB_ENTRY
    try:
        if backup_db.is_file():
            _restore_database(backup_db, db_path)
        else:
            errors.append("导入前备份缺少 study.db")
    except Exception as exc:  # noqa: BLE001
        logger.error("import_rollback_database_failed error=%s", type(exc).__name__)
        errors.append(f"数据库回滚失败：{exc}")
    try:
        backup_uploads = backup_dir / UPLOADS_DIR
        if live_uploads.exists():
            shutil.rmtree(live_uploads)
        if backup_uploads.is_dir():
            shutil.copytree(backup_uploads, live_uploads)
        else:
            live_uploads.mkdir(parents=True, exist_ok=True)
    except Exception as exc:  # noqa: BLE001
        logger.error("import_rollback_uploads_failed error=%s", type(exc).__name__)
        errors.append(f"上传资料回滚失败：{exc}")
    try:
        db.engine.dispose()
    except Exception as exc:  # noqa: BLE001
        logger.warning("import_rollback_engine_dispose_failed stage=after_restore error=%s",
                       type(exc).__name__)
    if errors:
        raise DataPortabilityError(
            f"导入失败且回滚不完整：{original_exc}；"
            f"回滚错误：{'；'.join(errors)}；导入前备份：{backup_dir}", 500
        ) from original_exc
    raise DataPortabilityError(
        f"导入失败，已回滚到导入前状态：{original_exc}；"
        f"导入前备份：{backup_dir.name}", 500
    ) from original_exc


def _apply_payload(
    source_db: Path,
    source_uploads: Path,
    *,
    move_uploads: bool,
    backup: dict,
    manifest: dict,
    package_size: int,
    source_label: str,
    store_source: Path | None = None,
) -> dict:
    """执行“恢复数据库 + uploads + 迁移 + 校验”，失败自动回滚。"""
    db_path = _current_db_path()
    live_uploads = uploads_dir()
    try:
        db.engine.dispose()
        _restore_database(source_db, db_path)
        _replace_uploads(source_uploads, live_uploads, move=move_uploads)
        _runtime_attr("_run_migrations", _run_migrations)()
        verification = _validate_database_file(db_path)
        counts = _user_counts(db_path, get_settings().default_user_id)
    except Exception as exc:  # noqa: BLE001 - 统一回滚并转中文错误
        logger.warning("import_apply_failed starting_rollback error=%s", type(exc).__name__)
        _rollback(Path(backup["path"]), db_path, live_uploads, exc)
        raise  # pragma: no cover - _rollback 总会抛出
    if store_source is not None and store_source.is_file():
        try:
            shutil.copy2(store_source, Path(backup["path"]) / "source.zip")
        except OSError as exc:
            logger.warning("import_source_archive_failed error=%s", type(exc).__name__)
    expected_counts = manifest.get("counts") if isinstance(manifest.get("counts"), dict) else {}
    counts_match = all(
        expected_counts.get(key) == counts.get(key)
        for key in ("subjects", "documents", "chunks")
        if key in expected_counts
    )
    return {
        "ok": True,
        "confirmed": True,
        "source": source_label,
        "app_version": manifest.get("app_version"),
        "schema_version": manifest.get("schema_version"),
        "exported_at": manifest.get("exported_at"),
        "restored_at": _local_iso(),
        "backup": backup,
        "counts": counts,
        "counts_match": counts_match,
        "uploads_file_count": manifest.get("uploads_file_count", 0),
        "file_count": manifest.get("file_count"),
        "package_size": package_size,
        "migrations_run": True,
        "verification": verification,
    }


def _execute_package(
    zip_path: Path,
    inspected: dict,
    *,
    source_label: str,
    store_source: bool,
) -> dict:
    manifest = inspected["manifest"]
    db_path = _current_db_path()
    live_uploads = uploads_dir()
    stage_dir = Path(tempfile.mkdtemp(prefix=".import-stage-", dir=backups_dir()))
    try:
        # 先完整解压并校验 DB/config；包有问题时不制造无意义的导入前备份。
        _extract_verified(zip_path, manifest, stage_dir)
        _read_package_config(stage_dir)
        _validate_database_file(stage_dir / DB_ENTRY)
        try:
            backup = _create_pre_import_backup(
                db_path, live_uploads, reason="pre-import", source_label=source_label
            )
        except DataPortabilityError:
            raise
        except Exception as exc:  # noqa: BLE001 - 明确告知备份失败，不继续覆盖
            raise DataPortabilityError(f"导入前备份当前数据失败：{exc}", 500) from exc
        return _apply_payload(
            stage_dir / DB_ENTRY,
            stage_dir / UPLOADS_DIR,
            move_uploads=True,
            backup=backup,
            manifest=manifest,
            package_size=inspected["size"],
            source_label=source_label,
            store_source=zip_path if store_source else None,
        )
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)


def import_package(zip_path: Path, *, confirm: bool, source_label: str = "upload") -> dict:
    with operation_lock():
        inspected = _inspect_package(zip_path)
        if not confirm:
            return _dry_run_summary(inspected["manifest"], inspected["size"], source=source_label)
        return _execute_package(
            zip_path, inspected, source_label=source_label, store_source=True
        )


def import_upload(stream: BinaryIO, filename: str, *, confirm: bool) -> dict:
    """把 multipart 上传流按上限落盘，再导入；临时文件无论成败都删除。"""
    backup_root = backups_dir()
    descriptor, temp_name = tempfile.mkstemp(
        prefix=".incoming-", suffix=".zip", dir=backup_root
    )
    temp_path = Path(temp_name)
    max_zip_bytes = _runtime_attr("MAX_ZIP_BYTES", MAX_ZIP_BYTES)
    try:
        size = 0
        with os.fdopen(descriptor, "wb") as target:
            while True:
                block = stream.read(CHUNK_SIZE)
                if not block:
                    break
                size += len(block)
                if size > max_zip_bytes:
                    raise DataPortabilityError(
                        f"数据包超过 {max_zip_bytes // (1024 * 1024)}MB 上限", 413
                    )
                target.write(block)
        if size == 0:
            raise DataPortabilityError("上传的数据包为空", 400)
        clean_name = Path(filename or "package.zip").name[:200] or "package.zip"
        return import_package(temp_path, confirm=confirm, source_label=clean_name)
    finally:
        temp_path.unlink(missing_ok=True)


def _resolve_backup(name: str) -> Path:
    if not name or name in {".", ".."} or "/" in name or "\\" in name or "\x00" in name:
        raise DataPortabilityError("备份名称非法", 400)
    if Path(name).name != name:
        raise DataPortabilityError("备份名称非法", 400)
    target = (backups_dir() / name).resolve()
    try:
        target.relative_to(backups_dir().resolve())
    except ValueError as exc:
        logger.warning("backup_name_rejected error=%s name_chars=%s", type(exc).__name__, len(name))
        raise DataPortabilityError("备份路径越界", 400) from exc
    if not target.exists():
        raise DataPortabilityError(f"备份不存在：{name}", 404)
    return target


def _validate_backup_dir(path: Path) -> dict:
    db_file = path / DB_ENTRY
    if not db_file.is_file():
        raise DataPortabilityError(f"备份目录缺少 study.db：{path.name}", 400)
    meta: dict = {}
    meta_path = path / "meta.json"
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            logger.warning("backup_meta_unreadable backup=%s error=%s", path.name, type(exc).__name__)
            meta = {}
        if not isinstance(meta, dict):
            meta = {}
    if not (path / UPLOADS_DIR).is_dir():
        raise DataPortabilityError(f"备份目录不完整，缺少 uploads：{path.name}", 400)
    schema_version = meta.get("schema_version")
    if isinstance(schema_version, int) and not isinstance(schema_version, bool):
        if schema_version > SCHEMA_VERSION:
            raise DataPortabilityError(
                f"备份版本过高（schema {schema_version} > 当前 {SCHEMA_VERSION}）", 400
            )
    backup_app_version = meta.get("app_version")
    backup_version = _version_tuple(backup_app_version)
    current_version = _version_tuple(APP_VERSION)
    if backup_version and current_version and backup_version > current_version:
        raise DataPortabilityError(
            f"备份来自更高版本（{backup_app_version} > {APP_VERSION}）", 400
        )
    verification = _validate_database_file(db_file)
    counts = meta.get("counts")
    if not isinstance(counts, dict):
        counts = _user_counts(db_file, get_settings().default_user_id)
    uploads = path / UPLOADS_DIR
    upload_count = sum(1 for item in uploads.rglob("*") if item.is_file()) if uploads.is_dir() else 0
    return {
        "meta": meta,
        "counts": counts,
        "verification": verification,
        "uploads_file_count": upload_count,
        "database_size": db_file.stat().st_size,
        "created_at": meta.get("created_at")
        or datetime.fromtimestamp(db_file.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
        "size_bytes": meta.get("size_bytes")
        or sum(item.stat().st_size for item in path.rglob("*") if item.is_file()),
    }


def restore_backup(name: str, *, confirm: bool) -> dict:
    with operation_lock():
        target = _resolve_backup(name)
        if target.is_dir():
            details = _validate_backup_dir(target)
            manifest = {
                "app_version": details["meta"].get("app_version", APP_VERSION),
                "schema_version": details["meta"].get("schema_version", SCHEMA_VERSION),
                "exported_at": details["created_at"],
                "counts": details["counts"],
                "file_count": details["meta"].get("file_count", 0),
                "uploads_file_count": details["uploads_file_count"],
            }
            if not confirm:
                return _dry_run_summary(
                    manifest, details["size_bytes"], source=f"backup:{target.name}"
                )
            db_path = _current_db_path()
            live_uploads = uploads_dir()
            try:
                backup = _create_pre_import_backup(
                    db_path, live_uploads, reason="pre-restore",
                    source_label=f"backup:{target.name}",
                )
            except DataPortabilityError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise DataPortabilityError(f"恢复前备份当前数据失败：{exc}", 500) from exc
            return _apply_payload(
                target / DB_ENTRY,
                target / UPLOADS_DIR,
                move_uploads=False,
                backup=backup,
                manifest=manifest,
                package_size=details["size_bytes"],
                source_label=f"backup:{target.name}",
            )
        if target.is_file() and target.suffix.lower() == ".zip":
            try:
                inspected = _inspect_package(target)
            except DataPortabilityError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise DataPortabilityError(f"备份不是可导入的数据包：{exc}", 400) from exc
            manifest = inspected["manifest"]
            if not confirm:
                return _dry_run_summary(
                    manifest, inspected["size"], source=f"backup:{target.name}"
                )
            return _execute_package(
                target,
                inspected,
                source_label=f"backup:{target.name}",
                store_source=False,
            )
        raise DataPortabilityError(f"备份格式不受支持：{name}", 400)


# --------------------------------------------------------------------------- #
# 备份列表
# --------------------------------------------------------------------------- #
def _zip_manifest(path: Path) -> dict | None:
    try:
        with zipfile.ZipFile(path) as archive:
            raw = archive.read(MANIFEST_NAME)
        manifest = json.loads(raw.decode("utf-8"))
        return manifest if isinstance(manifest, dict) else None
    except (OSError, KeyError, ValueError, zipfile.BadZipFile, UnicodeDecodeError):
        return None


def list_backups() -> dict:
    root = backups_dir()
    items: list[dict] = []
    for path in sorted(root.iterdir(), key=lambda item: item.name):
        if path.name.startswith("."):
            continue
        if path.is_dir():
            db_file = path / DB_ENTRY
            item: dict = {
                "name": path.name,
                "kind": "import-backup" if path.name.startswith("import-") else "directory",
                "path": str(path),
                "restorable": db_file.is_file() and (path / UPLOADS_DIR).is_dir(),
                "size": 0,
                "created_at": None,
                "app_version": None,
                "schema_version": None,
            }
            meta_path = path / "meta.json"
            if meta_path.is_file():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    if isinstance(meta, dict):
                        item.update({
                            "created_at": meta.get("created_at"),
                            "app_version": meta.get("app_version"),
                            "schema_version": meta.get("schema_version"),
                            "size": meta.get("size_bytes") or 0,
                            "database_size": meta.get("database_size"),
                            "file_count": meta.get("file_count"),
                            "reason": meta.get("reason"),
                            "counts": meta.get("counts"),
                        })
                except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                    logger.warning("backup_meta_unreadable backup=%s error=%s", path.name, type(exc).__name__)
            if not item["created_at"]:
                try:
                    item["created_at"] = datetime.fromtimestamp(
                        path.stat().st_mtime
                    ).astimezone().isoformat(timespec="seconds")
                except OSError as exc:
                    logger.debug("backup_mtime_unavailable backup=%s error=%s", path.name, type(exc).__name__)
            if not item["size"]:
                try:
                    item["size"] = sum(
                        child.stat().st_size for child in path.rglob("*") if child.is_file()
                    )
                except OSError as exc:
                    logger.debug("backup_size_unavailable backup=%s error=%s", path.name, type(exc).__name__)
            items.append(item)
            continue
        if not path.is_file() or path.suffix.lower() != ".zip":
            continue
        manifest = _zip_manifest(path)
        item = {
            "name": path.name,
            "kind": "export" if path.name.startswith("export-") else "legacy",
            "path": str(path),
            "restorable": False,
            "size": path.stat().st_size,
            "created_at": None,
            "app_version": None,
            "schema_version": None,
        }
        if manifest:
            item.update({
                "created_at": manifest.get("exported_at") or manifest.get("created_at"),
                "app_version": manifest.get("app_version"),
                "schema_version": manifest.get("schema_version"),
                "file_count": manifest.get("file_count"),
                "counts": manifest.get("counts"),
            })
            db_entry = next(
                (entry for entry in manifest.get("entries", [])
                 if isinstance(entry, dict) and entry.get("path") == DB_ENTRY),
                None,
            )
            if db_entry:
                item["database_size"] = db_entry.get("size")
            # export-*.zip 或带 study.db 顶层条目的包可走本接口恢复；
            # 命令行工具生成的 db/study.db 包请继续用 scripts/backup_restore.py。
            item["restorable"] = (
                path.name.startswith("export-") and "counts" in manifest
            ) or ("entries" in manifest and any(
                isinstance(entry, dict) and entry.get("path") == DB_ENTRY
                for entry in manifest.get("entries", [])
            ))
        else:
            item["error"] = "manifest.json 不可读"
        if not item["created_at"]:
            try:
                item["created_at"] = datetime.fromtimestamp(
                    path.stat().st_mtime
                ).astimezone().isoformat(timespec="seconds")
            except OSError as exc:
                logger.debug("backup_mtime_unavailable backup=%s error=%s", path.name, type(exc).__name__)
        items.append(item)
    items.sort(key=lambda entry: entry.get("created_at") or "", reverse=True)
    return {"backups": items, "count": len(items), "backup_dir": str(root)}


__all__ = [
    "_dry_run_summary",
    "_create_pre_import_backup",
    "_run_migrations",
    "_rollback",
    "_apply_payload",
    "_execute_package",
    "import_package",
    "import_upload",
    "_resolve_backup",
    "_validate_backup_dir",
    "restore_backup",
    "_zip_manifest",
    "list_backups",
]
