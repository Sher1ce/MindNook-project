"""Beta 1.16 自动收尾：等待 5 个 Codex 任务完成 → 全量测试+构建 → 提交 → 发版。

任务产物：teaching v2 / learning UI v2 / 类比库 / 延迟复测 / 报告 PDF
日志：data/pipeline/auto_rel116.log；状态：data/pipeline/auto_rel116.status.json
"""
from __future__ import annotations

import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PIPE = ROOT / "data" / "pipeline"
LOG = PIPE / "auto_rel116.log"
STATUS = PIPE / "auto_rel116.status.json"
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
NPM = "C:/Program Files/nodejs/npm.cmd"

CODEX_LOGS = [ROOT / "logs" / f for f in (
    "codex_t1_teach_v2.log", "codex_t2_learning_ui.log", "codex_t3_analogy.log",
    "codex_t4_retention.log", "codex_t5_pdf.log",
)]
PRODUCTS = [
    ROOT / "tests" / "test_teaching_v2.py",
    ROOT / "tests" / "test_analogies.py",
    ROOT / "tests" / "test_retention.py",
    ROOT / "tests" / "test_learning_report_pdf.py",
]


def log(msg: str) -> None:
    PIPE.mkdir(parents=True, exist_ok=True)
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    print(line, flush=True)


def status(**kw) -> None:
    PIPE.mkdir(parents=True, exist_ok=True)
    data = json.loads(STATUS.read_text(encoding="utf-8")) if STATUS.exists() else {}
    data.update(kw)
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    STATUS.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def run(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="ignore", timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "timeout"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="ignore").stdout


def worktree_mtime() -> float:
    newest = 0.0
    roots = [ROOT / "backend" / "app", ROOT / "frontend" / "src", ROOT / "tests"]
    for root in roots:
        for path in root.rglob("*"):
            if path.is_file() and path.suffix in {".py", ".ts", ".tsx", ".cjs"}:
                newest = max(newest, path.stat().st_mtime)
    return newest


def task_done() -> bool:
    now = time.time()
    for path in CODEX_LOGS:
        if not path.exists() or now - path.stat().st_mtime < 240:
            return False
    for path in PRODUCTS:
        if not path.exists() or now - path.stat().st_mtime < 240:
            return False
    return True


def wait_phase(max_minutes: int = 120) -> bool:
    log("阶段1：等待 5 个任务完成并冻结工作区")
    status(phase="wait")
    deadline = time.time() + max_minutes * 60
    quiet_since = None
    while time.time() < deadline:
        mtime = worktree_mtime()
        if quiet_since is None or mtime > quiet_since + 1:
            quiet_since = mtime
        if task_done() and time.time() - quiet_since > 180:
            log("5 个任务产物齐备且工作区已冻结")
            return True
        time.sleep(30)
    log("等待超时")
    return False


def verify_phase() -> bool:
    log("阶段2：全量测试 + 前端构建")
    status(phase="verify")
    for attempt in (1, 2):
        code_b, out_b = run([PY, "-m", "pytest", "-q", "--tb=line"], ROOT / "backend", 1500)
        code_f, out_f = run([NPM, "run", "build"], ROOT / "frontend", 600)
        (PIPE / "auto_rel116.verify.log").write_text(
            out_b[-12000:] + "\n--- build ---\n" + out_f[-3000:], encoding="utf-8")
        if code_b == 0 and code_f == 0:
            log(f"验收通过（第 {attempt} 次）")
            return True
        log(f"验收失败（第 {attempt} 次）：pytest={code_b} build={code_f}")
        if attempt == 1:
            time.sleep(420)
    return False


def commit(message: str) -> bool:
    git("add", "-A")
    p = subprocess.run(["git", "-c", "user.name=lead", "-c", "user.email=lead@local",
                        "commit", "-q", "-m", message], cwd=ROOT, capture_output=True, text=True)
    log(f"commit: {'ok' if p.returncode == 0 else (p.stdout + p.stderr)[-200:]}")
    return p.returncode == 0


def bump(old: str, new: str) -> None:
    for rel, a, b in [
        ("backend/app/main.py", f'"{old}"', f'"{new}"'),
        ("backend/app/schemas.py", f'"{old}"', f'"{new}"'),
        ("frontend/src/components/Sidebar.tsx", f'"{old}"', f'"{new}"'),
        ("frontend/src/pages/SettingsPage.tsx", f"前端 {old}", f"前端 {new}"),
    ]:
        path = ROOT / rel
        text = path.read_text(encoding="utf-8")
        if a in text:
            path.write_text(text.replace(a, b), encoding="utf-8")


def restart_server() -> None:
    netstat = subprocess.run(["netstat", "-ano"], capture_output=True, text=True,
                             encoding="utf-8", errors="ignore").stdout
    for line in netstat.splitlines():
        if ":8000" in line and "LISTENING" in line:
            pid = line.split()[-1]
            subprocess.run(["taskkill", "/PID", pid, "/F"], capture_output=True)
            break
    time.sleep(2)
    subprocess.Popen([PY, "-m", "uvicorn", "app.main:app", "--app-dir", "backend",
                      "--host", "127.0.0.1", "--port", "8000"], cwd=ROOT,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    log("服务已重启")


def release_phase() -> bool:
    log("阶段3：发布 Beta 1.16")
    status(phase="release")
    bump("Beta 1.15", "Beta 1.16")
    devlog = ROOT / "docs" / "AI-learner-Beta1.16-开发日志.md"
    if not devlog.exists():
        devlog.write_text(
            "# AI-learner Beta 1.16 开发日志\n\n- 讲解 v2：分层讲解（速览/标准/深入）+ 苏格拉底 checkpoint + 错因分类\n"
            "- 学习页 v2：档位切换、checkpoint 卡、错因呈现\n- 类比教学资产库\n"
            "- 理解检查与延迟复测（3 天后自动排题）\n- 学习报告 PDF 导出\n",
            encoding="utf-8")
    code, out = run([NPM, "run", "build"], ROOT / "frontend", 600)
    log(f"release build: {code}")
    if code != 0:
        return False
    commit("release: Beta 1.16——讲解 v2/学习页 v2/类比库/延迟复测/报告 PDF")
    restart_server()
    return True


def main() -> int:
    if not wait_phase():
        status(phase="wait-timeout", state="failed")
        return 1
    if not verify_phase():
        status(phase="verify-failed", state="stopped")
        return 1
    if not commit("feat(beta1.16): 讲解 v2 + 学习页 v2 + 类比库 + 延迟复测 + 报告 PDF"):
        status(phase="commit-failed", state="stopped")
        return 1
    if not release_phase():
        status(phase="release-failed", state="stopped")
        return 1
    status(phase="done", state="ok")
    log("全部完成：Beta 1.16 已发布")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
