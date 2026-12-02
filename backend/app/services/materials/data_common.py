"""用户数据导出 / 导入的共享基座。

版本常量、业务错误、数据目录与操作锁，以及 SQLite 快照、uploads 统计
和拷贝等被导出与导入共用的底层操作。上层模块：``data_guard``（安全校验）、
``data_export``（导出）、``data_import``（导入与恢复）。
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import sys
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from ... import db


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


def _runtime_attr(name: str, default: Any) -> Any:
    """按属性名读取门面模块的当前值，保留历史 monkeypatch 入口的语义。

    拆分前调用方通过 ``data_portability.MAX_ZIP_BYTES`` 等属性调节上限；
    拆分后门面仍持有这些名字，实现模块在调用时经此读取，避免取值被
    固化在导入时。
    """
    facade = sys.modules.get(f"{__package__}.data_portability")
    if facade is None:
        return default
    return getattr(facade, name, default)


__all__ = [
    "APP_VERSION",
    "SCHEMA_VERSION",
    "MANIFEST_VERSION",
    "MANIFEST_NAME",
    "DB_ENTRY",
    "CONFIG_ENTRY",
    "UPLOADS_DIR",
    "MAX_ZIP_BYTES",
    "MAX_UNCOMPRESSED_BYTES",
    "MAX_ZIP_ENTRIES",
    "MAX_MANIFEST_BYTES",
    "MAX_CONFIG_BYTES",
    "CHUNK_SIZE",
    "REQUIRED_TABLES",
    "DataPortabilityError",
    "_OPERATION_LOCK",
    "_current_db_path",
    "data_dir",
    "uploads_dir",
    "backups_dir",
    "operation_lock",
    "is_busy",
    "_local_iso",
    "sha256_file",
    "_open_readonly",
    "_snapshot_database",
    "_restore_database",
    "_validate_database_file",
    "_user_counts",
    "_database_disk_size",
    "_unique_path",
    "_unique_dir",
    "_uploads_stats",
    "_scan_uploads",
    "_copy_tree",
    "_replace_uploads",
]
