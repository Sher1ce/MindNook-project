"""Application Entry for the MindNook desktop app.

`main()` starts FastAPI on a local port, waits for the health endpoint, and
opens the desktop window. The smoke test exits after the health check.
"""
from __future__ import annotations

import argparse
import multiprocessing
from pathlib import Path
import socket
import sys
import threading
import time
import urllib.request
import webbrowser


def _ensure_backend_path() -> Path:
    if getattr(sys, "frozen", False):
        bundle_dir = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent)).resolve()
    else:
        bundle_dir = Path(__file__).resolve().parent
    backend_dir = bundle_dir / "backend"
    if backend_dir.is_dir() and str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))
    return bundle_dir


def _redirect_windowed_stdio(log_dir: Path) -> None:
    """PyInstaller --windowed 模式下 stdout/stderr 为 None，重定向到日志文件避免 uvicorn 崩溃。"""
    if sys.stdout is not None and sys.stderr is not None:
        return
    log_dir.mkdir(parents=True, exist_ok=True)
    stream = (log_dir / "desktop.log").open("a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def find_free_port(host: str = "127.0.0.1", preferred: int = 8000) -> int:
    for candidate in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, candidate))
                return int(sock.getsockname()[1])
            except OSError:
                continue
    raise RuntimeError("无法分配可用的本地端口")


def wait_for_server(base_url: str, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    health_url = f"{base_url}/api/health"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1.0) as response:
                if response.status == 200:
                    return True
        except Exception:
            time.sleep(0.1)
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MindNook 桌面端启动器")
    parser.add_argument("--host", default="127.0.0.1", help="本地监听地址")
    parser.add_argument("--port", type=int, default=8000, help="首选本地端口（占用时自动顺延）")
    parser.add_argument("--browser", action="store_true", help="使用系统默认浏览器代替内置桌面窗口")
    parser.add_argument("--smoke-test", action="store_true", help="启动服务并完成自检后自动退出")
    args = parser.parse_args(argv)

    _ensure_backend_path()
    from app.config import BUNDLE_DIR, ROOT_DIR
    from app.main import create_app
    import uvicorn

    _redirect_windowed_stdio(ROOT_DIR / "logs")
    port = find_free_port(args.host, args.port)
    base_url = f"http://{args.host}:{port}"

    app = create_app(dist_dir=BUNDLE_DIR / "frontend" / "dist")
    config = uvicorn.Config(app, host=args.host, port=port, log_level="warning", log_config=None)
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None

    thread = threading.Thread(target=server.run, name="ai-learner-backend", daemon=True)
    thread.start()

    try:
        if not wait_for_server(base_url):
            raise RuntimeError(f"本地后端服务启动超时：{base_url}")

        if args.smoke_test:
            return 0

        if not args.browser:
            try:
                import webview  # type: ignore[import-untyped]
            except ImportError:
                webview = None
        else:
            webview = None

        if webview is not None:
            class _DesktopApi:
                """桌面端 JS 桥接能力：绕过 WebView2 对 blob 下载的拦截，提供原生另存为对话框。"""

                def save_markdown(self, filename: str, content: str) -> dict[str, object]:
                    win = webview.active_window()
                    if win is None:
                        return {"saved": False, "error": "窗口未就绪"}
                    safe_name = "".join(
                        "_" if ch in '\\/:*?"<>|' else ch for ch in (filename or "对话记录.md")
                    ).strip() or "对话记录.md"
                    if not safe_name.lower().endswith(".md"):
                        safe_name += ".md"
                    save_dialog = getattr(getattr(webview, "FileDialog", None), "SAVE", None) or webview.SAVE_DIALOG
                    selected = win.create_file_dialog(
                        save_dialog,
                        save_filename=safe_name,
                        file_types=("Markdown (*.md)", "All files (*.*)"),
                    )
                    if not selected:
                        return {"saved": False, "cancelled": True}
                    target = selected[0] if isinstance(selected, (list, tuple)) else selected
                    Path(target).write_text(content or "", encoding="utf-8")
                    return {"saved": True, "path": str(target)}

                def open_external_url(self, url: str) -> dict[str, object]:
                    target = (url or "").strip()
                    if not target.startswith(("https://", "http://")):
                        return {"opened": False, "error": "仅支持 http/https 链接"}
                    webbrowser.open(target)
                    return {"opened": True}

                def get_desktop_info(self) -> dict[str, object]:
                    return {"is_desktop": True, "platform": sys.platform, "app": "MindNook"}

            icon_path = BUNDLE_DIR / "backend" / "app" / "assets" / "icon.ico"
            webview.create_window(
                "MindNook · 智能学习助手",
                base_url,
                width=1360,
                height=860,
                min_size=(960, 640),
                background_color="#FAF9F6",
                text_select=True,
                js_api=_DesktopApi(),
            )
            webview.start(icon=str(icon_path) if icon_path.exists() else None, debug=False)
        else:
            webbrowser.open(base_url)
            while thread.is_alive() and not server.should_exit:
                time.sleep(0.3)
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
