"""无人值守 Codex 工作流：按队列执行任务，额度用尽自动等待重试，测试通过后自动提交。

用法：
    python scripts/tools/codex_pipeline.py [--from N] [--dry-run]
状态：data/pipeline/status.json    日志：data/pipeline/<task>.log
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

ROOT = Path(__file__).resolve().parents[2]
PIPE = ROOT / "data" / "pipeline"
CODEX_GLOB = str(Path.home() / "AppData/Local/OpenAI/Codex/bin/*/codex.exe")


def newest_codex() -> str:
    items = sorted(glob.glob(CODEX_GLOB))
    if not items:
        raise SystemExit("未找到 codex.exe")
    return items[-1]


def run(cmd: list[str], cwd: Path, timeout: int = 3600) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                              encoding="utf-8", errors="ignore", timeout=timeout)
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "timeout"


def limit_retry_at(output: str) -> datetime | None:
    if "usage limit" not in output.lower() and "hit your usage limit" not in output.lower():
        return None
    match = re.search(r"try again at (\d{1,2}):(\d{2})\s*(AM|PM)", output, re.IGNORECASE)
    if not match:
        return datetime.now() + timedelta(minutes=30)
    hour, minute, half = int(match.group(1)), int(match.group(2)), match.group(3).upper()
    hour = hour % 12 + (12 if half == "PM" else 0)
    now = datetime.now()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target


def commit(message: str) -> bool:
    subprocess.run(["git", "add", "-A"], cwd=ROOT, check=False)
    proc = subprocess.run(["git", "-c", "user.name=lead", "-c", "user.email=lead@local",
                           "commit", "-q", "-m", message], cwd=ROOT, capture_output=True, text=True)
    return proc.returncode == 0


def status(update: dict) -> None:
    PIPE.mkdir(parents=True, exist_ok=True)
    path = PIPE / "status.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data.update(update)
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------- 队列 ----------------
TASKS = [
    {
        "id": "t31-frontend-finish",
        "kind": "commit-only",
        "wait_for": "frontend/node_modules/katex",
        "tests": [["npm", "run", "build"]],
        "message": "feat(T31): KaTeX 公式渲染（本地化字体）、对话模式选择器、tutor 回答动作条",
    },
    {
        "id": "review-t30-t31",
        "kind": "codex",
        "effort": "high",
        "prompt": (
            "代码审查并修复（只改 backend/、frontend/src/、tests/；不要 git commit，脚本会提交）："
            "读取 docs/tasks/T30_research_stream.md 与 docs/tasks/T31_tutor_katex.md 的实现，检查并修复："
            "1) SSE 边界（断线、客户端取消、生成中异常、半截消息不入库）；"
            "2) 流式额度并发（同用户并发请求 web_usage 计数不重复扣/不漏扣）；"
            "3) 抓取安全（私网/重定向/IP 直连/超大响应）与超时；"
            "4) tutor 提示词注入（网页内容里出现指令时不得改变行为）；"
            "5) KaTeX 渲染安全（无 dangerouslySetInnerHTML，公式异常不崩）；"
            "6) 非流式接口兼容。每项补测试，pytest 全绿 + 前端 tsc/build 通过。"
        ),
        "tests": [["..\\.venv\\Scripts\\python.exe", "-m", "pytest", "-q"], ["npm", "run", "build"]],
        "test_cwd": ["backend", "frontend"],
        "message": "fix(T30/T31): 流式与安全加固（SSE 边界、额度并发、抓取安全、提示词注入、KaTeX 安全）",
    },
    {
        "id": "colors",
        "kind": "codex",
        "effort": "high",
        "prompt": (
            "实现 S1-C 多色彩（只改 frontend/src/；不要 git commit）："
            "1) 新增 6 个低饱和学科色 + 3 个状态色 token（tailwind.config.js + index.css），状态色只标数据；"
            "2) 学科色按 subject 稳定映射（同 subject 永远同色，超出 6 个循环复用）；"
            "3) 知识点卡：顶部学科色细带+圆点、掌握度改环形进度、重要度色阶；"
            "4) 单词卡：词卡形态（大单词+音标+级别色条 CET4 蓝/CET6 紫）、翻面浮起阴影（仅浮起态）；"
            "5) 自测对错、写作分档、救急优先级、知识包卡使用对应状态色；"
            "6) 外壳保持中性，不允许彩色左边条/大面积色块/装饰性颜色。"
            "必须 npx tsc --noEmit 与 npm run build 通过。"
        ),
        "tests": [["..\\.venv\\Scripts\\python.exe", "-m", "pytest", "-q"], ["npm", "run", "build"]],
        "test_cwd": ["backend", "frontend"],
        "message": "feat(S1-C): 多色彩系统——学科色身份 + 状态色数据，单词卡/知识点卡重做",
    },
    {
        "id": "today-tasks",
        "kind": "codex",
        "effort": "high",
        "prompt": (
            "实现 S1-E 今日任务聚合（可改 backend/、frontend/src/、tests/；不要 git commit）："
            "1) GET /api/today 汇总：今日到期错题（SRS due）、到期单词、薄弱知识点（掌握度低或错题多）、预计总分钟数；"
            "2) 每类返回可执行入口（错题复习/单词练习/知识点详情）；"
            "3) 前端资料库首屏新增「今日任务」卡片：总数+分类计数+「开始」依次进入；全部完成后有完成态；"
            "4) 空态文案友好（‘今天没有到期任务’）；"
            "5) 全部测试通过 + 前端 tsc/build 通过。"
        ),
        "tests": [["..\\.venv\\Scripts\\python.exe", "-m", "pytest", "-q"], ["npm", "run", "build"]],
        "test_cwd": ["backend", "frontend"],
        "message": "feat(S1-E): 今日任务聚合——到期错题/单词/薄弱知识点统一下发与完成态",
    },
    {
        "id": "paper-analysis",
        "kind": "codex",
        "effort": "high",
        "prompt": (
            "实现 S1.5 论文分析 MVP（可改 backend/、frontend/src/、tests/；不要 git commit）："
            "1) POST /api/papers/analyze：输入 url 或 document_id（PDF 已入库），输出结构化解读：研究问题/方法/数据与实验/主要结论/局限性/可复现要点/术语表/关键公式解释；"
            "2) 生成 3-5 道读懂检查题（复用 quiz 出题与判分），可选保存为一次自测；"
            "3) 支持把解读保存为学科笔记（documents/text，tags=论文分析，保留原文链接）；"
            "4) 前端资料库中 PDF/网页资料卡片新增「论文分析」动作 → 结果页分区展示 + 「生成检查题」「保存笔记」；"
            "5) 失败降级（解析失败/超时）中文提示；"
            "6) 全部测试通过 + 前端 tsc/build 通过。"
        ),
        "tests": [["..\\.venv\\Scripts\\python.exe", "-m", "pytest", "-q"], ["npm", "run", "build"]],
        "test_cwd": ["backend", "frontend"],
        "message": "feat(S1.5): 论文分析 MVP——结构化解读、术语/公式解释、读懂检查题、保存笔记",
    },
    {
        "id": "learner-profile",
        "kind": "codex",
        "effort": "high",
        "prompt": (
            "实现 S1-D 学习者档案与记忆（可改 backend/、frontend/src/、tests/；不要 git commit）："
            "1) 新增 profile 表/字段：目标(期末/四六级/考研)、水平、偏好(先思路/直接答案)、每日可用分钟；"
            "2) GET/PUT /api/profile；学情摘要接口 /api/profile/insights 返回近期薄弱知识点与最近错题；"
            "3) 对话与解题提示词自动注入档案与近 3 条薄弱点（tutor/material 都注入，注明不可外泄）；"
            "4) 设置页新增「学习者档案」面板可编辑；"
            "5) 全部测试通过 + 前端 tsc/build 通过。"
        ),
        "tests": [["..\\.venv\\Scripts\\python.exe", "-m", "pytest", "-q"], ["npm", "run", "build"]],
        "test_cwd": ["backend", "frontend"],
        "message": "feat(S1-D): 学习者档案与跨会话学情记忆（profile API、提示词注入、设置页面板）",
    },
]


def wait_for(path: str, minutes: int = 20) -> None:
    target = ROOT / path
    for _ in range(minutes * 2):
        if target.exists():
            return
        time.sleep(30)
    raise SystemExit(f"等待超时：{path}")


def run_tests(task: dict) -> tuple[bool, str]:
    logs = []
    for i, (cmd, cwd) in enumerate(zip(task["tests"], task.get("test_cwd", ["."] * len(task["tests"])))):
        if cmd[0] == "npm":
            full = ["C:/Program Files/nodejs/npm.cmd"] + list(cmd[1:])
        elif cmd[0].endswith(".exe"):
            full = [str((ROOT / cwd / cmd[0]).resolve())] + list(cmd[1:])
        else:
            full = list(cmd)
        code, out = run(full, ROOT / cwd, timeout=900)
        logs.append(f"[{cwd}] {cmd[0]} -> {code}\n{out[-800:]}")
        if code != 0:
            return False, "\n".join(logs)
    return True, "\n".join(logs)


def acquire_lock() -> None:
    """防止重复启动流水线（曾出现两个 --from 并行互相覆盖）。"""
    PIPE.mkdir(parents=True, exist_ok=True)
    lock = PIPE / ".lock"
    if lock.exists():
        try:
            pid = int(lock.read_text().strip())
            import subprocess as sp
            alive = sp.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
            if str(pid) in alive:
                raise SystemExit(f"流水线已在运行（PID {pid}），拒绝重复启动")
        except ValueError:
            pass
    lock.write_text(str(__import__("os").getpid()), encoding="utf-8")


def main() -> int:
    acquire_lock()
    start = int(sys.argv[sys.argv.index("--from") + 1]) if "--from" in sys.argv else 0
    dry = "--dry-run" in sys.argv
    codex = newest_codex()
    PIPE.mkdir(parents=True, exist_ok=True)
    for task in TASKS[start:]:
        task_id = task["id"]
        if (PIPE / f"{task_id}.done").exists():
            print(f"skip done: {task_id}")
            continue
        log_path = PIPE / f"{task_id}.log"
        status({"current": task_id, "state": "running", "codex": codex})
        if dry:
            print(f"[dry] {task_id}")
            continue
        if task.get("wait_for"):
            wait_for(task["wait_for"])
        for attempt in range(1, 6):
            if task["kind"] == "commit-only":
                ok, log = run_tests(task)
                break
            prompt = task["prompt"]
            cmd = [codex, "exec", "-C", str(ROOT), "-m", "gpt-6.1-sol",
                   "-c", f"model_reasoning_effort={task.get('effort', 'high')}",
                   "--dangerously-bypass-approvals-and-sandbox", "--json", prompt]
            code, out = run(cmd, ROOT, timeout=3600)
            retry_at = limit_retry_at(out)
            if retry_at is not None:
                wait = max(60, int((retry_at - datetime.now()).total_seconds()) + 90)
                log_path.write_text(f"attempt {attempt}: usage limit, retry at {retry_at}, sleeping {wait}s\n", encoding="utf-8")
                status({"current": task_id, "state": f"quota-wait until {retry_at:%H:%M}", "attempt": attempt})
                time.sleep(wait)
                continue
            if code != 0:
                log_path.write_text(f"attempt {attempt}: codex exit {code}\n{out[-1500:]}", encoding="utf-8")
                status({"current": task_id, "state": f"codex-error-retry", "attempt": attempt})
                time.sleep(600)
                continue
            ok, log = run_tests(task)
            break
        log_path.write_text(log, encoding="utf-8")
        if ok:
            committed = commit(task["message"])
            sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                 capture_output=True, text=True).stdout.strip()
            if not committed and not (PIPE / f"{task_id}.commit-sha").exists():
                status({"current": task_id, "state": "commit-failed", "log": str(log_path)})
                (PIPE / f"{task_id}.failed").write_text(log[-4000:], encoding="utf-8")
                continue
            status({"current": task_id, "state": "done", "committed": True, "sha": sha})
            (PIPE / f"{task_id}.done").write_text(f"{datetime.now().isoformat()} sha={sha}\n", encoding="utf-8")
        else:
            status({"current": task_id, "state": "failed", "log": str(log_path)})
            (PIPE / f"{task_id}.failed").write_text(log[-4000:], encoding="utf-8")
    status({"state": "finished", "current": None})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
