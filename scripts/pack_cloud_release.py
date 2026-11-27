"""Build a clean source tarball for Alibaba Cloud ECS deployment."""
from __future__ import annotations

import secrets
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "dist" / "cloud-release"
OUT_TAR = OUT_DIR / "MindNook-cloud-src.tar.gz"
DESKTOP_ZIP = ROOT / "dist" / "downloads" / "MindNook-Windows-Desktop.zip"

SKIP_PARTS = {
    ".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache",
    "node_modules", "dist", "build", "data", "logs", ".agent-collab", ".taste-skill", ".b2_tmp",
    "samples", "docs", "tests",
}
SKIP_FILES = {".env", ".env.local"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".db", ".db-wal", ".db-shm", ".zip"}


def should_include(rel: Path) -> bool:
    if any(part in SKIP_PARTS for part in rel.parts):
        return False
    if rel.name in SKIP_FILES:
        return False
    if rel.suffix.lower() in SKIP_SUFFIXES:
        return False
    if rel.parts[:2] == ("frontend", "dist"):
        return False
    return True


def build_tarball() -> tuple[Path, int]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    count = 0
    with tarfile.open(OUT_TAR, "w:gz") as tar:
        for path in sorted(ROOT.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(ROOT)
            if not should_include(rel):
                continue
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
