"""Build a clean source tarball for Alibaba Cloud ECS deployment."""
from __future__ import annotations

import os
import secrets
import tarfile
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "dist" / "cloud-release"
OUT_TAR = OUT_DIR / "MindNook-cloud-src.tar.gz"
DESKTOP_ZIP = ROOT / "dist" / "downloads" / "MindNook-Windows-Desktop.zip"
UPDATE_SCRIPT = Path("scripts/update_cloud.sh")

SKIP_ANY_DIRS = {
    ".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache",
    "node_modules",
}
SKIP_ROOT_DIRS = {
    "dist", "build", "data", "backups", "logs", ".agent-collab", ".taste-skill", ".b2_tmp",
    "samples", "docs", "tests", "mobile-android",
}
SKIP_SUFFIXES = {
    ".pyc", ".pyo", ".db", ".db-wal", ".db-shm", ".db-journal", ".zip",
    ".key", ".pem", ".crt", ".p12", ".pfx", ".sqlite", ".sqlite3", ".log",
}


def should_include(rel: Path) -> bool:
    if any(part in SKIP_ANY_DIRS for part in rel.parts):
        return False
    if rel.parts and rel.parts[0] in SKIP_ROOT_DIRS:
        return False
    name = rel.name.lower()
    if (name == ".env" or name.startswith(".env.")) and not name.endswith(".example"):
        return False
    if rel.suffix.lower() in SKIP_SUFFIXES:
        return False
    if rel.parts[:2] in {("frontend", "dist"), ("scripts", "data")}:
        return False
    return True


def _iter_source_files() -> list[Path]:
    collected: list[Path] = []
    for root_str, dirnames, filenames in os.walk(ROOT, topdown=True, onerror=lambda _err: None):
        root_path = Path(root_str)
        rel_root = root_path.relative_to(ROOT)
        kept_dirs: list[str] = []
        for dirname in dirnames:
            if dirname in SKIP_ANY_DIRS or dirname.startswith(".pytest-") or dirname.startswith("Projectsstudy-agent"):
                continue
            if rel_root == Path(".") and dirname in SKIP_ROOT_DIRS:
                continue
            if (rel_root / dirname).parts in {("frontend", "dist"), ("scripts", "data")}:
                continue
            kept_dirs.append(dirname)
        dirnames[:] = kept_dirs
        for filename in filenames:
            file_path = root_path / filename
            if not file_path.is_symlink() and should_include(file_path.relative_to(ROOT)):
                collected.append(file_path)
    collected.sort()
    return collected


def build_tarball() -> tuple[Path, int]:
    updater = ROOT / UPDATE_SCRIPT
    updater_content = updater.read_bytes().replace(b"\r\n", b"\n")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    count = 0
    with tarfile.open(OUT_TAR, "w:gz") as tar:
        for path in _iter_source_files():
            rel = path.relative_to(ROOT)
            if rel == UPDATE_SCRIPT:
                entry = tar.gettarinfo(str(path), rel.as_posix())
                entry.size = len(updater_content)
                entry.mode = 0o755
                tar.addfile(entry, BytesIO(updater_content))
            else:
                tar.add(path, arcname=rel.as_posix())
            count += 1
    return OUT_TAR, count


def main() -> int:
    tar_path, count = build_tarball()
    size_mb = tar_path.stat().st_size / (1024 * 1024)
    print(f"[OK] Packed {count} files -> {tar_path} ({size_mb:.2f} MB)")
    if DESKTOP_ZIP.is_file():
        z_mb = DESKTOP_ZIP.stat().st_size / (1024 * 1024)
        print(f"[OK] Desktop client ready -> {DESKTOP_ZIP} ({z_mb:.2f} MB)")
    else:
        print(f"[WARN] Desktop client missing -> {DESKTOP_ZIP}")
    print("\nSuggested fresh secrets for /opt/mindnook/.env:")
    print(f"  AUTH_SECRET_KEY={secrets.token_hex(32)}")
    print(f"  TASK_TOKEN_SECRET={secrets.token_hex(32)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
