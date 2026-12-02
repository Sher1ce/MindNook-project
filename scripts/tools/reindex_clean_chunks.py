"""老 chunk 重索引（Q11）：按清洗层重建 chunks，默认 dry-run，显式 --apply 才写库。

背景：Q4 已把清洗结果回填到 ``documents.content_clean``，但既有 chunks 仍按
原文（content_md）切开，检索命中与讲解素材仍是脏文本。本脚本用清洗层文本重建
chunks，让检索/讲解读净化后正文；文档 id/标题/学科/来源/清洗层字段保持不变。

用法：
    .venv/Scripts/python.exe scripts/tools/reindex_clean_chunks.py
    .venv/Scripts/python.exe scripts/tools/reindex_clean_chunks.py --apply
    .venv/Scripts/python.exe scripts/tools/reindex_clean_chunks.py --database-url sqlite:///data/study.db --apply
    .venv/Scripts/python.exe scripts/tools/reindex_clean_chunks.py --user-id local --limit 20

行为与安全边界：
- 只处理 content_clean 非空（去空白后）的资料；按清洗层文本重新切块并（apply 时）
  计算向量，再用 ``documents.index_document(prepared=...)`` 替换旧 chunk 与 FTS 行。
- **不二次清洗**：content_clean/clean_stats 原样传回索引层，避免清洗统计被二次
  清洗改写；清洗层是整篇正文，重索引后的 locator 为「清洗层#N」，不再保证原页码。
- **幂等**：先比较目标片段与当前活跃 chunk 的 (text, heading) 序列；一致即
  unchanged，apply 不写库。重复执行不新增 chunk/DocumentVersion/FTS 行。
  apply 走 `index_document(replace=True)`：先硬删除该文档旧片段（含历史退休行）
  与 FTS，再写新片段，保证 (document_id, ordinal) 全表唯一。
- **失败隔离**：逐文档独立事务；单条异常 rollback 并记录 failures，不影响其他资料。
- **订正保护**：存在未回滚的 ``ocr_fix`` auto_applied 订正的资料默认跳过并列出，
  避免清洗层重建覆盖人工/自动订正文本。
- dry-run 只读（不加载 embedding、不写库），输出 before/after chunk 数、变更清单
  与差异样例；``--apply`` 才替换。旧 chunk 由 ``curation_changes.retire_chunks``
  退休保留（引用可回溯），检索只看活跃片段。
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app import db  # noqa: E402
from app.models.curation_models import CurationItem, active_chunk  # noqa: E402
from app.models import Chunk, Document  # noqa: E402
from app.services.materials import embeddings  # noqa: E402
from app.services.materials import documents  # noqa: E402
from app.services.materials.chunking import chunk_pages  # noqa: E402
from app.services.materials.parsing import ParsedPage  # noqa: E402

MAX_FAILURES = 200
MAX_SAMPLES = 3
SAMPLE_CHARS = 100
CLEAN_LOCATOR = "清洗层"


@dataclass
class Plan:
    status: str  # changed / unchanged / skipped
    before: int
    after: int
    reason: str | None = None
    samples: list[dict] = field(default_factory=list)
    pieces: list = field(default_factory=list, repr=False, compare=False)


def _clip(value: str | None, limit: int = SAMPLE_CHARS) -> str:
    text = "" if value is None else str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _active_chunks(session, document) -> list[Chunk]:
    return list(session.scalars(select(Chunk).where(
        Chunk.document_id == document.id, Chunk.user_id == document.user_id,
        active_chunk(),
    ).order_by(Chunk.ordinal, Chunk.id)))


def _has_curated_corrections(session, document) -> bool:
    """有未回滚的自动 OCR 订正 → 清洗层重建可能覆盖订正文本，需人工复核。"""
    return session.scalar(select(CurationItem.id).where(
        CurationItem.user_id == document.user_id,
        CurationItem.document_id == document.id,
        CurationItem.kind == "ocr_fix",
        CurationItem.status == "auto_applied",
        CurationItem.rolled_back_at.is_(None),
    ).limit(1)) is not None


def _pieces(document) -> list:
    """从已落库清洗层切块（不二次清洗）。"""
    clean = document.content_clean or ""
    if not clean.strip():
        raise ValueError("清洗层为空")
    pieces = chunk_pages([ParsedPage(clean, CLEAN_LOCATOR,
                                     list(document.warnings or []))])
    if not pieces:
        raise ValueError("清洗层未切出片段")
    return pieces


def _embed(pieces):
    vectors = embeddings.embed([piece.text for piece in pieces])
    if vectors and len(vectors) != len(pieces):
        raise ValueError("向量数量与片段不匹配")
    return vectors


def _signature(chunks_or_pieces) -> list[tuple[str, str | None]]:
    return [(item.text, item.heading) for item in chunks_or_pieces]


def _diff_samples(current: list[Chunk], pieces, limit: int = 2) -> list[dict]:
    samples = []
    for index, (old, new) in enumerate(zip(current, pieces)):
        if (old.text, old.heading) == (new.text, new.heading):
            continue
        samples.append({"index": index + 1,
                        "before": _clip(old.text), "after": _clip(new.text)})
        if len(samples) >= limit:
            break
    if not samples and len(current) != len(pieces):
        samples.append({"index": 1, "before": _clip(current[0].text if current else ""),
                        "after": _clip(pieces[0].text if pieces else "")})
    return samples


def _plan(session, document, *, collect_samples: bool) -> Plan:
    current = _active_chunks(session, document)
    pieces = _pieces(document)
    if _signature(current) == _signature(pieces):
        return Plan("unchanged", len(current), len(pieces))
    samples = _diff_samples(current, pieces) if collect_samples else []
    return Plan("changed", len(current), len(pieces), samples=samples, pieces=pieces)


def _apply(session, document, pieces) -> None:
    prepared = documents.PreparedIndex(
        pages=[ParsedPage(document.content_clean, CLEAN_LOCATOR,
                          list(document.warnings or []))],
        pieces=pieces,
        vectors=_embed(pieces),
        content_clean=document.content_clean,
        clean_stats=document.clean_stats or {},
        source_chars=document.char_count or len(document.content_clean or ""),
    )
    documents.index_document(session, document, commit=False, prepared=prepared,
                             replace=True)
    # 替换必须真的生效：curation 保护等路径可能静默跳过，此处兜底不让报告说谎。
    if _signature(_active_chunks(session, session.get(Document, document.id))) \
            != _signature(pieces):
        raise RuntimeError("片段替换未生效（可能被 curation 保护跳过），请人工复核")
    session.commit()


def _document_ids(session, *, user_id: str | None, limit: int | None,
                  document_ids: list[str] | None) -> list[str]:
    query = select(Document.id).where(
        Document.content_clean.is_not(None), func.trim(Document.content_clean) != "")
    if user_id is not None:
        query = query.where(Document.user_id == user_id)
    if document_ids:
        query = query.where(Document.id.in_(document_ids))
    if limit is not None:
        query = query.limit(limit)
    return list(session.scalars(query.order_by(Document.created_at, Document.id)))


def reindex(target_engine, *, apply: bool = False, user_id: str | None = None,
            limit: int | None = None,
            document_ids: list[str] | None = None) -> dict:
    """按清洗层重建 chunk；apply=False 为只读 dry-run。"""
    db.ensure_document_clean_columns(target_engine)
    factory = sessionmaker(bind=target_engine, expire_on_commit=False)
    report = {
        "apply": apply, "scanned": 0, "changed": 0, "unchanged": 0,
        "skipped": 0, "failed": 0, "chunks_before": 0, "chunks_after": 0,
        "changed_documents": [], "skipped_documents": [],
        "failures": [], "samples": [],
    }
    with factory() as session:
        for document_id in _document_ids(session, user_id=user_id, limit=limit,
                                         document_ids=document_ids):
            document = session.get(Document, document_id)
            if document is None:
                continue
            report["scanned"] += 1
            before = len(_active_chunks(session, document))
            report["chunks_before"] += before
            try:
                if not (document.content_clean or "").strip():
                    report["skipped"] += 1
                    report["chunks_after"] += before
                    report["skipped_documents"].append({
                        "id": document.id, "title": document.title,
                        "reason": "empty_clean", "chunks": before})
                    continue
                if _has_curated_corrections(session, document):
                    report["skipped"] += 1
                    report["chunks_after"] += before
                    report["skipped_documents"].append({
                        "id": document.id, "title": document.title,
                        "reason": "curated_corrections", "chunks": before})
                    continue
                plan = _plan(session, document, collect_samples=not apply)
                if plan.status == "unchanged":
                    report["unchanged"] += 1
                    report["chunks_after"] += before
                    continue
                report["changed"] += 1
                entry = {"id": document.id, "title": document.title,
                         "chunks_before": plan.before, "chunks_after": plan.after}
                if len(report["changed_documents"]) < MAX_FAILURES:
                    report["changed_documents"].append(entry)
                    if plan.samples and len(report["samples"]) < MAX_SAMPLES:
                        report["samples"].append({
                            "id": document.id, "title": document.title,
                            "diff": plan.samples})
                if apply:
                    try:
                        _apply(session, document, plan.pieces)
                        report["chunks_after"] += len(_active_chunks(
                            session, session.get(Document, document.id)))
                    except Exception as exc:  # noqa: BLE001 — 单条失败不阻断其余资料
                        session.rollback()
                        report["changed"] -= 1
                        report["changed_documents"] = [
                            item for item in report["changed_documents"]
                            if item["id"] != document_id]
                        report["failed"] += 1
                        report["chunks_after"] += before
                        if len(report["failures"]) < MAX_FAILURES:
                            report["failures"].append({
                                "id": document_id, "title": document.title,
                                "error": f"{type(exc).__name__}: {exc}"})
                else:
                    report["chunks_after"] += plan.after
            except Exception as exc:  # noqa: BLE001 — 单条失败不阻断其余资料
                session.rollback()
                report["failed"] += 1
                report["chunks_after"] += before
                if len(report["failures"]) < MAX_FAILURES:
                    report["failures"].append({
                        "id": document_id, "title": getattr(document, "title", ""),
                        "error": f"{type(exc).__name__}: {exc}"})
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="老 chunk 按清洗层重索引（默认 dry-run，不写库）")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true",
                       help="只统计 before/after 与差异样例（默认）")
    group.add_argument("--apply", action="store_true", help="替换旧 chunks 并同步 FTS")
    parser.add_argument("--database-url", help="目标数据库 URL，默认使用应用配置")
    parser.add_argument("--user-id", help="只处理指定用户")
    parser.add_argument("--limit", type=int, help="最多处理多少份资料（排查用）")
    parser.add_argument("--document-id", action="append", dest="document_ids",
                        help="只处理指定资料 id（可重复）")
    parser.add_argument("--json", action="store_true", help="只输出 JSON 报告")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # Windows 控制台默认 GBK，样例可能含符号
            stream.reconfigure(encoding="utf-8", errors="replace")
    if args.database_url:
        engine = db.make_engine(args.database_url)
    else:
        db.init_db()
        engine = db.engine
    try:
        report = reindex(engine, apply=args.apply, user_id=args.user_id,
                         limit=args.limit, document_ids=args.document_ids)
    finally:
        if args.database_url:
            engine.dispose()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        mode = "APPLY" if report["apply"] else "DRY-RUN"
        print(f"[{mode}] 扫描 {report['scanned']} 份资料，"
              f"chunk {report['chunks_before']} → {report['chunks_after']}")
        print(f"  变更 {report['changed']} / 无差异 {report['unchanged']} / "
              f"跳过 {report['skipped']} / 失败 {report['failed']}")
        for entry in report["changed_documents"][:10]:
            print(f"  - {entry['title']}：{entry['chunks_before']} → "
                  f"{entry['chunks_after']} 片段")
        for entry in report["skipped_documents"][:10]:
            print(f"  ! 跳过 {entry['title']}（{entry['reason']}）")
        for entry in report["samples"]:
            print(f"  样例 {entry['title']}")
            for diff in entry["diff"]:
                print(f"    旧: {diff['before']}")
                print(f"    新: {diff['after']}")
        for failure in report["failures"]:
            print(f"  失败 {failure['title']}: {failure['error']}")
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":  # pragma: no cover - 运维入口
    raise SystemExit(main())
