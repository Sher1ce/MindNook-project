"""资料清洗层回填（决策 §19）：默认 dry-run，显式 --apply 才写库。

用法：
    .venv/Scripts/python scripts/tools/backfill_clean_text.py
    .venv/Scripts/python scripts/tools/backfill_clean_text.py --apply
    .venv/Scripts/python scripts/tools/backfill_clean_text.py --database-url sqlite:///data/study.db --apply
    .venv/Scripts/python scripts/tools/backfill_clean_text.py --user-id local --limit 20
    .venv/Scripts/python scripts/tools/backfill_clean_text.py --reset            # 预演重算覆盖
    .venv/Scripts/python scripts/tools/backfill_clean_text.py --reset --apply    # 重算并覆盖

行为：
- 只为 ``documents.content_clean`` 为空的旧资料回填清洗层与 ``clean_stats``；
  已有清洗结果的资料跳过，重复执行安全（幂等）。
- ``--reset``：忽略已有 content_clean，对目标资料按原始层重算并用修复后的规则
  覆盖 content_clean/clean_stats（P0 符号误删修复后必须重算；dry-run 只预演）。
- 原文优先取自原始层：归档正文或原件；原始层缺失时退回既有片段重建，
  保证老数据仍能展示净化文本。
- dry-run 只解析与统计，不写 ``content_clean``/``clean_stats``；默认模式即 dry-run。
- 本脚本不自动执行，也不自动重建索引；重索引仍走资料详情/重解析入口。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app import db  # noqa: E402
from app.models.curation_models import active_chunk  # noqa: E402
from app.models import Chunk, Document  # noqa: E402
from app.services.materials import documents, text_clean  # noqa: E402
from app.services.materials.parsing import ParsedPage, ParseError  # noqa: E402

MAX_FAILURES = 200
MAX_DOCUMENTS = 200


def _pages_from_chunks(session, document) -> list[ParsedPage]:
    """原始层缺失时的兜底：用既有片段按 80 字重叠拼回正文。"""
    chunks = session.scalars(select(Chunk).where(
        Chunk.document_id == document.id, Chunk.user_id == document.user_id,
        active_chunk(),
    ).order_by(Chunk.ordinal, Chunk.id)).all()
    if not chunks:
        raise ParseError("原始层与既有片段均缺失")
    text = chunks[0].text + "".join(chunk.text[80:] for chunk in chunks[1:])
    return [ParsedPage(text, "既有片段")]


def _pages(session, document) -> list[ParsedPage]:
    try:
        return documents.raw_pages(session, document)
    except (ParseError, OSError, TypeError, ValueError):
        return _pages_from_chunks(session, document)


def backfill(target_engine, *, dry_run: bool = True, user_id: str | None = None,
             limit: int | None = None, reset: bool = False,
             document_ids: list[str] | None = None) -> dict:
    """回填/重算清洗层；返回计数报告（dry_run 不写库）。

    reset=True 时忽略已有 content_clean，用当前（修复后）规则重算覆盖；
    dry_run 只预演，报告 documents 给出逐份 chars_before/after 与删除计数。
    """
    db.ensure_document_clean_columns(target_engine)
    factory = sessionmaker(bind=target_engine, expire_on_commit=False)
    report = {
        "dry_run": dry_run, "reset": reset, "scanned": 0, "processed": 0,
        "updated": 0, "skipped": 0, "failed": 0, "chars_before": 0,
        "chars_after": 0, "documents": [], "failures": [],
    }
    with factory() as session:
        query = select(Document).order_by(Document.created_at, Document.id)
        if user_id is not None:
            query = query.where(Document.user_id == user_id)
        if document_ids:
            query = query.where(Document.id.in_(document_ids))
        if limit is not None:
            query = query.limit(limit)
        rows = session.scalars(query).all()
        for document in rows:
            identifier, title = document.id, document.title
            report["scanned"] += 1
            if document.content_clean and not reset:
                report["skipped"] += 1
                continue
            try:
                pages = _pages(session, document)
                cleaned, stats = text_clean.clean_pages(pages)
                content = "\n\n".join(page.text for page in cleaned)
                if not content.strip():
                    raise ValueError("清洗后无正文")
                report["processed"] += 1
                report["chars_before"] += stats["chars_before"]
                report["chars_after"] += stats["chars_after"]
                if len(report["documents"]) < MAX_DOCUMENTS:
                    report["documents"].append({
                        "id": identifier, "title": title,
                        "chars_before": stats["chars_before"],
                        "chars_after": stats["chars_after"],
                        "removed_emoji": stats["removed_emoji"],
                        "removed_decor": stats["removed_decor"],
                        "removed_headers": stats["removed_headers"],
                        "unknown_glyphs": stats["unknown_glyphs"],
                    })
                if dry_run:
                    continue
                document.content_clean = content
                document.clean_stats = stats
                session.commit()
                report["updated"] += 1
            except Exception as exc:  # noqa: BLE001 — 单条失败不阻断其余资料
                session.rollback()
                report["failed"] += 1
                if len(report["failures"]) < MAX_FAILURES:
                    report["failures"].append({
                        "id": identifier, "title": title,
                        "error": f"{type(exc).__name__}: {exc}",
                    })
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="资料清洗层回填（默认 dry-run，不写库）")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="只解析统计，不写库（默认）")
    group.add_argument("--apply", action="store_true", help="写入 content_clean / clean_stats")
    parser.add_argument("--database-url", help="目标数据库 URL，默认使用应用配置")
    parser.add_argument("--user-id", help="只处理指定用户")
    parser.add_argument("--limit", type=int, help="最多处理多少份资料（排查用）")
    parser.add_argument("--document-id", action="append", dest="document_ids",
                        help="只处理指定资料 id（可重复；--reset 比对用）")
    parser.add_argument("--reset", action="store_true",
                        help="忽略已有 content_clean，按原始层重算覆盖（P0 修复后必须重算）")
    args = parser.parse_args(argv)
    if args.database_url:
        engine = db.make_engine(args.database_url)
    else:
        db.init_db()
        engine = db.engine
    try:
        report = backfill(engine, dry_run=not args.apply,
                          user_id=args.user_id, limit=args.limit,
                          reset=args.reset, document_ids=args.document_ids)
    finally:
        if args.database_url:
            engine.dispose()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":  # pragma: no cover - 运维入口
    raise SystemExit(main())
