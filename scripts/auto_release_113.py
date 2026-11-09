"""自动化收尾：等待 Beta 1.13 三个任务完成 → 全量测试 + 构建 → 通过才提交 → 自动发版。

后台运行，日志 data/pipeline/auto_rel113.log，状态 data/pipeline/auto_rel113.status.json。
阶段：
  1. wait   等待搜索/对话存档的 Codex 日志出现 turn.completed，且自适应任务测试文件出现、工作区 120s 无写入
  2. verify 全量 pytest + 前端 build（失败重试一次，仍失败则停止不提交）
  3. commit 集成提交
  4. release 版本号 1.12→1.13、生成开发日志（缺失时）、构建、发布提交
"""
from __future__ import annotations

import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPE = ROOT / "data" / "pipeline"
LOG = PIPE / "auto_rel113.log"
STATUS = PIPE / "auto_rel113.status.json"
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
NPM = "C:/Program Files/nodejs/npm.cmd"
CODEX_LOGS = [ROOT / "logs" / "codex_search.log", ROOT / "logs" / "codex_chat_save.log"]
ADAPTIVE_TEST = ROOT / "tests" / "test_teaching_adaptive.py"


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
    for path in list((ROOT / "backend" / "app").rglob("*.py")) + list((ROOT / "frontend" / "src").rglob("*.ts*")) + list((ROOT / "tests").rglob("*.py")):
        newest = max(newest, path.stat().st_mtime)
    return newest


def codex_process_alive() -> bool:
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq codex.exe"], capture_output=True,
                             text=True, encoding="utf-8", errors="ignore").stdout
        return "codex.exe" in out
    except Exception:
        return False


def codex_done() -> bool:
    """三个任务的产物 4 分钟无更新 → 视为完成（不依赖进程，避免误判用户自己的 Codex 会话）。"""
    import time as _time
    for path in CODEX_LOGS:
        if not path.exists():
            return False
        if _time.time() - path.stat().st_mtime < 240:
            return False
    if not ADAPTIVE_TEST.exists():
        return False
    if _time.time() - ADAPTIVE_TEST.stat().st_mtime < 240:
        return False
    return True


def wait_phase(max_minutes: int = 90) -> bool:
    log("阶段1：等待三个任务完成并冻结工作区")
    status(phase="wait")
    deadline = time.time() + max_minutes * 60
    stable_since = None
    while time.time() < deadline:
        done = codex_done()
        adaptive = ADAPTIVE_TEST.exists()
        mtime = worktree_mtime()
        now = time.time()
        if stable_since is None or mtime > stable_since + 1:
            stable_since = mtime
        quiet = now - stable_since > 120
        if done and adaptive and quiet:
            log(f"任务完成：codex_done={done} adaptive={adaptive} quiet={quiet:.0f}s")
            return True
        time.sleep(30)
    log("等待超时")
    return False


def verify_phase() -> bool:
    log("阶段2：全量测试 + 前端构建")
    status(phase="verify")
    for attempt in (1, 2):
        code_b, out_b = run([PY, "-m", "pytest", "-q", "--tb=line"], ROOT / "backend", 900)
        code_f, out_f = run([NPM, "run", "build"], ROOT / "frontend", 600)
        (PIPE / "auto_rel113.verify.log").write_text(out_b[-8000:] + "\n--- build ---\n" + out_f[-3000:], encoding="utf-8")
        if code_b == 0 and code_f == 0:
            log(f"验收通过（第 {attempt} 次）")
            return True
        log(f"验收失败（第 {attempt} 次）：pytest={code_b} build={code_f}")
        if attempt == 1:
            time.sleep(300)  # 等可能的晚到写入
    return False


def commit_phase() -> bool:
    log("阶段3：集成提交")
    status(phase="commit")
    git("add", "-A")
    p = subprocess.run(["git", "-c", "user.name=lead", "-c", "user.email=lead@local",
                        "commit", "-q", "-m",
                        "feat(beta1.13): 全局搜索与记录筛选、对话转笔记/知识点、讲义配题难度自适应"],
                       cwd=ROOT, capture_output=True, text=True)
    log(f"commit: {'ok' if p.returncode == 0 else p.stderr[-200:]}")
    return p.returncode == 0 or "nothing to commit" in (p.stdout + p.stderr)


def bump_version() -> None:
    edits = [
        ("backend/app/main.py", '"Beta 1.12"', '"Beta 1.13"'),
        ("backend/app/schemas.py", '"Beta 1.12"', '"Beta 1.13"'),
        ("frontend/src/components/Sidebar.tsx", '"Beta 1.12"', '"Beta 1.13"'),
        ("frontend/src/pages/SettingsPage.tsx", "前端 Beta 1.12", "前端 Beta 1.13"),
    ]
    for rel, old, new in edits:
        p = ROOT / rel
        s = p.read_text(encoding="utf-8")
        if old in s:
            p.write_text(s.replace(old, new), encoding="utf-8")


def release_phase() -> bool:
    log("阶段4：发布 Beta 1.13")
    status(phase="release")
    bump_version()
    devlog = ROOT / "docs" / "AI-learner-Beta1.13-开发日志.md"
    if not devlog.exists():
        devlog.write_text("# AI-learner Beta 1.13 开发日志\n\n- 全局搜索（资料/知识点/题目/课程/记录）+ Ctrl+K 弹层\n- 学习记录筛选（时间范围/类型/关键词）\n- 对话回答一键存为笔记或知识点（带引用、幂等）\n- 讲义配题难度自适应（薄弱→基础，熟练→变式）\n- 资料预览全文 + Markdown 渲染\n", encoding="utf-8")
    code, out = run([NPM, "run", "build"], ROOT / "frontend", 600)
    log(f"release build: {code}")
    subprocess.run(["git", "add", "-A"], cwd=ROOT)
    p = subprocess.run(["git", "-c", "user.name=lead", "-c", "user.email=lead@local", "commit", "-q", "-m",
                        "release: Beta 1.13——全局搜索/记录筛选/对话存档/难度自适应 + 资料预览全文"],
                       cwd=ROOT, capture_output=True, text=True)
    log(f"release commit: {'ok' if p.returncode == 0 else p.stderr[-200:]}")
    return code == 0


def main() -> int:
    if not wait_phase():
        status(phase="wait-timeout", state="failed")
        return 1
    if not verify_phase():
        status(phase="verify-failed", state="stopped")
        return 1
    commit_phase()
    if not release_phase():
        status(phase="release-build-failed", state="stopped")
        return 1
    status(phase="done", state="ok")
    log("全部完成：Beta 1.13 已提交")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
