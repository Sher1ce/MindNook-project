"""AI-learner Windows 桌面端 (.exe) 打包脚本。

支持两种分发模式：
1. 标准分发版（默认）：不内置个人 .env，用户首次打开软件在「设置 -> 模型与 API 密钥配置」中填入单个 API Key 即可使用。
2. 老师验收版（--include-env）：将当前项目根目录的 .env 一并打入发行目录，方便老师双击 AI-learner.exe 零配置直接验收。

使用 --trial-days N 可在发行目录生成同学内测授权文件。
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
ICON_PATH = ROOT / "backend" / "app" / "assets" / "icon.ico"

REQUIRED_ASSETS = (
    (ROOT / "frontend" / "dist", "frontend/dist"),
    (ROOT / "backend" / "data" / "cet_words.json", "backend/data"),
    (ROOT / "backend" / "data" / "packs", "backend/data/packs"),
    (ROOT / "backend" / "app" / "assets", "backend/app/assets"),
)

HIDDEN_IMPORTS = (
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
)


def verify_assets() -> list[tuple[Path, str]]:
    missing = [src for src, _ in REQUIRED_ASSETS if not src.exists()]
    if missing:
        formatted = ", ".join(path.relative_to(ROOT).as_posix() for path in missing)
        raise FileNotFoundError(f"缺少打包所需的内置资源：{formatted}（请先在 frontend 目录执行 npm run build）")
    return list(REQUIRED_ASSETS)


def _release_dir(name: str, *, onefile: bool, trial: bool) -> Path:
    dist = ROOT / "dist"
    if onefile:
        # A sidecar in the shared dist root would affect every onefile executable there.
        return dist / "trial-onefile" / name if trial else dist
    return dist / name


def build_pyinstaller_command(*, onefile: bool = False, console: bool = False,
                              name: str = "AI-learner", trial: bool = False) -> list[str]:
    assets = verify_assets()
    sep = ";" if os.name == "nt" else ":"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--name",
        name,
        "--onefile" if onefile else "--onedir",
        "--console" if console else "--windowed",
        "--paths",
        str(ROOT / "backend"),
    ]
    if ICON_PATH.exists():
        cmd.extend(["--icon", str(ICON_PATH)])
    if onefile and trial:
        cmd.extend(["--distpath", str(_release_dir(name, onefile=True, trial=True))])
    for src, dest in assets:
        cmd.extend(["--add-data", f"{src}{sep}{dest}"])
    for module in HIDDEN_IMPORTS:
        cmd.extend(["--hidden-import", module])
    for pkg in ("rapidocr_onnxruntime", "webview"):
        cmd.extend(["--collect-all", pkg])
    cmd.append(str(ROOT / "desktop_main.py"))
    return cmd


def finalize_release_dir(*, name: str = "AI-learner", onefile: bool = False,
                         portable: bool = True, include_env: bool = False,
                         trial_expires_at: datetime | None = None) -> Path:
    target_dir = _release_dir(name, onefile=onefile, trial=trial_expires_at is not None)
    target_dir.mkdir(parents=True, exist_ok=True)
    if portable:
        (target_dir / "portable.flag").write_text(
            "portable=1\n", encoding="utf-8"
        )
    if include_env and (ROOT / ".env").is_file():
        shutil.copy2(ROOT / ".env", target_dir / ".env")
    license_path = target_dir / "trial_license.json"
    if trial_expires_at is not None:
        license_path.write_text(
            json.dumps({"expires_at": trial_expires_at.isoformat(), "label": "同学内测版"},
                       ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    elif not onefile:
        license_path.unlink(missing_ok=True)
    return target_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建 AI-learner 桌面端可执行程序")
    parser.add_argument("--name", default="AI-learner", help="输出程序名称")
    parser.add_argument("--onefile", action="store_true", help="打包为单文件 .exe（默认推荐 --onedir 启动更快）")
    parser.add_argument("--console", action="store_true", help="保留调试控制台窗口")
    parser.add_argument("--no-portable", action="store_true", help="使用系统 %LOCALAPPDATA%/AI-learner 而非便携目录")
    parser.add_argument("--include-env", action="store_true", help="将当前 .env 复制到发行目录（用于老师验收版）")
    parser.add_argument("--trial-days", type=int, metavar="N", help="生成同学内测授权，N 为正整数天数")
    parser.add_argument("--dry-run", action="store_true", help="仅校验资源并打印 PyInstaller 命令，不执行实际打包")
    args = parser.parse_args(argv)

    trial_expires_at = None
    if args.trial_days is not None:
        if args.trial_days <= 0:
            parser.error("--trial-days 必须是正整数")
        try:
            trial_expires_at = datetime.now(timezone.utc) + timedelta(days=args.trial_days)
        except OverflowError:
            parser.error("--trial-days 超出支持的时间范围")
    cmd = build_pyinstaller_command(
        onefile=args.onefile, console=args.console, name=args.name, trial=trial_expires_at is not None,
    )
    print("PyInstaller 命令：", " ".join(cmd))
    if args.dry_run:
        return 0

    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        return result.returncode

    release_dir = finalize_release_dir(
        name=args.name,
        onefile=args.onefile,
        portable=not args.no_portable,
        include_env=args.include_env,
        trial_expires_at=trial_expires_at,
    )
    print(f"桌面端打包完成，输出目录：{release_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
