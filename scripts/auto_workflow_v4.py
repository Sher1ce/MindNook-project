"""自动化工作流 v4（过夜批次）：F1 收口 → F1 复审 → F2 MVP 实施。

- 本地任务 f1-close：等待前端子代理落盘稳定 → 独占全量门禁 → 提交 → 重启 8000
- Codex 任务：f1-review（补审查报告）、f2-impl（核心实现，Codex 主导）
- Codex 额度耗尽按错误信息等待（不消耗重试）；门禁 PASS 才提交
- 状态 data/pipeline/auto4-status.json
用法：.venv/Scripts/python.exe scripts/auto_workflow_v4.py
"""
from __future__ import annotations

import glob
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPE = ROOT / "data" / "pipeline"
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
CODEX_GLOB = str(Path.home() / "AppData/Local/OpenAI/Codex/bin/*/codex.exe")


def newest_codex() -> str:
    items = sorted(glob.glob(CODEX_GLOB))
    if not items:
        raise SystemExit("未找到 codex.exe")
    return items[-1]


import os as _os

def run(cmd, cwd, timeout=10800):
    env = dict(_os.environ)
    node = str(Path(r"C:/Program Files/nodejs"))
    env["PATH"] = node + _os.pathsep + env.get("PATH", "")
    if cmd and cmd[0] == "npx":
        cmd = ["npx.cmd"] + list(cmd[1:])
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="ignore", timeout=timeout, env=env)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "timeout"


def status(update):
    PIPE.mkdir(parents=True, exist_ok=True)
    path = PIPE / "auto4-status.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data.update(update)
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def commit(message):
    subprocess.run(["git", "add", "-A"], cwd=ROOT, check=False)
    p = subprocess.run(["git", "-c", "user.name=lead", "-c", "user.email=lead@local",
                        "commit", "-q", "-m", message], cwd=ROOT, capture_output=True, text=True)
    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                         capture_output=True, text=True).stdout.strip()
    return p.returncode == 0, sha


def restart_server():
    out = run(["netstat", "-ano"], ROOT, 60)[1]
    for line in out.splitlines():
        if ":8000" in line and "LISTENING" in line:
            pid = line.split()[-1]
            subprocess.run(["taskkill", "//PID", pid, "//F"], capture_output=True)
    subprocess.run(["cmd", "/c", "start", "/b",
                    PY, "-m", "uvicorn", "app.main:app", "--app-dir", "backend",
                    "--host", "127.0.0.1", "--port", "8000"],
                   cwd=ROOT, shell=False, creationflags=0x00000008)
    time.sleep(15)
    code, out = run(["curl", "-s", "-m", "8", "http://127.0.0.1:8000/api/health"], ROOT, 60)
    return code == 0 and '"status":"ok"' in out


def verify():
    code, out = run([PY, str(ROOT / "scripts" / "quality_gate.py")], ROOT, timeout=3600)
    if code == 0:
        return True, out[-1200:]
    code2, out2 = run([PY, str(ROOT / "scripts" / "quality_gate.py")], ROOT, timeout=3600)
    return code2 == 0, out2[-1800:]


def modified_files(prefixes=("frontend/", "backend/", "tests/")):
    code, out = run(["git", "status", "--short"], ROOT, 60)
    files = []
    for line in (out or "").splitlines():
        line = line.strip()
        if line.startswith(("M ", "?? ", "A ", "D ")) and any(line[3:].startswith(p) for p in prefixes):
            files.append(ROOT / line[3:])
    return [f for f in files if f.exists()]


def wait_files_settle(timeout_minutes=240):
    """等前端改动静止 12 分钟且 tsc 通过（F1 前端子代理收尾检测）。"""
    deadline = time.time() + timeout_minutes * 60
    stable_since = None
    last_sig = None
    while time.time() < deadline:
        files = modified_files()
        sig = tuple(sorted((str(f), f.stat().st_mtime) for f in files))
        if sig and sig == last_sig:
            if stable_since is None:
                stable_since = time.time()
            if time.time() - stable_since > 720:
                code, _ = run(["npx", "tsc", "--noEmit"], ROOT / "frontend", timeout=600)
                if code == 0:
                    return True
                stable_since = None  # tsc 失败：继续等
        else:
            stable_since = None
        last_sig = sig
        status({"current": "f1-close", "state": f"waiting-files ({len(files)} files)"})
        time.sleep(90)
    return False


def local_task_f1_close():
    status({"current": "f1-close", "state": "waiting-files"})
    if not (PIPE / "auto4-f1-close.done").exists():
        if not wait_files_settle():
            (PIPE / "auto4-f1-close.failed").write_text("frontend not settled", encoding="utf-8")
            return False
        ok, vt = verify()
        if not ok:
            (PIPE / "auto4-f1-close.verify.log").write_text(vt, encoding="utf-8")
            (PIPE / "auto4-f1-close.failed").write_text("gate failed", encoding="utf-8")
            return False
        committed, sha = commit("feat(F1): 论文四阶段导读后端+前端 收口（过夜门禁 PASS）")
        (PIPE / "auto4-f1-close.done").write_text(f"{datetime.now().isoformat()} sha={sha} committed={committed}\n", encoding="utf-8")
        restart_server()
        status({"current": "f1-close", "state": "done", "sha": sha})
    return True


def limit_wait_seconds(output: str) -> int | None:
    low = output.lower()
    if "usage limit" not in low:
        return None
    m = re.search(r"try again at (\d{1,2}):(\d{2})\s*(AM|PM)", output, re.IGNORECASE)
    if not m:
        return 1800
    hour, minute, half = int(m.group(1)), int(m.group(2)), m.group(3).upper()
    hour = hour % 12 + (12 if half == "PM" else 0)
    now = datetime.now()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return max(120, int((target - now).total_seconds()) + 60)


def is_network_error(output: str) -> bool:
    low = output.lower()
    keys = ("reconnecting", "connection failed", "error sending request",
            "failed to refresh available models", "stream disconnected", "502 bad gateway")
    return any(k in low for k in keys)


def codex_task(tid, prompt, message, retries=4):
    if (PIPE / f"auto4-{tid}.done").exists():
        print(f"skip done: {tid}")
        return True
    codex = newest_codex()
    log_path = PIPE / f"auto4-{tid}.log"
    log_path.write_text("", encoding="utf-8")
    attempt = 0
    quota_waits = 0
    ok = False
    while attempt < retries:
        status({"current": tid, "state": "running-codex", "attempt": attempt + 1,
                "quota_waits": quota_waits})
        code, out = run([codex, "exec", "-C", str(ROOT), "-m", "gpt-6.1-sol",
                         "-c", "model_reasoning_effort=high",
                         "--dangerously-bypass-approvals-and-sandbox", "--json", prompt],
                        ROOT, timeout=10800)
        log_path.write_text(out, encoding="utf-8")
        wait = limit_wait_seconds(out)
        if wait is not None:
            quota_waits += 1
            status({"current": tid, "state": f"quota-wait {wait}s", "quota_waits": quota_waits})
            time.sleep(wait)
            continue
        attempt += 1
        if is_network_error(out) or code != 0:
            status({"current": tid, "state": f"retry (code={code})", "attempt": attempt})
            time.sleep(min(900, 120 * attempt))
            continue
        ok, vt = verify()
        if ok:
            committed, sha = commit(message)
            (PIPE / f"auto4-{tid}.done").write_text(
                f"{datetime.now().isoformat()} sha={sha} committed={committed}\n", encoding="utf-8")
            restart_server()
            status({"current": tid, "state": "done", "sha": sha})
            ok = True
            break
        (PIPE / f"auto4-{tid}.verify.log").write_text(vt, encoding="utf-8")
        status({"current": tid, "state": "verify-failed", "attempt": attempt})
        time.sleep(60)
    if not ok:
        (PIPE / f"auto4-{tid}.failed").write_text("failed after retries", encoding="utf-8")
        status({"current": tid, "state": "failed"})
    return ok


def main():
    status({"state": "running", "total": 3})
    steps = [
        (lambda: local_task_f1_close(), "f1-close"),
        (lambda: codex_task("f1-review", open(ROOT / "scripts" / "prompts" / "f1_review.txt",
                                              encoding="utf-8").read(),
                            "docs(design): F1 后端 Codex 独立审查报告（过夜补）"), "f1-review"),
        (lambda: codex_task("f2-impl", open(ROOT / "scripts" / "prompts" / "f2_impl.txt",
                                            encoding="utf-8").read(),
                            "feat(F2): 交互式知识可视化 MVP——讲解附件契约+二项式组件（含预测下一项）+审核样例配置（过夜门禁 PASS）"), "f2-impl"),
    ]
    for fn, name in steps:
        if (PIPE / f"auto4-{name}.done").exists():
            continue
        if not fn():
            status({"state": "failed", "current": name, "halted_at": name})
            return 1
    status({"state": "finished", "current": None})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
