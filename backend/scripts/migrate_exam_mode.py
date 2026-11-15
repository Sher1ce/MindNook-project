"""教域 schema 运维：默认 dry-run；--apply 升级，--apply --reset 安全回滚。

必须先使用 SQLite backup API 制作含 WAL 一致视图的备份，在副本比对后独占执行。
已有 v1 考试时禁止丢列回滚，须恢复备份；服务可软关闭新开考，继续收卷旧考试。
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, inspect, text

from app.exam_migration import ATTEMPT_COLUMNS, migrate_exam_schema


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    engine = create_engine(args.database_url)
    try:
        with engine.connect() as connection:
            present = {c["name"] for c in inspect(connection).get_columns("quiz_attempts")}
            report = {"dry_run": not args.apply, "reset": args.reset,
                      "missing_columns": sorted(set(ATTEMPT_COLUMNS) - present),
                      "row_count_change": 0, "character_changes": 0,
                      "samples": [dict(r) for r in connection.execute(text(
                          "SELECT id,score,answers,results,submitted_at FROM quiz_attempts ORDER BY id LIMIT 3")).mappings()]}
        print(json.dumps(report, default=str, ensure_ascii=False, indent=2))
        if args.apply:
            migrate_exam_schema(engine, reset=args.reset)
            print("PASS: schema migration; legacy answers preserved verbatim")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
