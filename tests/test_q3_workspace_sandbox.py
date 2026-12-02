import os
import subprocess
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers.agent.workspace import router
from app.services.agent import workspace


@pytest.fixture
def root(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setattr(workspace, "get_settings", lambda: SimpleNamespace(data_dir=data_dir))
    return data_dir / "workspace"


def test_workspace_default_and_live_data_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(workspace, "ROOT_DIR", tmp_path)
    default_root = tmp_path / "data" / "workspace"
    assert workspace._resolve_safe_path("", allow_root=True) == default_root
    assert default_root.is_dir()

    settings = SimpleNamespace(data_dir=tmp_path / "first")
    monkeypatch.setattr(workspace, "get_settings", lambda: settings)
    workspace.write_file("note.md", "first")
    settings.data_dir = tmp_path / "second"
    assert workspace.list_files() == []
    assert (settings.data_dir / "workspace").is_dir()
    assert (tmp_path / "first" / "workspace" / "note.md").read_text() == "first"


def test_round_trip_and_timestamped_soft_delete(root):
    assert workspace.list_files() == []
    assert root.is_dir()
    workspace.write_file("数学/chapter.MD", "极限\r\n")
    workspace.write_file(r"数学\chapter.MD", "更新\r\n")
    workspace.write_file("数学/nested/data.json", "{}")
    workspace.write_file("summary.txt", "")
    (root / ".env").write_text("secret")
    (root / "program.py").write_text("code")

    assert workspace.read_file("数学/chapter.MD") == "更新\r\n"
    assert workspace.list_files() == ["summary.txt", "数学/chapter.MD", "数学/nested/data.json"]
    assert workspace.list_files("数学") == ["数学/chapter.MD", "数学/nested/data.json"]

    workspace.delete_file("数学/chapter.MD")
    assert not (root / "数学" / "chapter.MD").exists()
    workspace.write_file("数学/chapter.MD", "next")
    workspace.delete_file("数学/chapter.MD")

    backups = list((root / ".trash").rglob("chapter.MD"))
    assert {file.read_bytes() for file in backups} == {"更新\r\n".encode(), b"next"}
    assert len(backups) == 2
    for backup in backups:
        datetime.strptime(backup.parent.name.split("-", 1)[0], "%Y%m%dT%H%M%S%fZ")
        with pytest.raises(workspace.WorkspaceError):
            workspace.read_file(backup.relative_to(root).as_posix())
    assert workspace.list_files() == ["summary.txt", "数学/nested/data.json"]


@pytest.mark.parametrize(
    "path",
    [
        "", ".", "../outside.md", "nested/../../outside.md", r"nested\..\outside.md",
        "/tmp/absolute.md", r"\absolute.md", r"\\server\share\doc.md",
        r"\\?\C:\doc.md", "C:/absolute.md", r"C:\absolute.md", "C:relative.md",
        "nested/C:relative.md", ".git/config.txt", ".env", "dir/.trash/backup.md",
        ".trash/backup.md", "nested /file.md", "nested./file.md", "NUL.md",
        "notes.md:stream", "bad\0name.md",
    ],
)
def test_unsafe_paths_rejected(root, path):
    for operation in (workspace.read_file, workspace.delete_file):
        with pytest.raises(workspace.WorkspaceError) as error:
            operation(path)
        assert error.value.status_code == 400
    with pytest.raises(workspace.WorkspaceError):
        workspace.write_file(path, "unsafe")
    assert list(root.iterdir()) == []


@pytest.mark.parametrize("suffix", [".exe", ".py", ".ps1", ".bat", ".sh", ".js", ".EXE", "", ".md.exe"])
def test_rejects_extensions_on_write_and_soft_delete(root, suffix):
    path = f"program{suffix}"
    with pytest.raises(workspace.WorkspaceError):
        workspace.write_file(path, "unsafe")
    existing = root / path
    assert not existing.exists()
    existing.write_text("untouched")
    with pytest.raises(workspace.WorkspaceError):
        workspace.delete_file(path)
    assert existing.read_text() == "untouched"
    assert not (root / ".trash").exists()


def test_limit_measured_in_utf8_bytes_and_failed_write_preserves_file(root):
    exact = "汉" * (workspace.MAX_FILE_BYTES // 3) + "xx"
    assert len(exact.encode()) == workspace.MAX_FILE_BYTES
    workspace.write_file("notes.txt", exact)
    assert workspace.read_file("notes.txt") == exact
    with pytest.raises(workspace.WorkspaceError, match="2 MiB"):
        workspace.write_file("notes.txt", exact + "x")
    assert workspace.read_file("notes.txt") == exact
    with (root / "notes.txt").open("ab") as file:
        file.write(b"x")
    with pytest.raises(workspace.WorkspaceError, match="2 MiB"):
        workspace.read_file("notes.txt")
    (root / "binary.txt").write_bytes(b"\xff")
    with pytest.raises(workspace.WorkspaceError):
        workspace.read_file("binary.txt")


def _link_directory(link, target):
    if os.name == "nt":
        subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
            check=True,
            capture_output=True,
        )
    else:
        link.symlink_to(target, target_is_directory=True)


def test_linked_directory_cannot_escape(root, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    outside_file = outside / "private.md"
    outside_file.write_text("private")
    workspace.write_file("safe.md", "safe")
    _link_directory(root / "linked", outside)

    for operation in (workspace.read_file, workspace.delete_file):
        with pytest.raises(workspace.WorkspaceError):
            operation("linked/private.md")
    with pytest.raises(workspace.WorkspaceError):
        workspace.write_file("linked/fresh.md", "escape")
    with pytest.raises(workspace.WorkspaceError):
        workspace.list_files("linked")
    assert workspace.list_files() == ["safe.md"]
    assert list(outside.iterdir()) == [outside_file]
    assert outside_file.read_text() == "private"


@pytest.mark.parametrize("location", ["workspace", ".trash"])
def test_linked_workspace_or_trash_root_is_rejected(root, tmp_path, location):
    outside = tmp_path / "outside"
    outside.mkdir()
    if location == "workspace":
        root.parent.mkdir()
        _link_directory(root, outside)
        with pytest.raises(workspace.WorkspaceError):
            workspace.list_files()
        with pytest.raises(workspace.WorkspaceError):
            workspace.write_file("test.md", "safe")
    else:
        workspace.write_file("test.md", "safe")
        _link_directory(root / ".trash", outside)
        with pytest.raises(workspace.WorkspaceError):
            workspace.delete_file("test.md")
        assert workspace.read_file("test.md") == "safe"
    assert list(outside.iterdir()) == []


def test_hard_link_cannot_expose_other_files(root, tmp_path):
    outside = tmp_path / "private.md"
    outside.write_text("private")
    assert workspace.list_files() == []
    (root / "linked.md").hardlink_to(outside)
    for operation in (workspace.read_file, workspace.delete_file):
        with pytest.raises(workspace.WorkspaceError):
            operation("linked.md")
    with pytest.raises(workspace.WorkspaceError):
        workspace.write_file("linked.md", "escape")
    assert workspace.list_files() == []
    assert outside.read_text() == "private"


def test_file_symlink_cannot_expose_other_files(root, tmp_path):
    outside = tmp_path / "private.md"
    outside.write_text("private")
    assert workspace.list_files() == []
    try:
        (root / "linked.md").symlink_to(outside)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("当前 Windows 用户无创建文件符号链接的权限")
        raise
    for operation in (workspace.read_file, workspace.delete_file):
        with pytest.raises(workspace.WorkspaceError):
            operation("linked.md")
    with pytest.raises(workspace.WorkspaceError):
        workspace.write_file("linked.md", "escape")
    assert workspace.list_files() == []
    assert outside.read_text() == "private"


def test_router_end_to_end(root):
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        url = "/workspace/file"
        doc = {"path": "sub/note.html", "content": "<p>笔记</p>"}
        assert client.get("/workspace/files").json() == {"files": []}
        assert client.put(url, json=doc).status_code == 200
        assert client.get("/workspace/files", params={"subdir": "sub"}).json() == {
            "files": ["sub/note.html"],
        }
        assert client.get(url, params={"path": doc["path"]}).json() == doc
        assert client.delete(url, params={"path": doc["path"]}).status_code == 200
        assert client.get(url, params={"path": doc["path"]}).status_code == 404
        assert client.delete(url, params={"path": doc["path"]}).status_code == 404
        assert client.get("/workspace/files", params={"subdir": "missing"}).status_code == 404
        assert client.get("/workspace/files", params={"subdir": ".trash"}).status_code == 400
        assert client.get(url, params={"path": "../private.md"}).status_code == 400
        assert client.get(url).status_code == 400
        assert client.put(url, json={"path": "note.md"}).status_code == 400
        assert client.put(url, json={**doc, "path": "note.ps1"}).status_code == 400
    assert [backup.read_text(encoding="utf-8") for backup in root.glob(".trash/*/*.html")] == [
        doc["content"],
    ]
