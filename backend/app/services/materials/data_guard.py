"""导出/导入的安全校验。

路径穿越与 Windows 非法名、ZIP 炸弹及大小上限、manifest 结构、密钥字段
排除，以及逐条手工解压并重算 SHA-256 的校验逻辑。
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import stat
import zipfile
from pathlib import Path, PurePosixPath

from .data_common import (
    APP_VERSION,
    CHUNK_SIZE,
    CONFIG_ENTRY,
    DB_ENTRY,
    MANIFEST_NAME,
    MANIFEST_VERSION,
    MAX_CONFIG_BYTES,
    MAX_MANIFEST_BYTES,
    MAX_UNCOMPRESSED_BYTES,
    MAX_ZIP_BYTES,
    MAX_ZIP_ENTRIES,
    SCHEMA_VERSION,
    UPLOADS_DIR,
    DataPortabilityError,
    _runtime_attr,
)

logger = logging.getLogger(__name__)


# 密钥/凭据字段名匹配；config.json 与 manifest.json 中一律不允许出现。
_SECRET_FIELD_RE = re.compile(
    r"(api[_-]?key|access[_-]?key|secret|token|password|passwd|credential|authorization)",
    re.IGNORECASE,
)
_VERSION_RE = re.compile(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?")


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
    try:
        return _inspect_package_checked(zip_path)
    except DataPortabilityError as exc:
        logger.warning("data_package_rejected stage=inspect status=%s reason=%s", exc.status_code, exc)
        raise


def _inspect_package_checked(zip_path: Path) -> dict:
    max_zip_bytes = _runtime_attr("MAX_ZIP_BYTES", MAX_ZIP_BYTES)
    max_uncompressed_bytes = _runtime_attr(
        "MAX_UNCOMPRESSED_BYTES", MAX_UNCOMPRESSED_BYTES
    )
    size = zip_path.stat().st_size
    if size <= 0:
        raise DataPortabilityError("上传的数据包为空", 400)
    if size > max_zip_bytes:
        raise DataPortabilityError(
            f"数据包超过 {max_zip_bytes // (1024 * 1024)}MB 上限", 413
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
            if total_uncompressed > max_uncompressed_bytes:
                raise DataPortabilityError(
                    f"数据包解压后超过 {max_uncompressed_bytes // (1024 * 1024)}MB 上限", 413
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
    try:
        _extract_verified_checked(zip_path, manifest, stage_dir)
    except DataPortabilityError as exc:
        logger.warning("data_package_rejected stage=extract status=%s reason=%s", exc.status_code, exc)
        raise


def _extract_verified_checked(zip_path: Path, manifest: dict, stage_dir: Path) -> None:
    """逐条手工解压并重新计算 SHA-256；不使用 extractall，避免路径穿越。"""
    stage_dir.mkdir(parents=True, exist_ok=True)
    max_uncompressed_bytes = _runtime_attr(
        "MAX_UNCOMPRESSED_BYTES", MAX_UNCOMPRESSED_BYTES
    )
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
                        if total_written > max_uncompressed_bytes:
                            raise DataPortabilityError("数据包解压后超过上限", 413)
                        digest.update(block)
                        target.write(block)
            except (KeyError, zipfile.BadZipFile) as exc:
                raise DataPortabilityError(f"数据包读取失败：{entry['path']}", 400) from exc
            if written != entry["size"] or digest.hexdigest() != entry["sha256"]:
                raise DataPortabilityError(f"文件校验失败：{entry['path']}", 400)


def _read_package_config(stage_dir: Path) -> dict | None:
    try:
        return _read_package_config_checked(stage_dir)
    except DataPortabilityError as exc:
        logger.warning("data_package_rejected stage=config status=%s reason=%s", exc.status_code, exc)
        raise


def _read_package_config_checked(stage_dir: Path) -> dict | None:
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


__all__ = [
    "_SECRET_FIELD_RE",
    "_VERSION_RE",
    "_assert_no_secret_fields",
    "_version_tuple",
    "_safe_member",
    "_validate_manifest",
    "_inspect_package",
    "_extract_verified",
    "_read_package_config",
]
