"""构建 MindNook 纯净云端桌面客户端 (.exe -> dist/MindNook-云端桌面端 & dist/downloads/MindNook-Windows-Desktop.zip)。

打包产物仅包含 pywebview 轻壳，不内置本地后端、SQLite 数据库或任何个人 API 密钥，
适合上传至云端网站供老师与同学下载后直连云端服务。
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ICON_PATH = ROOT / "backend" / "app" / "assets" / "icon.ico"

EXCLUDES = (
    "torch", "numpy", "scipy", "sympy", "sqlalchemy", "fastapi", "starlette",
    "pydantic", "uvicorn", "rapidocr_onnxruntime", "onnxruntime", "cv2", "PIL",
    "pdfplumber", "docx", "bs4", "trafilatura", "openai", "httpx", "pytest",
)

README_TEXT = """MindNook 云端桌面客户端（纯净版）
================================

使用说明：
1. 解压本压缩包到任意文件夹后，直接双击 MindNook.exe 即可使用。
2. 默认连接云端官方地址：https://mindnook.cn，登录后会在本机保留登录态。
3. 如需临时连接其他内测/测试服务器，可在 MindNook.exe 同目录新建 server.json，内容例如：
   {"url": "http://127.0.0.1:8000"}
"""


def build_command(*, console: bool = False) -> list[str]:
    sep = ";" if os.name == "nt" else ":"
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onedir",
        "--console" if console else "--windowed",
        "--name", "MindNook",
        "--collect-all", "webview",
    ]
    if ICON_PATH.exists():
        cmd.extend(["--icon", str(ICON_PATH), "--add-data", f"{ICON_PATH}{sep}."])
    for mod in EXCLUDES:
        cmd.extend(["--exclude-module", mod])
    cmd.append(str(ROOT / "desktop_client.py"))
    return cmd


def package_zip(release_dir: Path, zip_path: Path) -> Path:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file in sorted(release_dir.rglob("*")):
            if file.is_file():
                zf.write(file, arcname=f"MindNook/{file.relative_to(release_dir).as_posix()}")
    return zip_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建 MindNook 纯净云端桌面端及网站下载压缩包")
    parser.add_argument("--console", action="store_true", help="保留调试控制台")
    parser.add_argument("--dry-run", action="store_true", help="仅打印 PyInstaller 命令")
    args = parser.parse_args(argv)

    cmd = build_command(console=args.console)
    print("PyInstaller 命令：", " ".join(cmd))
    if args.dry_run:
        return 0

    res = subprocess.run(cmd, cwd=ROOT)
    if res.returncode != 0:
        return res.returncode

    raw_dir = ROOT / "dist" / "MindNook"
    release_dir = ROOT / "dist" / "MindNook-云端桌面端"
    if release_dir.exists():
        shutil.rmtree(release_dir)
    shutil.copytree(raw_dir, release_dir)
    (release_dir / "使用说明.txt").write_text(README_TEXT, encoding="utf-8")

    zip_path = package_zip(release_dir, ROOT / "dist" / "downloads" / "MindNook-Windows-Desktop.zip")
    size_mb = zip_path.stat().st_size / (1024 * 1024)
    print(f"纯净桌面端目录：{release_dir}")
    print(f"网站下载压缩包：{zip_path} ({size_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
