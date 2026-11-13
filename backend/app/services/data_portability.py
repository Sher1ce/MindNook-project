"""用户数据导出 / 导入。

本模块把本地学习数据打成一个自包含 ZIP：

    manifest.json   版本、导出时间、计数、逐文件大小与 SHA-256
    study.db        sqlite3 backup API 生成的一致性快照（含 WAL 中已提交数据）
    uploads/...     原始资料
    config.json     非敏感配置白名单（绝不含 API Key / token / 环境变量）

导入顺序：解析并校验包 → 版本兼容检查 → 备份当前数据到
``data/backups/import-<时间>/`` → 恢复数据库与 uploads → 运行迁移 →
完整性校验；任一步失败都会从导入前备份回滚。

实现要点与 scripts/backup_restore.py 保持一致：数据库一律通过 sqlite3
backup API 读写，不直接复制正在使用的 ``study.db``；ZIP 条目逐条手工解压，
拒绝绝对路径、``..``、反斜杠、符号链接和重复条目，并在写出时重新计算
SHA-256，避免解压炸弹与篡改。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import threading
import time
import zipfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Iterator

from .. import db
from ..config import get_settings

# 与 backend/app/main.py 的 FastAPI(version=...) / schemas.HealthOut 保持一致。
# 单独成模块常量，避免导出/导入路由反向依赖 main。
APP_VERSION = "Beta 1.21"
SCHEMA_VERSION = 1
MANIFEST_VERSION = 1
MANIFEST_NAME = "manifest.json"
DB_ENTRY = "study.db"
CONFIG_ENTRY = "config.json"
UPLOADS_DIR = "uploads"

# 单个 ZIP 包上限 2GB；解压总量单独设上限，防压缩炸弹。测试会 monkeypatch。
MAX_ZIP_BYTES = 2 * 1024 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 4 * 1024 * 1024 * 1024
MAX_ZIP_ENTRIES = 50_000
# manifest/config 是小 JSON；单独设读入上限，避免恶意包用超大 JSON 占内存。
MAX_MANIFEST_BYTES = 8 * 1024 * 1024
MAX_CONFIG_BYTES = 1 * 1024 * 1024

CHUNK_SIZE = 1024 * 1024
# 这些表缺失说明不是一个可识别的 AI-learner 数据库，导入前直接拒绝。
REQUIRED_TABLES = frozenset({"users", "subjects", "documents", "chunks"})
# 密钥/凭据字段名匹配；config.json 与 manifest.json 中一律不允许出现。
_SECRET_FIELD_RE = re.compile(
    r"(api[_-]?key|access[_-]?key|secret|token|password|passwd|credential|authorization)",
    re.IGNORECASE,
)
_VERSION_RE = re.compile(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?")


class DataPortabilityError(ValueError):
    """带 HTTP 状态码的中文业务错误，由 router_data 统一转换。"""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


# --------------------------------------------------------------------------- #
# 路径与锁
# --------------------------------------------------------------------------- #
_OPERATION_LOCK = threading.Lock()


def _current_db_path() -> Path:
    """从运行中的 engine 解析 SQLite 文件路径；内存库/非 SQLite 不支持。"""
    url = db.engine.url
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise DataPortabilityError("当前数据库不是本地 SQLite 文件，无法导出或导入", 400)
    path = Path(url.database)
    if not path.is_absolute():
        path = path.resolve()
    return path


def data_dir() -> Path:
    return _current_db_path().parent


def uploads_dir() -> Path:
    return data_dir() / UPLOADS_DIR


def backups_dir() -> Path:
    target = data_dir() / "backups"
    target.mkdir(parents=True, exist_ok=True)
    return target


@contextmanager
def operation_lock() -> Iterator[None]:
    """导出/导入/恢复互斥；拿不到锁立即返回 409，避免请求排队堆积。"""
    if not _OPERATION_LOCK.acquire(blocking=False):
        raise DataPortabilityError("正在导出或导入数据，请稍后重试", 409)
    try:
        yield
    finally:
        _OPERATION_LOCK.release()


def is_busy() -> bool:
    return _OPERATION_LOCK.locked()


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def _local_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(CHUNK_SIZE)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _open_readonly(path: Path) -> sqlite3.Connection:
    uri = f"{path.resolve().as_uri()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=20)
    connection.execute("PRAGMA busy_timeout=20000")
    connection.execute("SELECT count(*) FROM sqlite_master").fetchone()
    return connection


def _snapshot_database(source_db: Path, target_db: Path) -> None:
    """用 sqlite3 backup API 生成一致快照；正在运行的服务也可以安全导出。"""
    if not source_db.is_file():
        raise DataPortabilityError("数据库不存在，无法备份", 400)
    target_db.parent.mkdir(parents=True, exist_ok=True)
    source = _open_readonly(source_db)
    target = None
    try:
        target = sqlite3.connect(target_db, timeout=30)
        target.execute("PRAGMA busy_timeout=30000")
        source.backup(target)
        target.commit()
        integrity = target.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise DataPortabilityError(
                f"数据库快照完整性校验失败：{integrity[0] if integrity else 'unknown'}", 500
            )
    finally:
        if target is not None:
            target.close()
        source.close()


def _restore_database(source_db: Path, target_db: Path) -> None:
    """把快照写回正在使用的 SQLite 文件（不替换文件句柄，服务可继续运行）。"""
    if not source_db.is_file():
        raise DataPortabilityError("备份中缺少 study.db", 500)
    target_db.parent.mkdir(parents=True, exist_ok=True)
    source = _open_readonly(source_db)
    target = None
    try:
        target = sqlite3.connect(target_db, timeout=30)
        target.execute("PRAGMA busy_timeout=30000")
        source.backup(target)
        target.commit()
        try:
            target.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass
        integrity = target.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise DataPortabilityError(
                f"恢复后数据库完整性校验失败：{integrity[0] if integrity else 'unknown'}", 500
            )
    finally:
        if target is not None:
            target.close()
        source.close()


def _validate_database_file(db_path: Path) -> dict:
    """校验 SQLite 文件可读、完整，且至少含应用核心表。"""
    if not db_path.is_file() or db_path.stat().st_size == 0:
        raise DataPortabilityError("数据包中的 study.db 为空", 400)
    try:
        connection = _open_readonly(db_path)
    except sqlite3.Error as exc:
        raise DataPortabilityError(f"study.db 无法打开：{exc}", 400) from exc
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise DataPortabilityError(
                f"study.db 完整性校验失败：{integrity[0] if integrity else 'unknown'}", 400
            )
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        missing = sorted(REQUIRED_TABLES - tables)
        if missing:
            raise DataPortabilityError(
                "study.db 不是 AI-learner 数据库，缺少表：" + "、".join(missing), 400
            )
        return {"tables": len(tables), "integrity": "ok"}
    except DataPortabilityError:
        raise
    except sqlite3.Error as exc:
        raise DataPortabilityError(f"study.db 读取失败：{exc}", 400) from exc
    finally:
        connection.close()


def _user_counts(db_path: Path, user_id: str) -> dict:
    connection = _open_readonly(db_path)
    try:
        counts: dict[str, int] = {}
        for table in ("subjects", "documents", "chunks"):
            try:
                counts[table] = connection.execute(
                    f"SELECT count(*) FROM {table} WHERE user_id = ?", (user_id,)
                ).fetchone()[0]
            except sqlite3.Error:
                counts[table] = 0
        return counts
    finally:
        connection.close()


def _database_disk_size(db_path: Path) -> int:
    total = 0
    for suffix in ("", "-wal", "-shm"):
        path = Path(str(db_path) + suffix)
        if path.is_file():
            total += path.stat().st_size
    return total


def _unique_path(base: Path) -> Path:
    candidate = base
    sequence = 1
    while candidate.exists():
        candidate = base.with_name(f"{base.name}-{sequence}")
        sequence += 1
    return candidate


def _unique_dir(base: Path) -> Path:
    path = _unique_path(base)
    path.mkdir(parents=True)
    return path


def _uploads_stats(root: Path) -> tuple[int, int]:
    """只统计文件数与字节数；供 info 使用，不做哈希。"""
    if not root.is_dir():
        return 0, 0
    count = 0
    total = 0
    for dirpath, _, filenames in os.walk(root):
        for name in filenames:
            path = Path(dirpath) / name
            if path.is_file() and not path.is_symlink():
                count += 1
                total += path.stat().st_size
    return count, total


def _scan_uploads(root: Path) -> tuple[list[dict], list[str], int]:
    """列出 uploads 下的文件并计算 SHA-256；返回 (entries, directories, total)。"""
    entries: list[dict] = []
    directories: list[str] = [f"{UPLOADS_DIR}/"]
    total = 0
    if not root.is_dir():
        return entries, directories, total
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(name for name in dirnames if not (Path(dirpath) / name).is_symlink())
        filenames = sorted(filenames)
        current = Path(dirpath)
        relative_dir = current.relative_to(root)
        for name in dirnames:
            relative = (relative_dir / name).as_posix().strip("/")
            directories.append(f"{UPLOADS_DIR}/{relative}/")
        for name in filenames:
            source = current / name
            if not source.is_file() or source.is_symlink():
                continue
            relative = (relative_dir / name).as_posix()
            size = source.stat().st_size
            entries.append({
                "path": f"{UPLOADS_DIR}/{relative}",
                "size": size,
                "sha256": sha256_file(source),
            })
            total += size
    return entries, sorted(set(directories)), total


def _copy_tree(source: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    if not source.is_dir():
        return
    for dirpath, dirnames, filenames in os.walk(source):
        dirnames.sort()
        filenames.sort()
        current = Path(dirpath)
        relative = current.relative_to(source)
        (destination / relative).mkdir(parents=True, exist_ok=True)
        for name in filenames:
            file_path = current / name
            if file_path.is_file():
                shutil.copy2(file_path, destination / relative / name)


def _replace_uploads(source: Path, target: Path, *, move: bool) -> int:
    """用 source 替换 target/uploads；返回文件数。"""
    count = sum(1 for path in source.rglob("*") if path.is_file()) if source.is_dir() else 0
    if target.exists():
        shutil.rmtree(target)
    if source.is_dir():
        if move:
            shutil.move(str(source), str(target))
        else:
            shutil.copytree(source, target)
    else:
        target.mkdir(parents=True, exist_ok=True)
    return count


# --------------------------------------------------------------------------- #
# 密钥与字段白名单
# --------------------------------------------------------------------------- #
def _assert_no_secret_fields(value: object, path: str = "") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if _SECRET_FIELD_RE.search(str(key)):
                raise DataPortabilityError(f"配置含敏感字段：{path}.{key}，拒绝导出/导入", 400)
            _assert_no_secret_fields(item, f"{path}.{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _assert_no_secret_fields(item, f"{path}[{index}]")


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

            if temp_zip.stat().st_size > MAX_ZIP_BYTES:
                raise DataPortabilityError(
                    f"导出包超过 {MAX_ZIP_BYTES // (1024 * 1024)}MB 上限，请先清理上传资料", 413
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


# --------------------------------------------------------------------------- #
# 包校验
# --------------------------------------------------------------------------- #
def _version_tuple(version: object) -> tuple[int, int, int] | None:
    if not isinstance(version, str):
        return None
    match = _VERSION_RE.search(version)
    if not match:
        return None
    parts = [int(part or 0) for part in match.groups()]
    return parts[0], parts[1], parts[2]


def _safe_member(name: str) -> PurePosixPath:
    if not name or "\x00" in name or "\\" in name:
        raise DataPortabilityError(f"数据包包含非法路径：{name!r}", 400)
    if any(ord(char) < 32 for char in name):
        raise DataPortabilityError(f"数据包包含非法控制字符：{name!r}", 400)
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        raise DataPortabilityError(f"数据包包含绝对路径：{name}", 400)
    path = PurePosixPath(name)
    parts = tuple(part for part in path.parts if part not in ("", "."))
    if not parts or ".." in parts or any(part == "" for part in parts):
        raise DataPortabilityError(f"数据包包含越界路径：{name}", 400)
    # Windows 上冒号会变成 NTFS 备用数据流，结尾点/空格会被静默规范化。
    if any(":" in part or part.endswith((".", " ")) for part in parts):
        raise DataPortabilityError(f"数据包包含 Windows 非法路径：{name}", 400)
    if parts[0] not in {MANIFEST_NAME, DB_ENTRY, CONFIG_ENTRY, UPLOADS_DIR}:
        raise DataPortabilityError(f"数据包包含未知顶层条目：{name}", 400)
    return PurePosixPath(*parts)


def _validate_manifest(manifest: object) -> dict:
    if not isinstance(manifest, dict):
        raise DataPortabilityError("manifest.json 不是对象", 400)
    if manifest.get("manifest_version") != MANIFEST_VERSION:
        raise DataPortabilityError(
            f"不支持的数据包格式版本：{manifest.get('manifest_version')}", 400
        )
    schema_version = manifest.get("schema_version")
    if not isinstance(schema_version, int) or isinstance(schema_version, bool):
        raise DataPortabilityError("manifest.json 缺少有效的 schema_version", 400)
    if schema_version > SCHEMA_VERSION:
        raise DataPortabilityError(
            f"数据包版本过高（schema {schema_version} > 当前 {SCHEMA_VERSION}），"
            "请升级应用后再导入", 400
        )
    if schema_version < 1:
        raise DataPortabilityError(f"不支持的数据包版本：schema {schema_version}", 400)
    app_version = manifest.get("app_version")
    if not isinstance(app_version, str) or not app_version.strip():
        raise DataPortabilityError("manifest.json 缺少 app_version", 400)
    package_version = _version_tuple(app_version)
    current_version = _version_tuple(APP_VERSION)
    if package_version and current_version and package_version > current_version:
        raise DataPortabilityError(
            f"数据包来自更高版本（{app_version} > {APP_VERSION}），请升级应用后再导入", 400
        )
    if not isinstance(manifest.get("exported_at"), str):
        raise DataPortabilityError("manifest.json 缺少 exported_at", 400)
    if not isinstance(manifest.get("counts"), dict):
        raise DataPortabilityError("manifest.json 缺少 counts", 400)
    entries = manifest.get("entries")
    if not isinstance(entries, list) or not entries:
        raise DataPortabilityError("manifest.json 缺少 entries", 400)
    if manifest.get("file_count") != len(entries):
        raise DataPortabilityError("manifest.json 的 file_count 与 entries 数量不一致", 400)
    paths: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise DataPortabilityError("manifest.json 的 entries 格式错误", 400)
        raw_path = entry.get("path")
        if not isinstance(raw_path, str):
            raise DataPortabilityError("manifest.json 存在非法文件路径", 400)
        path = _safe_member(raw_path)
        if path.as_posix() in paths:
            raise DataPortabilityError(f"manifest.json 存在重复文件路径：{raw_path}", 400)
        paths.append(path.as_posix())
        size = entry.get("size")
        digest = entry.get("sha256")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise DataPortabilityError(f"manifest.json 中文件大小非法：{raw_path}", 400)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise DataPortabilityError(f"manifest.json 中 SHA-256 非法：{raw_path}", 400)
    if DB_ENTRY not in paths:
        raise DataPortabilityError("数据包中缺少 study.db", 400)
    upload_paths = [path for path in paths if path.startswith(f"{UPLOADS_DIR}/")]
    if len(upload_paths) != len(paths) - sum(
        path in {DB_ENTRY, CONFIG_ENTRY} for path in paths
    ):
        raise DataPortabilityError("数据包包含不支持的顶层文件", 400)
    if manifest.get("uploads_file_count") is not None:
        count = manifest.get("uploads_file_count")
        if not isinstance(count, int) or count < 0 or count != len(upload_paths):
            raise DataPortabilityError("manifest.json 的 uploads_file_count 不一致", 400)
    _assert_no_secret_fields(manifest)
    return manifest


def _inspect_package(zip_path: Path) -> dict:
    size = zip_path.stat().st_size
    if size <= 0:
        raise DataPortabilityError("上传的数据包为空", 400)
    if size > MAX_ZIP_BYTES:
        raise DataPortabilityError(
            f"数据包超过 {MAX_ZIP_BYTES // (1024 * 1024)}MB 上限", 413
        )
    try:
        archive = zipfile.ZipFile(zip_path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise DataPortabilityError(f"无法读取数据包：{exc}", 400) from exc
    with archive:
        infos = archive.infolist()
        if not infos:
            raise DataPortabilityError("数据包为空", 400)
        if len(infos) > MAX_ZIP_ENTRIES:
            raise DataPortabilityError(f"数据包文件数超过 {MAX_ZIP_ENTRIES} 上限", 413)
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            raise DataPortabilityError("数据包内存在重复条目，拒绝导入", 400)
        total_uncompressed = 0
        payload_files: set[str] = set()
        directory_names: set[str] = set()
        for info in infos:
            raw_name = info.filename
            is_directory = raw_name.endswith("/")
            candidate = raw_name.rstrip("/") if is_directory else raw_name
            path = _safe_member(candidate)
            normalized = path.as_posix()
            if is_directory:
                if normalized != UPLOADS_DIR and not normalized.startswith(f"{UPLOADS_DIR}/"):
                    raise DataPortabilityError(f"数据包包含不支持的目录：{raw_name}", 400)
                if normalized in directory_names:
                    raise DataPortabilityError(f"数据包内存在重复目录：{raw_name}", 400)
                directory_names.add(normalized)
            else:
                payload_files.add(normalized)
            if stat.S_ISLNK(info.external_attr >> 16):
                raise DataPortabilityError(f"数据包含符号链接，拒绝导入：{raw_name}", 400)
            total_uncompressed += info.file_size
            if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                raise DataPortabilityError(
                    f"数据包解压后超过 {MAX_UNCOMPRESSED_BYTES // (1024 * 1024)}MB 上限", 413
                )
        if MANIFEST_NAME not in payload_files:
            raise DataPortabilityError("数据包缺少 manifest.json", 400)
        if DB_ENTRY not in payload_files:
            raise DataPortabilityError("数据包缺少 study.db", 400)
        if directory_names & payload_files:
            raise DataPortabilityError("数据包中文件与目录同名，拒绝导入", 400)
        if "uploads" in payload_files:
            raise DataPortabilityError("数据包中 uploads 必须是目录", 400)
        if archive.getinfo(MANIFEST_NAME).file_size > MAX_MANIFEST_BYTES:
            raise DataPortabilityError("manifest.json 超过 8MB 上限", 413)
        try:
            manifest = json.loads(archive.read(MANIFEST_NAME).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, KeyError) as exc:
            raise DataPortabilityError(f"manifest.json 解析失败：{exc}", 400) from exc
        _validate_manifest(manifest)
        manifest_paths = {entry["path"] for entry in manifest["entries"]}
        actual_paths = payload_files - {MANIFEST_NAME}
        if manifest_paths != actual_paths:
            missing = sorted(manifest_paths - actual_paths)[:3]
            extra = sorted(actual_paths - manifest_paths)[:3]
            raise DataPortabilityError(
                f"数据包文件清单不一致（缺少 {missing}，多出 {extra}）", 400
            )
        for entry in manifest["entries"]:
            info = archive.getinfo(entry["path"])
            if info.file_size != entry["size"]:
                raise DataPortabilityError(f"文件大小与 manifest 不一致：{entry['path']}", 400)
        if CONFIG_ENTRY in payload_files:
            if archive.getinfo(CONFIG_ENTRY).file_size > MAX_CONFIG_BYTES:
                raise DataPortabilityError("config.json 超过 1MB 上限", 413)
            try:
                config = json.loads(archive.read(CONFIG_ENTRY).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError, KeyError) as exc:
                raise DataPortabilityError(f"config.json 解析失败：{exc}", 400) from exc
            if not isinstance(config, dict):
                raise DataPortabilityError("config.json 不是对象", 400)
            _assert_no_secret_fields(config)
        return {
            "manifest": manifest,
            "size": size,
            "entry_count": len(manifest["entries"]),
            "uncompressed_size": total_uncompressed,
        }


def _extract_verified(zip_path: Path, manifest: dict, stage_dir: Path) -> None:
    """逐条手工解压并重新计算 SHA-256；不使用 extractall，避免路径穿越。"""
    stage_dir.mkdir(parents=True, exist_ok=True)
    total_written = 0
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                directory = stage_dir / PurePosixPath(info.filename.rstrip("/"))
                directory.mkdir(parents=True, exist_ok=True)
        for entry in manifest["entries"]:
            destination = stage_dir / PurePosixPath(entry["path"])
            destination.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            written = 0
            try:
                with archive.open(entry["path"]) as source, destination.open("wb") as target:
                    while True:
                        block = source.read(CHUNK_SIZE)
                        if not block:
                            break
                        written += len(block)
                        total_written += len(block)
                        if total_written > MAX_UNCOMPRESSED_BYTES:
                            raise DataPortabilityError("数据包解压后超过上限", 413)
                        digest.update(block)
                        target.write(block)
            except (KeyError, zipfile.BadZipFile) as exc:
                raise DataPortabilityError(f"数据包读取失败：{entry['path']}", 400) from exc
            if written != entry["size"] or digest.hexdigest() != entry["sha256"]:
                raise DataPortabilityError(f"文件校验失败：{entry['path']}", 400)


def _read_package_config(stage_dir: Path) -> dict | None:
    path = stage_dir / CONFIG_ENTRY
    if not path.is_file():
        return None
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DataPortabilityError(f"config.json 解析失败：{exc}", 400) from exc
    if not isinstance(config, dict):
        raise DataPortabilityError("config.json 不是对象", 400)
    _assert_no_secret_fields(config)
    return config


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
            "tool": "backend/app/services/data_portability.py",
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
    except Exception:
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
    except Exception:  # noqa: BLE001 - 回滚阶段尽量继续
        pass
    backup_db = backup_dir / DB_ENTRY
    try:
        if backup_db.is_file():
            _restore_database(backup_db, db_path)
        else:
            errors.append("导入前备份缺少 study.db")
    except Exception as exc:  # noqa: BLE001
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
        errors.append(f"上传资料回滚失败：{exc}")
    try:
        db.engine.dispose()
    except Exception:  # noqa: BLE001
        pass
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
        _run_migrations()
        verification = _validate_database_file(db_path)
        counts = _user_counts(db_path, get_settings().default_user_id)
    except Exception as exc:  # noqa: BLE001 - 统一回滚并转中文错误
        _rollback(Path(backup["path"]), db_path, live_uploads, exc)
        raise  # pragma: no cover - _rollback 总会抛出
    if store_source is not None and store_source.is_file():
        try:
            shutil.copy2(store_source, Path(backup["path"]) / "source.zip")
        except OSError:
            pass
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
    try:
        size = 0
        with os.fdopen(descriptor, "wb") as target:
            while True:
                block = stream.read(CHUNK_SIZE)
                if not block:
                    break
                size += len(block)
                if size > MAX_ZIP_BYTES:
                    raise DataPortabilityError(
                        f"数据包超过 {MAX_ZIP_BYTES // (1024 * 1024)}MB 上限", 413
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
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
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
                except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                    pass
            if not item["created_at"]:
                try:
                    item["created_at"] = datetime.fromtimestamp(
                        path.stat().st_mtime
                    ).astimezone().isoformat(timespec="seconds")
                except OSError:
                    pass
            if not item["size"]:
                try:
                    item["size"] = sum(
                        child.stat().st_size for child in path.rglob("*") if child.is_file()
                    )
                except OSError:
                    pass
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
            except OSError:
                pass
        items.append(item)
    items.sort(key=lambda entry: entry.get("created_at") or "", reverse=True)
    return {"backups": items, "count": len(items), "backup_dir": str(root)}
