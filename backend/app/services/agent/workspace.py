"""UTF-8 文本工作区与本地回收站。"""

import os
import stat
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from tempfile import NamedTemporaryFile, mkdtemp
from threading import Lock

from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...config import ROOT_DIR, get_settings
from ..platform.auth_context import current_user_id, safe_user_slug

ALLOWED_EXTS = {".md", ".txt", ".json", ".html"}
BINARY_ALLOWED_EXTS = {".docx", ".pdf"}
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_BINARY_BYTES = 10 * 1024 * 1024
_LISTED_EXTS = ALLOWED_EXTS | BINARY_ALLOWED_EXTS
_TRASH = ".trash"
_LOCK = Lock()
_HIDDEN_ATTRIBUTES = stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM


class WorkspaceError(ValueError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class ListFilesArgs(BaseModel):
    subdir: str = ""


class FilePathArgs(BaseModel):
    path: str


class WriteFileArgs(FilePathArgs):
    content: str


@contextmanager
def _filesystem_errors():
    try:
        yield
    except FileNotFoundError as exc:
        raise WorkspaceError("工作区文件或目录不存在", 404) from exc
    except UnicodeError as exc:
        raise WorkspaceError("工作区路径和文件内容必须是有效文本") from exc
    except OSError as exc:
        raise WorkspaceError("无法访问工作区文件或目录") from exc


def _entry(path: Path) -> os.stat_result | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    attributes = getattr(info, "st_file_attributes", 0)
    if stat.S_ISLNK(info.st_mode) or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise WorkspaceError("工作区禁止链接和重解析点")
    if attributes & _HIDDEN_ATTRIBUTES:
        raise WorkspaceError("工作区禁止访问隐藏或系统项目")
    if stat.S_ISDIR(info.st_mode) or (stat.S_ISREG(info.st_mode) and info.st_nlink == 1):
        return info
    raise WorkspaceError("工作区只支持目录和没有硬链接的普通文件")


def _canonical(path: Path) -> Path:
    try:
        return path.resolve()
    except RuntimeError as exc:
        raise WorkspaceError("无法解析工作区路径") from exc


def _workspace_root(user_id: str | None = None) -> Path:
    # 目前的 Settings 尚未定义 data_dir，沿用项目的默认数据目录。
    settings = get_settings()
    data_dir = _canonical(Path(getattr(settings, "data_dir", ROOT_DIR / "data")))
    root = data_dir / "workspace"
    _entry(root)
    root.mkdir(parents=True, exist_ok=True)
    _entry(root)
    if _canonical(root) != root:
        raise WorkspaceError("工作区根目录无效")
    if getattr(settings, "auth_enabled", False):
        slug = safe_user_slug(user_id if user_id is not None else current_user_id())
        parts = ("users", slug)
        directory = _checked_path(root, parts)
        directory.mkdir(parents=True, exist_ok=True)
        return _checked_path(root, parts)
    return root


def _validate_parts(parts: tuple[str, ...]) -> None:
    for part in parts:
        if (part.startswith(".") or part.endswith((" ", "."))
                or PureWindowsPath(part).is_reserved()
                or any(char in '<>:"|?*' or ord(char) < 32 for char in part)):
            raise WorkspaceError("工作区路径包含不允许的名称")


def _checked_path(root: Path, parts: tuple[str, ...], *, internal: bool = False) -> Path:
    path = root
    _entry(root)
    for part in parts:
        path /= part
        _entry(path)
    resolved = _canonical(path)
    if not resolved.is_relative_to(root) or resolved != path:
        raise WorkspaceError("路径超出工作区范围或通过别名访问")
    resolved_parts = resolved.relative_to(root).parts
    if internal:
        if not resolved_parts or resolved_parts[0] != _TRASH:
            raise WorkspaceError("工作区回收站路径无效")
        resolved_parts = resolved_parts[1:]
    _validate_parts(resolved_parts)
    return resolved


def _relative_parts(rel_path: str, *, allow_root: bool) -> tuple[str, ...]:
    path = PurePosixPath(rel_path.replace("\\", "/"))
    if path.is_absolute() or (not path.parts and not allow_root):
        raise WorkspaceError("工作区路径必须是非空相对路径")
    _validate_parts(path.parts)
    return path.parts


def _resolve_safe_path(rel_path: str, *, allow_root: bool = False, user_id: str | None = None) -> Path:
    parts = _relative_parts(rel_path, allow_root=allow_root)
    with _filesystem_errors():
        return _checked_path(_workspace_root(user_id), parts)


def _file_path(root: Path, path: str, extensions: set[str] = ALLOWED_EXTS) -> Path:
    parts = _relative_parts(path, allow_root=False)
    if PurePosixPath(parts[-1]).suffix.lower() not in extensions:
        raise WorkspaceError(f"工作区仅支持 {'、'.join(sorted(extensions))} 文件")
    target = _checked_path(root, parts)
    info = _entry(target)
    if info is not None and not stat.S_ISREG(info.st_mode):
        raise WorkspaceError("指定路径必须是文件")
    return target


def list_files(subdir: str = "", user_id: str | None = None) -> list[str]:
    """递归返回相对工作区根的文件路径。"""
    parts = _relative_parts(subdir, allow_root=True)
    with _LOCK, _filesystem_errors():
        root = _workspace_root(user_id)
        start = _checked_path(root, parts)
        if not stat.S_ISDIR(start.lstat().st_mode):
            raise WorkspaceError("指定路径必须是目录")
        pending = [start]
        files = []
        while pending:
            for child in pending.pop().iterdir():
                rel = child.relative_to(root)
                try:
                    _validate_parts(rel.parts)
                    safe_child = _checked_path(root, rel.parts)
                    info = _entry(safe_child)
                except WorkspaceError:
                    continue
                if info is None:
                    continue
                if stat.S_ISDIR(info.st_mode):
                    pending.append(safe_child)
                elif safe_child.suffix.lower() in _LISTED_EXTS:
                    files.append(rel.as_posix())
        return sorted(files)


def _open_readonly(path: str, flags: int) -> int:
    return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))


def read_file(path: str, user_id: str | None = None) -> str:
    parts = _relative_parts(path, allow_root=False)
    if PurePosixPath(parts[-1]).suffix.lower() in BINARY_ALLOWED_EXTS:
        raise WorkspaceError("该文件为二进制文档，请点击下载查看", 400)
    with _filesystem_errors():
        return _read_bytes(path, ALLOWED_EXTS, MAX_FILE_BYTES, user_id).decode("utf-8")


def read_binary_file(path: str, *, user_id: str | None = None) -> bytes:
    return _read_bytes(path, BINARY_ALLOWED_EXTS, MAX_BINARY_BYTES, user_id)


def _read_bytes(path: str, extensions: set[str], limit: int, user_id: str | None) -> bytes:
    with _LOCK, _filesystem_errors():
        root = _workspace_root(user_id)
        target = _file_path(root, path, extensions)
        with open(target, "rb", opener=_open_readonly) as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise WorkspaceError("工作区只支持没有硬链接的普通文件")
            if not os.path.samestat(info, _file_path(root, path, extensions).lstat()):
                raise WorkspaceError("读取期间工作区文件已变更")
            data = file.read(limit + 1)
        if len(data) > limit:
            raise WorkspaceError(f"工作区文件不能超过 {limit // (1024 * 1024)} MiB")
        return data


def write_file(path: str, content: str, user_id: str | None = None) -> None:
    with _filesystem_errors():
        _write_bytes(path, content.encode("utf-8"), ALLOWED_EXTS, MAX_FILE_BYTES, user_id)


def write_binary_file(path: str, data: bytes, *, user_id: str | None = None) -> None:
    _write_bytes(path, data, BINARY_ALLOWED_EXTS, MAX_BINARY_BYTES, user_id)


def _write_bytes(path: str, data: bytes, extensions: set[str], limit: int, user_id: str | None) -> None:
    with _LOCK, _filesystem_errors():
        root = _workspace_root(user_id)
        target = _file_path(root, path, extensions)
        if len(data) > limit:
            raise WorkspaceError(f"工作区文件不能超过 {limit // (1024 * 1024)} MiB")
        target.parent.mkdir(parents=True, exist_ok=True)
        target = _file_path(root, path, extensions)
        temporary = None
        try:
            with NamedTemporaryFile(
                dir=target.parent, prefix=".workspace-", suffix=target.suffix, delete=False
            ) as file:
                temporary = Path(file.name)
                file.write(data)
            if _file_path(root, path, extensions) != target:
                raise WorkspaceError("写入期间工作区路径已变更")
            temporary.replace(target)
            temporary = None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def delete_file(path: str, user_id: str | None = None) -> None:
    with _LOCK, _filesystem_errors():
        root = _workspace_root(user_id)
        target = _file_path(root, path, _LISTED_EXTS)
        if _entry(target) is None:
            raise WorkspaceError("工作区文件不存在", 404)
        trash = _checked_path(root, (_TRASH,), internal=True)
        trash.mkdir(exist_ok=True)
        _checked_path(root, (_TRASH,), internal=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = Path(mkdtemp(prefix=f"{timestamp}-", dir=trash))
        try:
            destination = _checked_path(root, (_TRASH, backup.name, target.name), internal=True)
            _file_path(root, path, _LISTED_EXTS).rename(destination)
        except (WorkspaceError, OSError):
            backup.rmdir()
            raise


def _tool_list(db: Session, user_id: str, args: ListFilesArgs):
    from ..ai_tool_schemas import CODE_FORBIDDEN, ToolError, ToolOutput
    del db
    try:
        return ToolOutput({"files": list_files(args.subdir, user_id=user_id)})
    except WorkspaceError as exc:
        raise ToolError(CODE_FORBIDDEN, str(exc)) from exc


def _tool_read(db: Session, user_id: str, args: FilePathArgs):
    from ..ai_tool_schemas import CODE_FORBIDDEN, ToolError, ToolOutput
    del db
    try:
        return ToolOutput({"path": args.path, "content": read_file(args.path, user_id=user_id)})
    except WorkspaceError as exc:
        raise ToolError(CODE_FORBIDDEN, str(exc)) from exc


def _tool_write(db: Session, user_id: str, args: WriteFileArgs):
    from ..ai_tool_schemas import CODE_FORBIDDEN, ToolError, ToolOutput
    del db
    try:
        write_file(args.path, args.content, user_id=user_id)
        return ToolOutput({"path": args.path, "saved": True, "bytes": len(args.content.encode("utf-8"))})
    except WorkspaceError as exc:
        raise ToolError(CODE_FORBIDDEN, str(exc)) from exc


TOOL_DEFINITIONS = (
    ("workspace_list", "列出受控学习工作区内的笔记/文档路径（仅限规定工作区目录）", ListFilesArgs, _tool_list),
    ("workspace_read", "读取受控学习工作区内的指定 Markdown/文本笔记内容", FilePathArgs, _tool_read),
    ("workspace_write", "在受控学习工作区内创建或更新可打印学习笔记（仅限 .md/.txt/.json/.html）", WriteFileArgs, _tool_write),
)
