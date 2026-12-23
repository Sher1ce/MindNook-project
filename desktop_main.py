"""Application Entry for the MindNook desktop app.

`main()` starts FastAPI on a local port, waits for the health endpoint, and
opens the desktop window. The smoke test exits after the health check.
"""
from __future__ import annotations

import argparse
import ctypes
import multiprocessing
from pathlib import Path
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

from desktop_win32 import (
    DEFAULT_WINDOW_TITLE,
    SingleInstanceGuard,
    TrayController,
    bring_window_to_front,
    is_window_foreground,
    is_window_iconic,
    is_window_visible,
)


_WIN_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_WIN_DWMWA_USE_IMMERSIVE_DARK_MODE_LEGACY = 19
_WIN_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_WIN_DWMWA_BORDER_COLOR = 34
_WIN_DWMWA_CAPTION_COLOR = 35
_WIN_DWMWCP_ROUND = 2


def _get_windows_hwnd(win: object) -> int:
    """尽量从 pywebview 窗口对象获取 Win32 HWND，失败返回 0。"""
    if sys.platform != "win32" or win is None:
        return 0
    try:
        native = getattr(win, "native", None)
        if native is not None:
            handle = getattr(native, "Handle", None)
            if handle is not None:
                if hasattr(handle, "ToInt64"):
                    hwnd = int(handle.ToInt64())
                else:
                    hwnd = int(handle)
                if hwnd:
                    return hwnd
    except Exception:
        pass
    try:
        title = getattr(win, "title", None)
        if isinstance(title, str) and title:
            hwnd = int(ctypes.windll.user32.FindWindowW(None, title))
            if hwnd:
                return hwnd
    except Exception:
        pass
    return 0


def _apply_windows_dwm_attributes(win: object, theme: str) -> None:
    """同步 Windows 11 沉浸式深浅色、窗口圆角与边框色；失败静默忽略。"""
    if sys.platform != "win32":
        return
    hwnd = _get_windows_hwnd(win)
    if not hwnd:
        return
    is_dark = theme == "night"
    try:
        dwmapi = ctypes.windll.dwmapi
        dark_val = ctypes.c_int(1 if is_dark else 0)
        res = dwmapi.DwmSetWindowAttribute(
            hwnd,
            _WIN_DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(dark_val),
            ctypes.sizeof(dark_val),
        )
        if res != 0:
            dwmapi.DwmSetWindowAttribute(
                hwnd,
                _WIN_DWMWA_USE_IMMERSIVE_DARK_MODE_LEGACY,
                ctypes.byref(dark_val),
                ctypes.sizeof(dark_val),
            )
        corner_pref = ctypes.c_int(_WIN_DWMWCP_ROUND)
        dwmapi.DwmSetWindowAttribute(
            hwnd,
            _WIN_DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(corner_pref),
            ctypes.sizeof(corner_pref),
        )
        # COLORREF 为 0x00BBGGRR：night(#141413 / #2A2926)，paper(#FAF9F6 / #E5E1D8)
        caption_color = ctypes.c_int(0x00131414 if is_dark else 0x00F6F9FA)
        border_color = ctypes.c_int(0x0026292A if is_dark else 0x00D8E1E5)
        dwmapi.DwmSetWindowAttribute(
            hwnd,
            _WIN_DWMWA_CAPTION_COLOR,
            ctypes.byref(caption_color),
            ctypes.sizeof(caption_color),
        )
        dwmapi.DwmSetWindowAttribute(
            hwnd,
            _WIN_DWMWA_BORDER_COLOR,
            ctypes.byref(border_color),
            ctypes.sizeof(border_color),
        )
    except Exception:
        pass


def _is_windows_zoomed(win: object) -> bool | None:
    """查询 Windows 窗口当前是否最大化，无法获取时返回 None。"""
    if sys.platform != "win32":
        return None
    hwnd = _get_windows_hwnd(win)
    if not hwnd:
        return None
    try:
        return bool(ctypes.windll.user32.IsZoomed(hwnd))
    except Exception:
        return None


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

    guard: SingleInstanceGuard | None = None
    if not args.smoke_test and not args.browser:
        guard = SingleInstanceGuard(window_title=DEFAULT_WINDOW_TITLE)
        if not guard.is_primary:
            return 0

    server: uvicorn.Server | None = None
    thread: threading.Thread | None = None
    tray: TrayController | None = None

    try:
        port = find_free_port(args.host, args.port)
        base_url = f"http://{args.host}:{port}"

        app = create_app(dist_dir=BUNDLE_DIR / "frontend" / "dist")
        config = uvicorn.Config(app, host=args.host, port=port, log_level="warning", log_config=None)
        server = uvicorn.Server(config)
        server.install_signal_handlers = lambda: None

        thread = threading.Thread(target=server.run, name="ai-learner-backend", daemon=True)
        thread.start()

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
            allow_exit = False
            hidden_to_tray = False

            def _should_hide_on_close() -> bool:
                return (not allow_exit) and (tray is not None and tray.is_running)

            def _hide_main_window(win: object) -> None:
                nonlocal hidden_to_tray
                hidden_to_tray = True
                try:
                    win.hide()  # type: ignore[attr-defined]
                except Exception:
                    pass

            def _show_main_window(win: object, theme: str) -> None:
                nonlocal hidden_to_tray
                hidden_to_tray = False
                try:
                    win.show()  # type: ignore[attr-defined]
                except Exception:
                    pass
                hwnd = _get_windows_hwnd(win)
                if hwnd and is_window_iconic(hwnd):
                    try:
                        win.restore()  # type: ignore[attr-defined]
                    except Exception:
                        pass
                if hwnd:
                    bring_window_to_front(hwnd)
                _apply_windows_dwm_attributes(win, theme)

            class _DesktopApi:
                """桌面端 JS 桥接能力：绕过 WebView2 对 blob 下载的拦截，并提供无边框窗口控制与主题同步。"""

                def __init__(self) -> None:
                    self._window: object | None = None
                    self._maximized = False
                    self._theme = "paper"

                def attach_window(self, win: object) -> None:
                    self._window = win

                def _resolve_window(self) -> object | None:
                    return self._window or webview.active_window()

                def _current_maximized(self, win: object | None) -> bool:
                    zoomed = _is_windows_zoomed(win)
                    if zoomed is not None:
                        self._maximized = zoomed
                    return self._maximized

                def save_markdown(self, filename: str, content: str) -> dict[str, object]:
                    win = self._resolve_window()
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

                def window_minimize(self) -> dict[str, object]:
                    win = self._resolve_window()
                    if win is None:
                        return {"ok": False}
                    win.minimize()
                    return {"ok": True}

                def window_toggle_maximize(self) -> dict[str, object]:
                    win = self._resolve_window()
                    if win is None:
                        return {"maximized": False}
                    if self._current_maximized(win):
                        win.restore()
                        self._maximized = False
                    else:
                        win.maximize()
                        self._maximized = True
                    return {"maximized": self._maximized}

                def window_close(self) -> dict[str, object]:
                    win = self._resolve_window()
                    if win is None:
                        return {"ok": False}
                    if _should_hide_on_close():
                        _hide_main_window(win)
                        return {"ok": True, "hidden": True}
                    win.destroy()
                    return {"ok": True}

                def window_is_maximized(self) -> dict[str, object]:
                    win = self._resolve_window()
                    if win is None:
                        return {"maximized": False}
                    return {"maximized": self._current_maximized(win)}

                def sync_theme(self, theme: str) -> dict[str, object]:
                    normalized = "night" if theme == "night" else "paper"
                    self._theme = normalized
                    win = self._resolve_window()
                    if win is not None:
                        _apply_windows_dwm_attributes(win, normalized)
                    return {"ok": True, "theme": normalized}

            desktop_api = _DesktopApi()
            icon_path = BUNDLE_DIR / "backend" / "app" / "assets" / "icon.ico"
            window = webview.create_window(
                DEFAULT_WINDOW_TITLE,
                base_url,
                width=1360,
                height=860,
                min_size=(960, 640),
                background_color="#FAF9F6",
                frameless=True,
                easy_drag=False,
                text_select=True,
                js_api=desktop_api,
            )
            desktop_api.attach_window(window)

            def _on_tray_show() -> None:
                _show_main_window(window, desktop_api._theme)

            def _on_tray_toggle() -> None:
                hwnd = _get_windows_hwnd(window)
                if hidden_to_tray or (hwnd and (not is_window_visible(hwnd) or is_window_iconic(hwnd))):
                    _show_main_window(window, desktop_api._theme)
                elif hwnd and is_window_foreground(hwnd):
                    _hide_main_window(window)
                else:
                    _show_main_window(window, desktop_api._theme)

            def _on_tray_quit() -> None:
                nonlocal allow_exit
                allow_exit = True
                if tray is not None:
                    tray.stop()
                try:
                    window.destroy()
                except Exception:
                    pass

            tray = TrayController(
                icon_path=icon_path if icon_path.exists() else None,
                on_show=_on_tray_show,
                on_toggle=_on_tray_toggle,
                on_quit=_on_tray_quit,
            )

            def _on_shown() -> None:
                _apply_windows_dwm_attributes(window, desktop_api._theme)
                if tray is not None:
                    tray.start()

            def _on_closing() -> bool:
                if _should_hide_on_close():
                    _hide_main_window(window)
                    return False
                return True

            events = getattr(window, "events", None)
            if events is not None:
                if hasattr(events, "shown"):
                    events.shown += _on_shown
                if hasattr(events, "closing"):
                    events.closing += _on_closing
                if hasattr(events, "maximized"):
                    events.maximized += lambda: setattr(desktop_api, "_maximized", True)
                if hasattr(events, "restored"):
                    events.restored += lambda: setattr(desktop_api, "_maximized", False)

            webview.start(icon=str(icon_path) if icon_path.exists() else None, debug=False)
        else:
            webbrowser.open(base_url)
            while thread.is_alive() and not server.should_exit:
                time.sleep(0.3)
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        if tray is not None:
            tray.stop()
        if server is not None:
            server.should_exit = True
        if thread is not None:
            thread.join(timeout=5.0)
        if guard is not None:
            guard.release()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
