"""自动化工作流 v2：按队列执行开发任务（Codex 执行 → 门禁 → 自动提交）。

机制：
- 额度用尽：解析 "try again at HH:MM" 自动等待后重试
- 网络中断：退避重试（最多 6 次）
- 每个任务成功后：scripts/quality_gate.py（ruff+tsc+行数+全量 pytest）通过才提交
- 单实例锁；状态 data/pipeline/auto2-status.json；日志 data/pipeline/auto2-<task>.log

用法：
    .venv/Scripts/python.exe scripts/tools/auto_workflow_v2.py [--from N] [--dry-run]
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


def run(cmd: list[str], cwd: Path, timeout: int = 7200) -> tuple[int, str]:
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
    return max(60, int((target - now).total_seconds()) + 90)


def is_network_error(output: str) -> bool:
    low = output.lower()
    keys = ("reconnecting", "connection failed", "error sending request", "os error 11001",
            "stream disconnected", "failed to refresh available models", "502 bad gateway")
    return any(k in low for k in keys)


def status(update: dict) -> None:
    PIPE.mkdir(parents=True, exist_ok=True)
    path = PIPE / "auto2-status.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data.update(update)
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def acquire_lock() -> None:
    PIPE.mkdir(parents=True, exist_ok=True)
    lock = PIPE / ".auto2.lock"
    if lock.exists():
        pid = lock.read_text(encoding="utf-8", errors="ignore").strip()
        if pid.isdigit():
            out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout
            if pid in out:
                raise SystemExit(f"工作流已在运行（PID {pid}）")
    lock.write_text(str(os.getpid()), encoding="utf-8")


def commit(message: str) -> tuple[bool, str]:
    subprocess.run(["git", "add", "-A"], cwd=ROOT, check=False)
    p = subprocess.run(["git", "-c", "user.name=lead", "-c", "user.email=lead@local",
                        "commit", "-q", "-m", message], cwd=ROOT, capture_output=True, text=True)
    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                         capture_output=True, text=True).stdout.strip()
    return p.returncode == 0, sha


def verify() -> tuple[bool, str]:
    """quality_gate 已是 全量 pytest + ruff + tsc + 行数；失败重试一次容忍 flake。"""
    code, out = run([PY, str(ROOT / "scripts" / "quality_gate.py")], ROOT, timeout=3600)
    if code == 0:
        return True, out[-1500:]
    code2, out2 = run([PY, str(ROOT / "scripts" / "quality_gate.py")], ROOT, timeout=3600)
    if code2 == 0:
        PIPE.mkdir(parents=True, exist_ok=True)
        with (PIPE / "auto2-flake.log").open("a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now().isoformat()} gate flake-retry passed\n{out[-800:]}\n\n")
        return True, "[flake-retry]\n" + out2[-1200:]
    return False, out2[-2000:]


# ---------------- 任务队列 ----------------
TASKS: list[dict] = [
    {
        "id": "data-fix",
        "prompt": (
            "修复学情数据缺口（只改 backend/、tests/、可用一次性脚本 scripts/；禁止 git commit；不要重启 8000）。"
            "现状：7 学科/294 知识点；复习错题 5 条均无 knowledge_point 映射 → /api/learning/plan 为空；12 个知识点标「待校准」（无可靠证据）。"
            "任务：1) 用只读查询找出这 5 条 review_items 对应 questions 的题干与学科，按与 294 个知识点名称/描述的相似度做映射建议；"
            "相似度达到阈值自动挂载（写 kp_questions 或等价关联），低于阈值挂到该学科下最接近的章节级知识点并标「待校准」，不允许留空；"
            "2) 对 12 个待校准知识点：从 quiz_attempts / review_history / learning_events / block_attempts 回溯可追溯证据，按 B1 规则重算六档状态；"
            "无证据的保持待校准但写明原因；3) 修复必须幂等、可回滚（写迁移脚本 + dry-run 模式），执行前用 sqlite backup 复制数据库；"
            "4) 验证：GET /api/learning/plan 返回非空且每条任务有 reason/source/minutes；12 点状态不再全部待校准或说明原因；"
            "5) 全量 pytest 通过（基线 2379 passed）。汇报：映射条数、重算结果、plan 样例、测试数。"
        ),
        "message": "fix(data): 复习错题补知识点映射 + 待校准重算（plan 不再为空）",
    },
    {
        "id": "s3-orchestrator",
        "prompt": (
            "实现 S3 编排层 orchestrator（只改 backend/、tests/；可写 docs/；禁止 git commit；不要动 frontend/）。"
            "目标：把「生成→审核→（打回）修订」的受控协商协议统一到一个服务，先从出题（quiz/教学会话题库）接入。"
            "要求：1) 新模块 services/teaching/orchestrator.py：定义 Role（generator/reviewer/reviser）、Step 结果（结构化 JSON：结论/依据/问题列表/严重度）、"
            "Pipeline 配置（max_rounds 默认 2、超时、token 预算、失败降级）；reviewer 与 generator 信息隔离（reviewer 可见答案与依据，不可见学生作答；generator 不可见 rubric 锚点）；"
            "2) 审核协议：通过 / 打回（带问题列表与修改要求）；打回后修订只按修改要求改动；超轮次或超时降级为规则校验并标记 degraded；"
            "3) 接入点：题目生成（含教学会话题库生成与变式题生成）先接入；保留现有接口行为兼容；"
            "4) 可观测：记录每步角色、耗时、tokens、打回原因分类；提供 GET /api/orchestrator/stats（打回率、degraded 比例）；"
            "5) 测试：mock LLM 覆盖 通过/打回一次后通过/两轮打回降级/超时降级/信息隔离（reviewer 看不到学生作答字段）；全量 pytest 通过（基线 2379+）。"
            "汇报：模块结构、接入点、测试数、打回率统计样例。"
        ),
        "message": "feat(S3): orchestrator 编排层（生成-审核-修订受控协议，先接出题）+ 打回率统计",
    },
    {
        "id": "curation-finish",
        "prompt": (
            "补齐资料治理残留（只改 backend/、tests/；可写 docs/；禁止 git commit；不要动 frontend/）。"
            "1) document_versions 增加读取接口：GET /api/documents/{id}/versions、GET /api/documents/{id}/versions/{version}（用于查看与回滚追溯）；"
            "2) retired chunk GC：提供可安全清理的归档 chunk 机制（不破坏历史版本引用；dry-run 默认，需显式 confirm 才删；记录审计）；"
            "3) reindex 后自动补队：当文档 reindex 完成且没有活动 curation job 时自动入队；活动期间跳过的在任务结束后补扫；"
            "4) split/other 类 item 支持 accept（生成子文档或标记，作为高风险动作需 confirm 参数）；"
            "5) 测试覆盖以上四项 + 幂等；全量 pytest 通过（基线 2379+）。"
            "汇报：接口、GC 策略、补队机制、测试数。"
        ),
        "message": "feat(S2): 资料治理收尾——版本读取/retired chunk GC/reindex 补队/split 可接受",
    },
    {
        "id": "s4-pageheader",
        "prompt": (
            "实现 S4 IA 第一批（只改 frontend/src/；禁止 git commit；不要动 backend/）。"
            "1) 新建统一 PageHeader 组件：三段式 [返回/面包屑/标题] [分段控件可选] [主按钮][⋯]；主按钮每页 ≤1、次按钮 ≤2，其余进 ⋯ 菜单；移动端主按钮固定底部；"
            "2) 登录所有页面（参考 docs/design/ia-and-automation-spec.md 第三节逐页清单）：资料库首页移除右上「论文分析/对比/知识包」三胶囊（改到左侧工具-论文研究）；"
            "学科页 4 个按钮改为「上传资料」主按钮 + ⋯（生成知识点/生成课程/生成自测）；Tab 6 个收敛为 资料/知识点/课程 + 更多（记录/归档）；"
            "资料行只留「查看」+ ⋯（重新解析/重建索引/移动/删除）；3) 危险操作二次确认；4) 五皮肤 1440/390 适配，无横向溢出，正文≥13px；"
            "5) tsc/build 通过；截图关键页存 docs/audit/s4-*.png。汇报：组件、迁移页面数、构建、截图。"
        ),
        "message": "feat(S4): 统一 PageHeader（一屏一主角）+ 工具归位 + Tab 收敛 + 行内动作降级",
    },
]


def main() -> int:
    acquire_lock()
    start_index = int(sys.argv[sys.argv.index("--from") + 1]) if "--from" in sys.argv else 0
    dry = "--dry-run" in sys.argv
    codex = newest_codex()
    status({"state": "running", "codex": codex, "total": len(TASKS)})
    only = os.environ.get("AUTO2_ONLY", "").strip()
    for index, task in enumerate(TASKS[start_index:], start=start_index):
        tid = task["id"]
        if only and tid not in [x.strip() for x in only.split(",")]:
            print(f"skip (AUTO2_ONLY): {tid}")
            continue
        if (PIPE / f"auto2-{tid}.done").exists():
            print(f"skip done: {tid}")
            continue
        status({"current": tid, "state": "running", "index": index})
        if dry:
            print(f"[dry] {tid}")
            continue
        log_path = PIPE / f"auto2-{tid}.log"
        log_path.write_text("", encoding="utf-8")
        ok = False
        attempt = 0
        quota_waits = 0
        while attempt < 6:
            status({"current": tid, "state": "running-codex", "attempt": attempt + 1,
                    "quota_waits": quota_waits, "index": index})
            cmd = [codex, "exec", "-C", str(ROOT), "-m", "gpt-6.1-sol",
                   "-c", "model_reasoning_effort=high",
                   "--dangerously-bypass-approvals-and-sandbox", "--json", task["prompt"]]
            code, out = run(cmd, ROOT, timeout=7200)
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
                    (PIPE / f"auto2-{tid}.done").write_text(
                        f"{datetime.now().isoformat()} sha={sha}\n", encoding="utf-8")
                    status({"current": tid, "state": "done", "sha": sha, "index": index})
                else:
                    status({"current": tid, "state": "commit-empty", "index": index})
                ok = True
                break
            (PIPE / f"auto2-{tid}.verify.log").write_text(vt, encoding="utf-8")
            status({"current": tid, "state": "verify-failed", "attempt": attempt})
            time.sleep(30)
        if not ok:
            (PIPE / f"auto2-{tid}.failed").write_text("failed after retries", encoding="utf-8")
            status({"current": tid, "state": "failed", "index": index})
            return 1
    status({"state": "finished", "current": None})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
