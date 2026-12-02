"""关闭超时未更新的教学会话（默认 dry-run，不写库）。

背景：Q9 助手把 `TeachingSession.status != 'done'` 视为"作答进行中"；历史遗留
running/paused 会话会让课程/复习入口永久 409。本脚本把超过 N 小时（默认 24）
未更新且未结束的会话关闭（status→done），并在 rubric 记录 abandoned 标记；
与 `assistant_context.guard_assessment` 的读取时惰性清理同一实现，可重复执行。

用法：
    .venv/Scripts/python.exe scripts/close_stale_sessions.py              # dry-run
    .venv/Scripts/python.exe scripts/close_stale_sessions.py --apply
    .venv/Scripts/python.exe scripts/close_stale_sessions.py --database-url sqlite:///data/study.db --hours 24 --apply
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import db  # noqa: E402
from app.services.agent.assistant_context import STALE_HOURS, close_stale_sessions  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="关闭超时未更新的教学会话（默认 dry-run，不写库）")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="只统计，不写库（默认）")
    group.add_argument("--apply", action="store_true", help="把超时会话关闭为 done")
    parser.add_argument("--database-url", help="目标数据库 URL，默认使用应用配置")
    parser.add_argument("--user-id", help="只处理指定用户")
    parser.add_argument("--hours", type=int, default=STALE_HOURS,
                        help=f"超过多少小时未更新视为陈旧（默认 {STALE_HOURS}）")
    parser.add_argument("--json", action="store_true", help="只输出 JSON 报告")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if args.hours < 1:
        parser.error("--hours 必须 >= 1")
    if args.database_url:
        engine = db.make_engine(args.database_url)
    else:
        db.init_db()
        engine = db.engine
    try:
        report = close_stale_sessions(engine, hours=args.hours,
                                      dry_run=not args.apply, user_id=args.user_id)
    finally:
        if args.database_url:
            engine.dispose()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        mode = "APPLY" if report["closed"] or args.apply else "DRY-RUN"
        print(f"[{mode}] 超 {report['hours']}h 未更新的未结束会话："
              f"扫描 {report['scanned']}，已关闭 {report['closed']}")
        for identifier in report["sessions"][:20]:
            print(f"  - {identifier}")
        if not args.apply:
            print("  （dry-run，未写库；确认后加 --apply）")
    return 0


if __name__ == "__main__":  # pragma: no cover - 运维入口
    raise SystemExit(main())
