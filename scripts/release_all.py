"""One-command MindNook release pipeline (quality gate, cloud tarball, optional Developer Edition rebuild)."""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
PY_BIN = str(VENV_PYTHON if VENV_PYTHON.is_file() else sys.executable)


def _run(cmd: list[str], *, label: str) -> None:
    print(f"\n=== {label} ===")
    print("$", " ".join(cmd))
    res = subprocess.run(cmd, cwd=ROOT, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"{label} failed with exit code {res.returncode}")


def sync_dev_edition() -> Path:
    stage = ROOT / "dist" / "MindNook-Dev"
    dev_dir = ROOT / "dist" / "MindNook-开发者版本"
    legacy_dir = ROOT / "dist" / "AI-learner-本地测试版"
    if legacy_dir.is_dir() and not dev_dir.exists():
        legacy_dir.rename(dev_dir)
    dev_dir.mkdir(parents=True, exist_ok=True)
    if (dev_dir / "_internal").is_dir():
        shutil.rmtree(dev_dir / "_internal")
    exe_dst = dev_dir / "MindNook-开发者版本.exe"
    exe_dst.unlink(missing_ok=True)
    (dev_dir / "AI-learner.exe").unlink(missing_ok=True)
    shutil.move(str(stage / "_internal"), str(dev_dir / "_internal"))
    shutil.move(str(stage / "MindNook-Dev.exe"), str(exe_dst))
    shutil.copy2(stage / "portable.flag", dev_dir / "portable.flag")
    shutil.rmtree(stage, ignore_errors=True)
    (ROOT / "MindNook-Dev.spec").unlink(missing_ok=True)
    return exe_dst


def main() -> int:
    parser = argparse.ArgumentParser(description="MindNook 一键发版与校验流水线")
    parser.add_argument("--skip-verify", action="store_true", help="跳过 scripts/quality_gate.py --fast")
    parser.add_argument("--rebuild-dev", action="store_true", help="重建 dist/MindNook-开发者版本 并执行 --smoke-test")
    parser.add_argument("--dry-run", action="store_true", help="仅展示发版检查清单，不写入产物")
    args = parser.parse_args()

    cloud_tar = ROOT / "dist" / "cloud-release" / "MindNook-cloud-src.tar.gz"
    desktop_zip = ROOT / "dist" / "downloads" / "MindNook-Windows-Desktop.zip"
    dev_exe = ROOT / "dist" / "MindNook-开发者版本" / "MindNook-开发者版本.exe"

    if args.dry_run:
        print("Release pipeline plan:")
        print(f"  1. Fast quality gate: {'SKIP' if args.skip_verify else 'RUN scripts/quality_gate.py --fast'}")
        print("  2. Cloud tarball: RUN scripts/pack_cloud_release.py")
        print(f"  3. Developer Edition rebuild: {'RUN build_desktop.py + sync + --smoke-test' if args.rebuild_dev else 'SKIP'}")
        print(f"Artifacts status -> cloud_tar={cloud_tar.is_file()}, desktop_zip={desktop_zip.is_file()}, dev_exe={dev_exe.is_file()}")
        return 0

    if not args.skip_verify:
        _run([PY_BIN, "scripts/quality_gate.py", "--fast"], label="Quality gate (--fast)")

    _run([PY_BIN, "scripts/pack_cloud_release.py"], label="Pack cloud release tarball")

    if args.rebuild_dev:
        _run([PY_BIN, "scripts/build_desktop.py", "--name", "MindNook-Dev"], label="Build MindNook Developer Edition")
        synced_exe = sync_dev_edition()
        _run([str(synced_exe), "--smoke-test"], label="Smoke-test MindNook Developer Edition")

    print("\n=== RELEASE ARTIFACTS READY ===")
    for label, path in (
        ("Cloud source tarball", cloud_tar),
        ("Cloud Windows thin client", desktop_zip),
        ("Local Developer Edition", dev_exe),
    ):
        if path.is_file():
            size_mb = path.stat().st_size / (1024 * 1024)
            print(f"  [OK] {label}: {path} ({size_mb:.2f} MB)")
        else:
            print(f"  [--] {label}: missing ({path})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
