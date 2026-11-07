#!/usr/bin/env python
"""AI-learner 数据备份 / 恢复工具。

备份 data/study.db（sqlite3 backup API，含 WAL 一致快照）与 data/uploads，
生成 data/backups/backup-YYYYmmdd-HHMMSS.zip（内含 manifest.json）。

用法:
    python scripts/backup_restore.py backup
    python scripts/backup_restore.py list
    python scripts/backup_restore.py restore --zip data/backups/backup-20261108-001500.zip
    python scripts/backup_restore.py backup --data-dir D:/tmp/test-data   # 沙箱/测试

说明:
  - 数据库始终以只读连接读取，再用 sqlite3 backup API 生成一致快照；
    服务正在运行、数据库被占用时也可以备份。
  - restore 会先自动备份当前状态，解压后按 manifest 校验全部文件大小与
    SHA-256，并在覆盖前再次校验 manifest 与暂存文件，校验通过才落盘。
    恢复前建议停止后端服务，避免数据库或上传文件被占用。
  - restore 恢复 uploads 时不会销毁旧目录，而是移动到
    data/backups/.restore-old-<时间>/ 下保留，可人工删除。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = ROOT / "data"
MANIFEST_NAME = "manifest.json"
DB_ENTRY = "db/study.db"
UPLOADS_DIR = "uploads"
TOOL_VERSION = "1.0"
MANIFEST_VERSION = 1
CHUNK_SIZE = 1024 * 1024


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{num_bytes} B"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            block = handle.read(CHUNK_SIZE)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _local_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _display_time(value: str | None) -> str:
    if not value:
        return "-"
    try:
        return datetime.fromisoformat(value).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    except ValueError:
        return value


def display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except (ValueError, OSError):
        return str(path)


def detect_app_version() -> str:
    """读取后端 FastAPI 版本；失败时退回前端 package.json，再退回 unknown。"""
    main_py = ROOT / "backend" / "app" / "main.py"
    try:
        text = main_py.read_text(encoding="utf-8")
        match = re.search(r"version\s*=\s*[\"']([^\"']+)[\"']", text)
        if match:
            return match.group(1)
    except OSError:
        pass
    package_json = ROOT / "frontend" / "package.json"
    try:
        return str(json.loads(package_json.read_text(encoding="utf-8")).get("version") or "unknown")
    except (OSError, ValueError):
        return "unknown"


def _ensure_backup_dir(backup_dir: Path) -> None:
    backup_dir.mkdir(parents=True, exist_ok=True)
    # 备份目录整体不纳入版本管理；运行时生成，避免额外改动根 .gitignore。
    gitignore = backup_dir / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text("# 由 scripts/backup_restore.py 生成，不纳入版本管理\n*\n", encoding="utf-8")


def open_db_readonly(db_path: Path) -> sqlite3.Connection:
    """打开只读连接；WAL 库在极端情况下回退到 query_only 连接。"""
    attempts: list[str] = []
    for mode in ("ro", "rw"):
        connection = None
        try:
            uri = f"{db_path.resolve().as_uri()}?mode={mode}"
            connection = sqlite3.connect(uri, uri=True, timeout=20)
            connection.execute("PRAGMA busy_timeout=20000")
            if mode != "ro":
                connection.execute("PRAGMA query_only=ON")
            connection.execute("SELECT count(*) FROM sqlite_master").fetchone()
            return connection
        except sqlite3.Error as exc:
            attempts.append(f"{mode}: {exc}")
            if connection is not None:
                connection.close()
    raise RuntimeError("无法以只读方式打开数据库：" + "；".join(attempts))


# --------------------------------------------------------------------------- #
# 备份
# --------------------------------------------------------------------------- #
def _snapshot_database(source_db: Path, target_db: Path) -> None:
    target_db.parent.mkdir(parents=True, exist_ok=True)
    source = open_db_readonly(source_db)
    target = None
    try:
        target = sqlite3.connect(target_db, timeout=30)
        source.backup(target)
        target.commit()
        integrity = target.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise RuntimeError(f"数据库快照完整性校验失败：{integrity[0] if integrity else 'unknown'}")
    finally:
        if target is not None:
            target.close()
        source.close()


def _copy_uploads(uploads_dir: Path, stage_dir: Path) -> tuple[list[dict], list[str]]:
    """复制 uploads 并记录每个文件的相对路径/大小/SHA-256。"""
    entries: list[dict] = []
    directories: list[str] = [f"{UPLOADS_DIR}/"]
    target_root = stage_dir / UPLOADS_DIR
    target_root.mkdir(parents=True, exist_ok=True)
    if not uploads_dir.is_dir():
        return entries, directories

    for dirpath, dirnames, filenames in os.walk(uploads_dir):
        dirnames.sort()
        filenames.sort()
        current = Path(dirpath)
        relative_dir = current.relative_to(uploads_dir)
        (target_root / relative_dir).mkdir(parents=True, exist_ok=True)
        for name in dirnames:
            relative = (relative_dir / name).as_posix()
            directories.append(f"{UPLOADS_DIR}/{relative}/")
        for name in filenames:
            source = current / name
            if not source.is_file():
                continue
            relative = (relative_dir / name).as_posix()
            destination = target_root / relative_dir / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            entries.append(
                {
                    "path": f"{UPLOADS_DIR}/{relative}",
                    "size": destination.stat().st_size,
                    "sha256": sha256_file(destination),
                }
            )
    return entries, sorted(set(directories))


def create_backup(data_dir: Path = DEFAULT_DATA_DIR, reason: str = "manual") -> dict:
    """生成一份完整备份，返回摘要（含 zip 路径、大小、文件数、manifest）。"""
    data_dir = Path(data_dir)
    source_db = data_dir / "study.db"
    uploads_dir = data_dir / UPLOADS_DIR
    backup_dir = data_dir / "backups"
    if not source_db.is_file():
        raise FileNotFoundError(f"数据库不存在：{source_db}")

    _ensure_backup_dir(backup_dir)
    started = time.perf_counter()
    stage_dir = Path(tempfile.mkdtemp(prefix=".backup-stage-", dir=backup_dir))
    temp_zip = backup_dir / f".backup-tmp-{os.getpid()}-{int(time.time() * 1000)}.zip"
    try:
        db_snapshot = stage_dir / DB_ENTRY
        _snapshot_database(source_db, db_snapshot)
        db_entry = {
            "path": DB_ENTRY,
            "size": db_snapshot.stat().st_size,
            "sha256": sha256_file(db_snapshot),
        }
        upload_entries, upload_dirs = _copy_uploads(uploads_dir, stage_dir)
        entries = [db_entry, *upload_entries]
        created_at = _local_iso()
        manifest = {
            "manifest_version": MANIFEST_VERSION,
            "tool": "scripts/backup_restore.py",
            "tool_version": TOOL_VERSION,
            "app_version": detect_app_version(),
            "created_at": created_at,
            "reason": reason,
            "source": {"database": "study.db", "uploads": UPLOADS_DIR},
            "file_count": len(entries),
            "database_file_count": 1,
            "uploads_file_count": len(upload_entries),
            "directory_count": len(upload_dirs),
            "total_bytes": sum(entry["size"] for entry in entries),
            "entries": entries,
            "directories": upload_dirs,
        }
        manifest_path = stage_dir / MANIFEST_NAME
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        with zipfile.ZipFile(temp_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as archive:
            archive.write(manifest_path, MANIFEST_NAME)
            for directory in upload_dirs:
                if not directory.endswith("/"):
                    directory += "/"
                archive.writestr(zipfile.ZipInfo(directory), b"")
            archive.write(db_snapshot, DB_ENTRY)
            for entry in upload_entries:
                archive.write(stage_dir / entry["path"], entry["path"])

        # 写完后立即回读校验 CRC 和 manifest，避免产出损坏备份。
        with zipfile.ZipFile(temp_zip) as archive:
            broken = archive.testzip()
            if broken:
                raise RuntimeError(f"备份 ZIP 校验失败：{broken}")
            stored = json.loads(archive.read(MANIFEST_NAME).decode("utf-8"))
            if stored.get("file_count") != manifest["file_count"]:
                raise RuntimeError("备份 ZIP 的 manifest 文件数不一致")

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        filename = f"backup-{stamp}.zip"
        sequence = 1
        while (backup_dir / filename).exists():
            filename = f"backup-{stamp}-{sequence}.zip"
            sequence += 1
        final_zip = backup_dir / filename
        os.replace(temp_zip, final_zip)
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)
        if temp_zip.exists():
            temp_zip.unlink(missing_ok=True)

    return {
        "path": str(final_zip),
        "name": final_zip.name,
        "size": final_zip.stat().st_size,
        "created_at": created_at,
        "app_version": manifest["app_version"],
        "file_count": manifest["file_count"],
        "uploads_file_count": manifest["uploads_file_count"],
        "directory_count": manifest["directory_count"],
        "database_size": db_entry["size"],
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        "reason": reason,
    }


# --------------------------------------------------------------------------- #
# 列表
# --------------------------------------------------------------------------- #
def list_backups(data_dir: Path = DEFAULT_DATA_DIR, verify: bool = False) -> list[dict]:
    backup_dir = Path(data_dir) / "backups"
    if not backup_dir.is_dir():
        return []
    items: list[dict] = []
    for archive_path in backup_dir.glob("backup-*.zip"):
        item: dict = {"path": str(archive_path), "name": archive_path.name, "zip_size": archive_path.stat().st_size}
        try:
            with zipfile.ZipFile(archive_path) as archive:
                manifest = json.loads(archive.read(MANIFEST_NAME).decode("utf-8"))
                if verify:
                    broken = archive.testzip()
                    if broken:
                        raise RuntimeError(f"CRC 校验失败：{broken}")
            db_entry = next((entry for entry in manifest.get("entries", []) if entry.get("path") == DB_ENTRY), {})
            item.update(
                {
                    "valid": True,
                    "created_at": manifest.get("created_at"),
                    "app_version": manifest.get("app_version"),
                    "file_count": manifest.get("file_count"),
                    "uploads_file_count": manifest.get("uploads_file_count"),
                    "database_size": db_entry.get("size"),
                    "reason": manifest.get("reason"),
                }
            )
        except (OSError, ValueError, KeyError, zipfile.BadZipFile, RuntimeError) as exc:
            item.update({"valid": False, "error": str(exc)})
        items.append(item)
    items.sort(key=lambda entry: entry.get("created_at") or "", reverse=True)
    return items


# --------------------------------------------------------------------------- #
# 恢复
# --------------------------------------------------------------------------- #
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


def restore_backup(zip_path: str | Path, data_dir: Path = DEFAULT_DATA_DIR) -> dict:
    """从备份恢复数据库与 uploads；恢复前自动备份当前状态。"""
    data_dir = Path(data_dir)
    db_path = data_dir / "study.db"
    uploads_dir = data_dir / UPLOADS_DIR
    backup_dir = data_dir / "backups"
    _ensure_backup_dir(backup_dir)

    archive_path = Path(zip_path)
    if not archive_path.is_file():
        candidate = backup_dir / archive_path.name
        if candidate.is_file():
            archive_path = candidate
        else:
            raise FileNotFoundError(f"备份文件不存在：{zip_path}")
    archive_path = archive_path.resolve()

    # 第一次校验：ZIP 结构、CRC、manifest 字段。
    with zipfile.ZipFile(archive_path) as archive:
        _check_zip_members(archive)
        broken = archive.testzip()
        if broken:
            raise RuntimeError(f"ZIP CRC 校验失败：{broken}")
        raw_manifest = archive.read(MANIFEST_NAME)
        manifest = json.loads(raw_manifest.decode("utf-8"))
        _validate_manifest(manifest)

    auto_backup = None
    if db_path.is_file():
        auto_backup = create_backup(data_dir, reason="pre-restore")
    _assert_db_writable(db_path)

    stage_dir = Path(tempfile.mkdtemp(prefix=".restore-stage-", dir=backup_dir))
    old_uploads: str | None = None
    try:
        with zipfile.ZipFile(archive_path) as archive:
            archive.extractall(stage_dir)
        _verify_stage(stage_dir, manifest, raw_manifest)

        # 第二次校验：覆盖前重新读取 ZIP manifest，并再次核对暂存文件。
        with zipfile.ZipFile(archive_path) as archive:
            raw_manifest_again = archive.read(MANIFEST_NAME)
        if raw_manifest_again != raw_manifest:
            raise RuntimeError("覆盖前二次校验失败：ZIP 内 manifest.json 已变化")
        _verify_stage(stage_dir, manifest, raw_manifest_again)

        upload_entries = [entry for entry in manifest["entries"] if entry["path"] != DB_ENTRY]
        old_uploads = _swap_uploads(stage_dir, uploads_dir, backup_dir)
        _restore_database(stage_dir / DB_ENTRY, db_path)
    except Exception as exc:
        suffix = f"；恢复前备份：{auto_backup['path']}" if auto_backup else ""
        raise RuntimeError(f"恢复失败：{exc}{suffix}") from exc
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)

    return {
        "zip": str(archive_path),
        "zip_name": archive_path.name,
        "created_at": manifest.get("created_at"),
        "app_version": manifest.get("app_version"),
        "auto_backup": auto_backup,
        "database_restored": True,
        "verified_file_count": manifest["file_count"],
        "uploads_file_count": len(upload_entries),
        "old_uploads_preserved_at": old_uploads,
    }


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _print_backup(summary: dict) -> None:
    print(f"已创建备份：{display_path(Path(summary['path']))}")
    print(
        f"大小：{human_size(summary['size'])}（{summary['size']} 字节）  "
        f"文件：{summary['file_count']}（数据库 1 + 上传 {summary['uploads_file_count']}）  "
        f"目录：{summary['directory_count']}"
    )
    print(
        f"数据库快照：{human_size(summary['database_size'])}  "
        f"应用版本：{summary['app_version']}  用时：{summary['elapsed_ms']} ms"
    )


def _print_list(items: list[dict]) -> None:
    if not items:
        print("暂无备份。先执行：python scripts/backup_restore.py backup")
        return
    print(f"共 {len(items)} 份备份（按时间倒序）：")
    for item in items:
        size = human_size(item["zip_size"])
        if not item.get("valid"):
            print(f"  {item['name']}  {size}  [损坏/不可读] {item.get('error', '')}")
            continue
        print(
            f"  {item['name']}  {_display_time(item.get('created_at'))}  "
            f"大小 {size}  文件 {item.get('file_count')}"
            f"（上传 {item.get('uploads_file_count')}）  版本 {item.get('app_version')}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    backup_parser = subparsers.add_parser("backup", help="备份数据库与 uploads")
    backup_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="数据目录，默认 data/")
    backup_parser.add_argument("--json", action="store_true", help="以 JSON 输出摘要")

    list_parser = subparsers.add_parser("list", help="列出可用备份")
    list_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="数据目录，默认 data/")
    list_parser.add_argument("--verify", action="store_true", help="逐个校验 ZIP CRC")
    list_parser.add_argument("--json", action="store_true", help="以 JSON 输出")

    restore_parser = subparsers.add_parser("restore", help="从备份恢复（会先自动备份当前状态）")
    restore_parser.add_argument("--zip", required=True, help="备份 ZIP 路径，或 data/backups 下的文件名")
    restore_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="数据目录，默认 data/")
    restore_parser.add_argument("--json", action="store_true", help="以 JSON 输出摘要")

    args = parser.parse_args(argv)
    try:
        if args.command == "backup":
            summary = create_backup(args.data_dir, reason="manual")
            if args.json:
                print(json.dumps(summary, ensure_ascii=False, indent=2))
            else:
                _print_backup(summary)
            return 0
        if args.command == "list":
            items = list_backups(args.data_dir, verify=args.verify)
            if args.json:
                print(json.dumps(items, ensure_ascii=False, indent=2))
            else:
                _print_list(items)
            return 0
        if args.command == "restore":
            summary = restore_backup(args.zip, args.data_dir)
            if args.json:
                print(json.dumps(summary, ensure_ascii=False, indent=2))
            else:
                print(f"已恢复备份：{display_path(Path(summary['zip']))}")
                print(f"备份创建时间：{_display_time(summary.get('created_at'))}  应用版本：{summary.get('app_version')}")
                print(f"manifest 校验：通过（{summary['verified_file_count']} 个文件，覆盖前二次校验）")
                if summary.get("auto_backup"):
                    auto = summary["auto_backup"]
                    print(f"恢复前自动备份：{display_path(Path(auto['path']))}（{human_size(auto['size'])}）")
                else:
                    print("恢复前无现有数据库，跳过自动备份。")
                print(
                    f"已恢复数据库：{display_path(args.data_dir / 'study.db')}；"
                    f"上传文件：{summary['uploads_file_count']} 个"
                )
                if summary.get("old_uploads_preserved_at"):
                    print(f"恢复前 uploads 已保留：{display_path(Path(summary['old_uploads_preserved_at']))}")
            return 0
    except Exception as exc:  # noqa: BLE001 - CLI 统一转成中文错误
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
