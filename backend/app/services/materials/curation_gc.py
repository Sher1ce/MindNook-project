"""资域：退休片段的保守清理——默认只报告，显式确认才删，全程留审计。

安全口径（比“历史引用永不悬空”有意收紧，且可核对）：
1. 只处理已退休（已退出当前片段）且属于当前用户的 chunk；
2. 任何 curation item 的 before/after/evidence 引用它 → 保留（回滚与证据复核还要读实体）；
3. 先检查被引用的每个 document_versions 快照：只有快照里逐字保存了同一份文本才算
   自包含；缺文本或与实体不一致 → 保留（不破坏历史版本引用）；
4. 通过检查的片段删除实体，版本快照里的文本仍可审计；删除动作连同 dry-run 一起
   写入 curation_gc_runs，便于事后追溯。
"""
import logging

from sqlalchemy import delete, func, select, text

from ...models.curation_models import (
    CurationGcRun, CurationItem, CurationRetiredChunk, DocumentVersion,
)
from ...models import Chunk, Document
from .curation import _owned, _write_lock

logger = logging.getLogger(__name__)

SAMPLE_LIMIT = 20


def _chunk_ids(value):
    """Collect chunk ids from the JSON shapes items and snapshots use."""
    found = set()
    if isinstance(value, dict):
        for key, entry in value.items():
            if key == "chunk_id" and isinstance(entry, str):
                found.add(entry)
            else:
                found |= _chunk_ids(entry)
    elif isinstance(value, list):
        for entry in value:
            found |= _chunk_ids(entry)
    return found


def _candidates(db, user_id, document_id):
    query = select(Chunk).join(
        CurationRetiredChunk, CurationRetiredChunk.chunk_id == Chunk.id).where(
        Chunk.user_id == user_id)
    if document_id is not None:
        query = query.where(Chunk.document_id == document_id)
    return db.scalars(query.order_by(Chunk.document_id, Chunk.ordinal, Chunk.id)).all()


def _references(db, user_id, document_ids):
    """Returns (item-referenced ids, {chunk_id: texts recorded by versions})."""
    items = set()
    for item in db.scalars(select(CurationItem).where(
            CurationItem.user_id == user_id, CurationItem.document_id.in_(document_ids))):
        items |= _chunk_ids(item.before) | _chunk_ids(item.after) | _chunk_ids(item.evidence)
    versions = {}
    for snapshot in db.scalars(select(DocumentVersion.snapshot).where(
            DocumentVersion.user_id == user_id,
            DocumentVersion.document_id.in_(document_ids))):
        for entry in (snapshot or {}).get("chunks", []):
            identifier = entry.get("id") if isinstance(entry, dict) else None
            if isinstance(identifier, str):
                versions.setdefault(identifier, set()).add(entry.get("text"))
    return items, versions


def scan(db, user_id, document_id=None):
    """Read-only classification of retired chunks into collectible / protected."""
    candidates = _candidates(db, user_id, document_id)
    if not candidates:
        return [], []
    item_refs, version_refs = _references(
        db, user_id, {chunk.document_id for chunk in candidates})
    collectible, protected = [], []
    for chunk in candidates:
        reasons = []
        if chunk.id in item_refs:
            reasons.append("item")
        if chunk.id in version_refs and any(
                not isinstance(recorded, str) or recorded != chunk.text
                for recorded in version_refs[chunk.id]):
            reasons.append("version")
        if reasons:
            protected.append({"chunk_id": chunk.id, "document_id": chunk.document_id,
                              "reasons": reasons})
        else:
            collectible.append(chunk)
    return collectible, protected


def _purge(db, chunk):
    db.execute(delete(CurationRetiredChunk).where(CurationRetiredChunk.chunk_id == chunk.id))
    db.execute(text("DELETE FROM chunk_fts WHERE chunk_id=:id"), {"id": chunk.id})
    db.delete(chunk)


def cleanup(db, user_id, document_id=None, confirm=False, limit=500):
    """Scan (and with ``confirm`` delete) collectible retired chunks for one user."""
    if document_id is not None:
        _owned(db, Document, document_id, user_id)
    if confirm:
        _write_lock(db)
        # 写锁内重新校验并重扫：扫描与删除之间不得插进新的引用。
        if document_id is not None:
            _owned(db, Document, document_id, user_id)
        collectible, protected = scan(db, user_id, document_id)
        doomed = collectible[:limit]
        # 删除前先记下被删对象，审计日志里保留一批 id 便于事后追溯。
        deleted_sample = [{"chunk_id": chunk.id, "document_id": chunk.document_id}
                          for chunk in doomed[:SAMPLE_LIMIT]]
        for chunk in doomed:
            _purge(db, chunk)
        db.flush()
    else:
        collectible, protected = scan(db, user_id, document_id)
        doomed, deleted_sample = [], []
    reasons = {}
    for entry in protected:
        for reason in entry["reasons"]:
            reasons[reason] = reasons.get(reason, 0) + 1
    sample = protected[:SAMPLE_LIMIT]
    run = CurationGcRun(
        user_id=user_id, document_id=document_id, dry_run=not confirm,
        scanned=len(collectible) + len(protected), reclaimable=len(collectible),
        deleted=len(doomed), protected=len(protected),
        details={"protected_reasons": reasons, "sample": sample,
                 "deleted_sample": deleted_sample, "limit": limit,
                 "deferred": max(0, len(collectible) - len(doomed))},
    )
    db.add(run)
    db.commit()
    logger.info("curation_gc_run document_id=%s dry_run=%s scanned=%s deleted=%s protected=%s",
                document_id, run.dry_run, run.scanned, run.deleted, run.protected)
    return run_out(run)


def run_out(run):
    details = run.details or {}
    return {"audit_id": run.id, "document_id": run.document_id, "dry_run": run.dry_run,
            "scanned": run.scanned, "reclaimable": run.reclaimable,
            "deleted": run.deleted, "protected": run.protected,
            "reasons": details.get("protected_reasons", {}),
            "sample": details.get("sample", []),
            "deleted_sample": details.get("deleted_sample", []),
            "deferred": details.get("deferred", 0), "created_at": run.created_at}


def runs(db, user_id, document_id=None, limit=20, offset=0):
    if document_id is not None:
        _owned(db, Document, document_id, user_id)
    query = select(CurationGcRun).where(CurationGcRun.user_id == user_id)
    if document_id is not None:
        query = query.where(CurationGcRun.document_id == document_id)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(
        CurationGcRun.created_at.desc(), CurationGcRun.id.desc()).limit(limit).offset(offset))
    return {"items": [run_out(run) for run in rows], "total": total}
