"""自动化工作流 v3（过夜批次）：R7 M2/M4 与 F1 后端，Codex 执行 + 门禁 + 自动提交。

- Codex 额度耗尽时按错误信息等待重试（不消耗重试次数），用户用重置卡复活后自动接续
- 每任务：quality_gate 全量 PASS 才提交；失败重试 ≤6 次后标记 failed
- 状态 data/pipeline/auto3-status.json；日志 auto3-<task>.log
用法：.venv/Scripts/python.exe scripts/tools/auto_workflow_v3.py [--dry-run]
"""
from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PIPE = ROOT / "data" / "pipeline"
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
CODEX_GLOB = str(Path.home() / "AppData/Local/OpenAI/Codex/bin/*/codex.exe")


def newest_codex() -> str:
    items = sorted(glob.glob(CODEX_GLOB))
    if not items:
        raise SystemExit("未找到 codex.exe")
    return items[-1]


def run(cmd, cwd, timeout=10800):
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="ignore", timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "timeout"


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


def status(update):
    PIPE.mkdir(parents=True, exist_ok=True)
    path = PIPE / "auto3-status.json"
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


def verify():
    code, out = run([PY, str(ROOT / "scripts" / "quality_gate.py")], ROOT, timeout=3600)
    if code == 0:
        return True, out[-1200:]
    code2, out2 = run([PY, str(ROOT / "scripts" / "quality_gate.py")], ROOT, timeout=3600)
    if code2 == 0:
        return True, "[flake-retry]\n" + out2[-1000:]
    return False, out2[-1800:]


TASKS = [
    {
        "id": "r7-m2",
        "prompt": (
            "实现 R7 设计（docs/design/r7-entry-convergence.md）的 M2 批次。只改 backend/、tests/、docs/ARCHITECTURE.md；禁止 git commit；不要动 frontend/；不要重启 8000。"
            "严格按设计 §4（唯一计划编排入口）与 §6.1 的 M2 行执行：/api/learning/plan 接入三类 due（SRS/retention/redo）、word 包装、mode(cram)、配额与分钟预算、slot/cycle、action_refs 幂等完成、旧端影子对比；开关 R7_PLAN_ENABLED 默认 false，关闭时行为与现在完全一致。"
            "新文件 <600 行（due_service.py 已在 M1 完成，直接复用）。"
            "测试按设计 §6.2 矩阵中 M2 相关行新增（预算/配对/并发/双记账/slot/模式切换/幂等完成/越权 404/生词记账），加 tests/test_r7_plan.py。"
            "验证：pytest tests/test_due_service.py tests/test_r7_plan.py tests/test_b2_daily_plan.py tests/test_review_v2.py tests/test_retention.py -q -n 4 全绿；check_architecture 0 errors；quality_gate --fast PASS；全量 pytest 由门禁统一跑。"
            "汇报（150 字内）：接入点、新增文件行数、测试数、开关回滚方式、残留风险。"
        ),
        "message": "feat(R7-M2): plan 接入三类 due/word/mode/slot-cycle/幂等完成（开关默认关，可回滚）",
    },
    {
        "id": "r7-m4",
        "prompt": (
            "实现 R7 设计（docs/design/r7-entry-convergence.md）的 M4 批次。只改 backend/、tests/；禁止 git commit；不要动 frontend/；不要重启 8000。"
            "按设计 §5.1（旧 API 最终归宿）与 §6.1 M4 行：/today、/review/items、/retention/due、/cram/today 改为读 due_service/plan 的兼容投影，保留目录与写接口；deprecated 标记；开关 R7_COMPAT_PROJECTION 默认 false。"
            "新增 tests/test_r7_compat.py：旧响应字段/limit/due=false/ignore_quota/item 定位合同。"
            "验证：pytest tests/test_r7_compat.py tests/test_today.py tests/test_review.py -q -n 4 全绿；check_architecture 0 errors；quality_gate --fast PASS。"
            "汇报（150 字内）：投影方式、保留的写接口、测试数、风险。"
        ),
        "message": "feat(R7-M4): 旧四入口兼容投影 + deprecated 标记（开关默认关）",
    },
    {
        "id": "f1-backend",
        "prompt": (
            "实现 F1 论文四阶段导读后端（施工单 docs/tasks/F1_paper_four_stage_guide.md）。只改 backend/、tests/；禁止 git commit；不要动 frontend/；不要重启 8000。"
            "新增 services/materials/paper_guide.py：八字段分析 → 四阶段（问题/方法/证据/结论），每阶段 title/goal/content_blocks/analogy/checkpoint/source_refs；advance 答对进下一阶段、答错给误解解释并建议重讲。"
            "接口：POST /api/papers/{analysis_id}/guide（幂等）、GET 同路径、POST /api/papers/{analysis_id}/guide/{stage}/answer。开关 PAPER_GUIDE_ENABLED 默认 false。"
            "复用 papers.py 分析字段与教学检查点生成；每阶段至少 1 条原文引用；生成 ≤2 次 LLM 调用，超时降级纯文本导读。"
            "测试 tests/test_paper_guide.py：阶段推进/回退、幂等、用户隔离、开关关闭兼容、降级。"
            "验证：pytest tests/test_paper_guide.py tests/test_papers.py -q -n 4 全绿；check_architecture 0 errors；quality_gate --fast PASS。"
            "汇报（150 字内）：接口、阶段数据结构、测试数、开关与降级、风险。"
        ),
        "message": "feat(F1): 论文四阶段导读后端（paper_guide + 开关默认关）",
    },
]


def main():
    codex = newest_codex()
    status({"state": "running", "codex": codex, "total": len(TASKS)})
    for index, task in enumerate(TASKS):
        tid = task["id"]
        if (PIPE / f"auto3-{tid}.done").exists():
            print(f"skip done: {tid}")
            continue
        log_path = PIPE / f"auto3-{tid}.log"
        log_path.write_text("", encoding="utf-8")
        ok = False
        attempt = 0
        quota_waits = 0
        while attempt < 6:
            status({"current": tid, "state": "running-codex", "attempt": attempt + 1,
                    "quota_waits": quota_waits, "index": index})
            code, out = run([codex, "exec", "-C", str(ROOT), "-m", "gpt-6.1-sol",
                             "-c", "model_reasoning_effort=high",
                             "--dangerously-bypass-approvals-and-sandbox", "--json", task["prompt"]],
                            ROOT, timeout=10800)
            log_path.write_text(out, encoding="utf-8")
            wait = limit_wait_seconds(out)
            if wait is not None:
                quota_waits += 1
                status({"current": tid, "state": f"quota-wait {wait}s", "attempt": attempt + 1,
                        "quota_waits": quota_waits, "index": index})
                time.sleep(wait)
                continue
            attempt += 1
            if is_network_error(out) or code != 0:
                status({"current": tid, "state": f"retry (code={code})", "attempt": attempt,
                        "quota_waits": quota_waits, "index": index})
                time.sleep(min(900, 60 * attempt))
                continue
            ok, vt = verify()
            if ok:
                committed, sha = commit(task["message"])
                if committed:
                    (PIPE / f"auto3-{tid}.done").write_text(
                        f"{datetime.now().isoformat()} sha={sha}\n", encoding="utf-8")
                    status({"current": tid, "state": "done", "sha": sha, "index": index})
                else:
                    status({"current": tid, "state": "commit-empty", "index": index})
                ok = True
                break
            (PIPE / f"auto3-{tid}.verify.log").write_text(vt, encoding="utf-8")
            status({"current": tid, "state": "verify-failed", "attempt": attempt})
            time.sleep(30)
        if not ok:
            (PIPE / f"auto3-{tid}.failed").write_text("failed after retries", encoding="utf-8")
            status({"current": tid, "state": "failed", "index": index})
    status({"state": "finished", "current": None})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
