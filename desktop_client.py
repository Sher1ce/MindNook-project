"""MindNook 纯净云端桌面端入口：无本地后端与数据库，直连 MindNook 云端服务并持久化登录会话。"""
from __future__ import annotations

import argparse
from html import escape
import json
import multiprocessing
import os
from pathlib import Path
import sys
import urllib.request

DEFAULT_SERVER_URL = "https://mindnook.cn"


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _bundle_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", _app_dir())).resolve()
    return Path(__file__).resolve().parent


def _state_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "MindNook"
    base.mkdir(parents=True, exist_ok=True)
    return base.resolve()


def _redirect_windowed_stdio(log_dir: Path) -> None:
    if sys.stdout is not None and sys.stderr is not None:
        return
    log_dir.mkdir(parents=True, exist_ok=True)
    stream = (log_dir / "client.log").open("a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def normalize_server_url(raw: str | None) -> str:
    value = (raw or "").strip().rstrip("/")
    if not value:
        return DEFAULT_SERVER_URL
    if "://" not in value:
        value = f"https://{value}"
    if not value.startswith(("http://", "https://")):
        raise ValueError("服务器地址必须以 http:// 或 https:// 开头")
    return value


def resolve_server_url(cli_url: str | None = None) -> str:
    if cli_url and cli_url.strip():
        return normalize_server_url(cli_url)
    env_url = os.environ.get("MINDNOOK_SERVER_URL", "").strip()
    if env_url:
        return normalize_server_url(env_url)
    cfg = _app_dir() / "server.json"
    if cfg.is_file():
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("url"), str) and data["url"].strip():
                return normalize_server_url(data["url"])
        except Exception:
            pass
    return DEFAULT_SERVER_URL


def check_server_reachable(base_url: str, timeout: float = 4.0) -> tuple[bool, str]:
    try:
        req = urllib.request.Request(f"{base_url}/api/health", headers={"User-Agent": "MindNook-Desktop/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200, f"HTTP {resp.status}"
    except Exception as exc:
        return False, str(exc)


def build_offline_html(server_url: str, reason: str) -> str:
    safe_url = escape(server_url, quote=True)
    safe_reason = escape(reason or "无法连接服务器", quote=True)
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>MindNook · 连接提示</title>
<style>
  body {{ margin:0; font-family:"Microsoft YaHei UI",system-ui,sans-serif; background:#f6f1e7; color:#1f2924; display:flex; align-items:center; justify-content:center; min-height:100vh; }}
  .card {{ max-width:460px; width:90%; background:#fffdf9; border:1px solid #dfd8cb; border-radius:14px; padding:28px; box-shadow:0 8px 24px rgba(0,0,0,0.06); }}
  h1 {{ margin:0 0 8px; font-size:20px; }}
  p {{ margin:8px 0; font-size:13px; color:#5e6861; line-height:1.6; }}
  code {{ background:#f1ece2; padding:2px 6px; border-radius:4px; font-size:12px; color:#1f2924; }}
  .row {{ display:flex; gap:8px; margin-top:16px; }}
  input {{ flex:1; height:36px; border:1px solid #d5cebf; border-radius:8px; padding:0 10px; font-size:13px; }}
  button {{ height:36px; border:0; border-radius:8px; background:#2f5d50; color:#fff; padding:0 16px; font-size:13px; cursor:pointer; }}
  button:disabled {{ opacity:0.6; }}
  #msg {{ margin-top:10px; font-size:12px; color:#b42318; min-height:18px; }}
</style>
</head>
<body>
  <div class="card">
    <h1>MindNook 桌面客户端</h1>
    <p>暂时无法连接到服务器：<code>{safe_url}</code></p>
    <p>原因：{safe_reason}</p>
    <p>请确认网络通畅或云端服务已启动；如需连接测试地址，可在下方修改：</p>
    <div class="row">
      <input id="url" value="{safe_url}" aria-label="服务器地址" />
      <button id="btn" onclick="connect()">重试连接</button>
    </div>
    <div id="msg"></div>
  </div>
  <script>
    async function connect() {{
      const btn = document.getElementById('btn');
      const msg = document.getElementById('msg');
      const url = document.getElementById('url').value.trim();
      btn.disabled = true;
      msg.textContent = '正在尝试连接…';
      try {{
        const res = await window.pywebview.api.reconnect(url);
        if (!res.ok) msg.textContent = '仍无法连接：' + (res.error || '请检查网络与地址');
      }} catch (e) {{
        msg.textContent = '连接失败：' + e;
      }} finally {{
        btn.disabled = false;
      }}
    }}
  </script>
</body>
</html>"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MindNook 纯净云端桌面端")
    parser.add_argument("--url", default=None, help="MindNook 服务端地址（默认 https://mindnook.cn）")
    parser.add_argument("--smoke-test", action="store_true", help="验证客户端配置与依赖后退出")
    args = parser.parse_args(argv)

    state = _state_dir()
    _redirect_windowed_stdio(state / "logs")
    target_url = resolve_server_url(args.url)
    import webview  # type: ignore[import-untyped]

    if args.smoke_test:
        html = build_offline_html(target_url, "smoke-test")
        assert "MindNook" in html
        print(f"OK {target_url}")
        return 0

    class _ClientApi:
        def save_markdown(self, filename: str, content: str) -> dict[str, object]:
            win = webview.active_window()
            if win is None:
                return {"saved": False, "error": "窗口未就绪"}
            safe_name = "".join("_" if ch in '\\/:*?"<>|' else ch for ch in (filename or "对话记录.md")).strip() or "对话记录.md"
            if not safe_name.lower().endswith(".md"):
                safe_name += ".md"
            save_dialog = getattr(getattr(webview, "FileDialog", None), "SAVE", None) or webview.SAVE_DIALOG
            selected = win.create_file_dialog(save_dialog, save_filename=safe_name, file_types=("Markdown (*.md)", "All files (*.*)"))
            if not selected:
                return {"saved": False, "cancelled": True}
            target = selected[0] if isinstance(selected, (list, tuple)) else selected
            Path(target).write_text(content or "", encoding="utf-8")
            return {"saved": True, "path": str(target)}

        def reconnect(self, raw_url: str) -> dict[str, object]:
            try:
                next_url = normalize_server_url(raw_url)
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
            ok, reason = check_server_reachable(next_url)
            if ok:
                win = webview.active_window()
                if win is not None:
                    win.load_url(next_url)
            return {"ok": ok, "error": reason}

    icon_path = _bundle_dir() / "icon.ico"
    ok, reason = check_server_reachable(target_url)
    kwargs = {"url": target_url} if ok else {"html": build_offline_html(target_url, reason)}
    webview.create_window(
        "MindNook",
        width=1360,
        height=860,
        min_size=(960, 640),
        text_select=True,
        js_api=_ClientApi(),
        **kwargs,
    )
    storage_dir = state / "webview"
    storage_dir.mkdir(parents=True, exist_ok=True)
    webview.start(
        icon=str(icon_path) if icon_path.exists() else None,
        private_mode=False,
        storage_path=str(storage_dir),
    )
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
