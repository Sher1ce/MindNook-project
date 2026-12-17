"""资料 chunk 去重（Q11 重索引遗留，默认 dry-run，不写库）。

背景：`index_document` 默认的 retire 语义会把旧片段保留为退休行（供旧引用回溯），
与重索引新片段同 `(document_id, ordinal)`，全表出现重复；活动片段检索不受影响，
但总数/计数被污染。本脚本按 `(document_id, ordinal)` 分组，保留 **created_at 最新**
的一条（净化版），同 created_at 保留 id 较大者，删除其余并同步 chunk_fts /
curation_retired_chunks；分批事务，可重复执行（无重复时 0 并退出 0）。

用法：
    .venv/Scripts/python.exe scripts/tools/dedupe_chunks.py                 # dry-run
    .venv/Scripts/python.exe scripts/tools/dedupe_chunks.py --apply
    .venv/Scripts/python.exe scripts/tools/dedupe_chunks.py --database-url sqlite:///data/study.db --json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from sqlalchemy import bindparam, delete, func, select, text
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app import db  # noqa: E402
from app.models.curation_models import CurationRetiredChunk  # noqa: E402
from app.models import Chunk, Document  # noqa: E402

BATCH_SIZE = 500
MAX_DOCUMENTS = 200


def _sort_key(row):
    """created_at 最新优先；同时间保留 id 较大者。"""
    return (row.created_at or datetime.min, row.id)


def _counts(session) -> tuple[int, int]:
    total = session.scalar(select(func.count()).select_from(Chunk)) or 0
    distinct = session.scalar(select(func.count()).select_from(
        select(Chunk.document_id, Chunk.ordinal).distinct().subquery())) or 0
    return total, distinct


def dedupe(target_engine, *, apply: bool = False, document_ids: list[str] | None = None,
           batch_size: int = BATCH_SIZE) -> dict:
    """按 (document_id, ordinal) 去重；apply=False 只报告。"""
    factory = sessionmaker(bind=target_engine, expire_on_commit=False)
    report = {
        "apply": apply, "total_before": 0, "total_after": 0,
        "distinct_before": 0, "distinct_after": 0,
        "duplicate_groups": 0, "to_delete": 0, "deleted": 0,
        "unique_after": True, "documents": [], "failures": [],
    }
    with factory() as session:
        statement = select(Chunk.id, Chunk.document_id, Chunk.ordinal, Chunk.created_at)
        if document_ids:
            statement = statement.where(Chunk.document_id.in_(document_ids))
        rows = list(session.execute(statement.order_by(
            Chunk.document_id, Chunk.ordinal, Chunk.created_at, Chunk.id)))
        report["total_before"] = len(rows)
        groups: dict[tuple[str, int], list] = defaultdict(list)
        for row in rows:
            groups[(row.document_id, row.ordinal)].append(row)
        report["distinct_before"] = len(groups)
        victims: list[str] = []
        per_document: dict[str, dict] = {}
        for (document_id, _ordinal), group in groups.items():
            if len(group) <= 1:
                continue
            report["duplicate_groups"] += 1
            keeper = max(group, key=_sort_key)
            removed = [row.id for row in group if row.id != keeper.id]
            victims.extend(removed)
            entry = per_document.setdefault(
                document_id, {"document_id": document_id, "before": 0,
                              "after": 0, "deleted": 0})
            entry["before"] += len(group)
            entry["deleted"] += len(removed)
        report["to_delete"] = len(victims)
        titles = dict(session.execute(select(Document.id, Document.title).where(
            Document.id.in_(per_document))).all()) if per_document else {}
        for document_id, entry in list(per_document.items())[:MAX_DOCUMENTS]:
            entry["title"] = titles.get(document_id)
            entry["after"] = entry["before"] - entry["deleted"]
            report["documents"].append(entry)
        if not apply:
            report["total_after"] = report["total_before"] - report["to_delete"]
            report["distinct_after"] = report["distinct_before"]
            report["unique_after"] = (report["total_after"] == report["distinct_after"])
            return report
        for start in range(0, len(victims), max(1, batch_size)):
            batch = victims[start:start + max(1, batch_size)]
            try:
                session.execute(delete(CurationRetiredChunk).where(
                    CurationRetiredChunk.chunk_id.in_(batch)))
                session.execute(delete(Chunk).where(Chunk.id.in_(batch)))
                session.execute(
                    text("DELETE FROM chunk_fts WHERE chunk_id IN :ids").bindparams(
                        bindparam("ids", expanding=True)), {"ids": batch})
                session.commit()
                report["deleted"] += len(batch)
            except Exception as exc:  # noqa: BLE001 — 单批失败回滚并记录，继续下一批
                session.rollback()
                report["failures"].append(
                    {"batch_start": start, "error": f"{type(exc).__name__}: {exc}"})
        report["total_after"], report["distinct_after"] = _counts(session)
        report["unique_after"] = report["total_after"] == report["distinct_after"]
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="chunk 去重（默认 dry-run，不写库；保留 created_at 最新一条）")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="只报告，不写库（默认）")
    group.add_argument("--apply", action="store_true", help="删除重复的旧 chunk")
    parser.add_argument("--database-url", help="目标数据库 URL，默认使用应用配置")
    parser.add_argument("--document-id", action="append", dest="document_ids",
                        help="只处理指定资料（可重复）")
    parser.add_argument("--batch-size", type=int, default=BATCH_SIZE,
                        help=f"每批事务删除条数（默认 {BATCH_SIZE}）")
    parser.add_argument("--json", action="store_true", help="只输出 JSON 报告")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if args.database_url:
        engine = db.make_engine(args.database_url)
    else:
        db.init_db()
        engine = db.engine
    try:
        report = dedupe(engine, apply=args.apply, document_ids=args.document_ids,
                        batch_size=args.batch_size)
    finally:
        if args.database_url:
            engine.dispose()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        mode = "APPLY" if args.apply else "DRY-RUN"
        print(f"[{mode}] chunk 总数 {report['total_before']} → {report['total_after']}，"
              f"distinct(doc,ordinal) {report['distinct_before']} → "
              f"{report['distinct_after']}，唯一={report['unique_after']}")
        print(f"  重复组 {report['duplicate_groups']}，将删除 {report['to_delete']}，"
              f"已删除 {report['deleted']}")
        for entry in report["documents"][:10]:
            print(f"  - {entry['title'] or entry['document_id']}："
                  f"{entry['before']} → {entry['after']}（删 {entry['deleted']}）")
        for failure in report["failures"]:
            print(f"  失败 {failure}")
        if not args.apply:
            print("  （dry-run，未写库；确认后加 --apply）")
    ok = report["unique_after"] and not report["failures"]
    return 0 if ok else 1


if __name__ == "__main__":  # pragma: no cover - 运维入口
    raise SystemExit(main())
