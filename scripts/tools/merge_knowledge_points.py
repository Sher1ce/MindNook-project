"""合并同用户、同学科内归一化名称相似度 >= 0.85 的知识点。

默认干跑，仅输出计划。示例
    python scripts/tools/merge_knowledge_points.py --dry-run
    python scripts/tools/merge_knowledge_points.py --execute
    python scripts/tools/merge_knowledge_points.py --database-url sqlite:///copy.db --execute
"""
import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session, defer

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.config import get_settings
from app.db import make_engine
from app.models import KnowledgePoint
from app.services.knowledge.knowledge import merge_points, point_groups


def merge_duplicates(db, *, execute=False, user_id=None, subject_id=None):
    # 执行模式在读取计划之前取得 SQLite 写锁，整个合并在一个事务内完成。
    if execute and db.bind.dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
        if "version" not in {column["name"] for column in inspect(db.connection()).get_columns("knowledge_points")}:
            db.execute(text("ALTER TABLE knowledge_points ADD COLUMN version INTEGER NOT NULL DEFAULT 1"))
    query = select(KnowledgePoint)
    if not execute:
        # 旧库可能尚未由应用启动流程迁移 version，干跑仍可读取且不改 schema。
        query = query.options(defer(KnowledgePoint.version))
    if user_id is not None:
        query = query.where(KnowledgePoint.user_id == user_id)
    if subject_id is not None:
        query = query.where(KnowledgePoint.subject_id == (None if subject_id == "none" else subject_id))
    groups = point_groups(db.scalars(query).all())
    plan = []
    for group in groups:
        target = group[0]
        for source in group[1:]:
            plan.append({"user_id": target.user_id, "subject_id": target.subject_id,
                         "source_id": source.id, "source_name": source.name,
                         "target_id": target.id, "target_name": target.name})
            if execute:
                merge_points(db, source, target)
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="仅打印计划（默认）")
    mode.add_argument("--execute", action="store_true", help="在一个事务中执行合并")
    parser.add_argument("--database-url", help="数据库 URL，默认使用应用配置")
    parser.add_argument("--user-id", help="仅处理指定用户，默认处理所有用户并保持用户隔离")
    parser.add_argument("--subject-id", help="仅处理指定学科，none 表示无学科")
    args = parser.parse_args()
    engine = make_engine(args.database_url or get_settings().resolved_database_url())
    try:
        with Session(engine) as db:
            plan = merge_duplicates(db, execute=args.execute, user_id=args.user_id, subject_id=args.subject_id)
            if args.execute:
                db.commit()
            else:
                db.rollback()
        print(json.dumps({"mode": "execute" if args.execute else "dry-run", "merged_count": len(plan),
                          "merges": plan}, ensure_ascii=True, indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
