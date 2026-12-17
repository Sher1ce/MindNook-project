"""资域：治理快照、保留历史片段及按字段校验的原子变更。"""
import json
from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import delete, select, text

from ...models.curation_models import CurationItem, CurationJob, CurationRetiredChunk, DocumentVersion, active_chunk
from ...models import (
    Chunk, Chapter, Document, KnowledgePoint, KnowledgePointDocument, Subject, new_id, now,
)

CHUNK_FIELDS = ("id", "ordinal", "text", "heading", "locator", "section_id", "source")

# 纯待核建议：只在用户显式确认后标记「已核对」，绝不改写原文或生成子文档。
REVIEW_KINDS = ("split", "other")


def snapshot(db, document):
    chunks = db.scalars(select(Chunk).where(
        Chunk.document_id == document.id, Chunk.user_id == document.user_id, active_chunk()
    ).order_by(Chunk.ordinal, Chunk.id)).all()
    return {"id": document.id, "user_id": document.user_id, "title": document.title,
            "subject_id": document.subject_id, "chapter_id": document.chapter_id,
            "tags": list(document.tags or []), "char_count": document.char_count,
            "chunks": [{key: getattr(chunk, key) for key in CHUNK_FIELDS} for chunk in chunks]}


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def save_version(db, document, reason, job_id=None):
    frozen = snapshot(db, document)
    version = DocumentVersion(user_id=document.user_id, document_id=document.id,
                              job_id=job_id, reason=reason, content_hash=digest(frozen), snapshot=frozen)
    db.add(version)
    return version


def retire_chunks(db, document_id):
    """Preserve old Chunk IDs/content for citations; only remove current FTS rows."""
    document = db.get(Document, document_id)
    if document is None:
        return
    chunks = db.scalars(select(Chunk).where(
        Chunk.document_id == document_id, Chunk.user_id == document.user_id, active_chunk())).all()
    if chunks:
        save_version(db, document, "reindex")
        for chunk in chunks:
            db.add(CurationRetiredChunk(chunk_id=chunk.id))
    db.execute(text("DELETE FROM chunk_fts WHERE document_id=:id"), {"id": document_id})
    db.flush()


def preserve_curated_reindex(db, document, pieces):
    """An unchanged source must not silently undo previously curated OCR text."""
    jobs = db.scalars(select(CurationJob).where(
        CurationJob.user_id == document.user_id, CurationJob.document_id == document.id,
        CurationJob.status == "done", CurationJob.rolled_back_at.is_(None),
    ).order_by(CurationJob.created_at.desc(), CurationJob.id.desc()))
    actual = [(c.ordinal, c.text, c.heading, c.locator, c.section_id, c.source) for c in pieces]
    current = {c["id"]: c for c in snapshot(db, document)["chunks"]}
    for job in jobs:
        expected = [(c["ordinal"], c["text"], c["heading"], c["locator"], c["section_id"], c["source"])
                    for c in job.input_snapshot["chunks"]]
        if actual != expected:
            continue
        corrections = db.scalars(select(CurationItem).where(
            CurationItem.user_id == document.user_id, CurationItem.job_id == job.id,
            CurationItem.kind == "ocr_fix", CurationItem.status == "auto_applied",
            CurationItem.rolled_back_at.is_(None))).all()
        if corrections and all(item.after.get("chunk_id") in current
                and current[item.after["chunk_id"]]["text"] == item.after["text"] for item in corrections):
            return True
    return False


def indexed_text(db, chunk):
    from .chunking import index_text

    doc = db.get(Document, chunk.document_id)
    if not doc:
        return chunk.text
    subject = db.get(Subject, doc.subject_id) if doc.subject_id else None
    return index_text(chunk, doc.title, subject.name if subject else "")


def _fts(db, chunk):
    db.execute(text("INSERT INTO chunk_fts(text,heading,locator,chunk_id,document_id) "
                    "VALUES (:text,:heading,:locator,:chunk_id,:document_id)"),
               dict(text=indexed_text(db, chunk), heading=chunk.heading, locator=chunk.locator,
                    chunk_id=chunk.id, document_id=chunk.document_id))


def _conflict():
    raise HTTPException(409, "资料或建议已变化，无法安全应用或回滚；请重新扫描")


def apply_item(db, item, document):
    before, after = item.before, dict(item.after)
    if item.kind == "title_normalize":
        if document.title != before.get("title"):
            _conflict()
        document.title = after["title"]
    elif item.kind == "ocr_fix":
        chunk = db.scalar(select(Chunk).where(
            Chunk.id == before.get("chunk_id"), Chunk.user_id == item.user_id,
            Chunk.document_id == document.id, active_chunk()))
        if chunk is None or chunk.text != before.get("text"):
            _conflict()
        new = Chunk(id=new_id(), user_id=chunk.user_id, document_id=chunk.document_id,
                    **{key: getattr(chunk, key) for key in CHUNK_FIELDS
                       if key not in {"id", "text"}}, text=after["text"], embedding=None)
        db.add(new)
        db.add(CurationRetiredChunk(chunk_id=chunk.id))
        db.flush()
        db.execute(text("DELETE FROM chunk_fts WHERE chunk_id=:id"), {"id": chunk.id})
        _fts(db, new)
        after["chunk_id"] = new.id
        item.after = after
        document.char_count += len(new.text) - len(chunk.text)
    elif item.kind == "duplicate":
        other = db.scalar(select(Document).where(
            Document.id == after.get("document_id"), Document.user_id == item.user_id))
        if other is None:
            _conflict()
        # The durable accepted/applied item IS the relation; never merge documents.
    elif item.kind == "misfile":
        if (document.subject_id != before.get("subject_id")
                or document.chapter_id != before.get("chapter_id")):
            _conflict()
        subject = db.scalar(select(Subject).where(
            Subject.id == after.get("subject_id"), Subject.user_id == item.user_id))
        if subject is None:
            _conflict()
        document.subject_id, document.chapter_id = subject.id, None
    elif item.kind == "knowledge_map":
        if document.subject_id is None:
            raise HTTPException(409, "请先选择学科后再确认知识点归属")
        name = after.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 80:
            _conflict()
        point = db.scalar(select(KnowledgePoint).where(
            KnowledgePoint.user_id == item.user_id, KnowledgePoint.subject_id == document.subject_id,
            KnowledgePoint.name == name))
        if point is None:
            point = KnowledgePoint(user_id=item.user_id, subject_id=document.subject_id, name=name,
                                   summary="来源资料候选，用户已确认", detail="\n".join(
                                       ref.get("quote", "") for ref in item.evidence))
            db.add(point)
            db.flush()
        if db.scalar(select(KnowledgePointDocument.id).where(
                KnowledgePointDocument.knowledge_point_id == point.id,
                KnowledgePointDocument.document_id == document.id)) is None:
            db.add(KnowledgePointDocument(knowledge_point_id=point.id, document_id=document.id))
        item.after = {**after, "knowledge_point_id": point.id}
    else:
        # Review-only formula/page/structure observations have no safe executable edit.
        raise HTTPException(409, "该建议需人工编辑原文后重新扫描，不能直接自动执行")


# 核对结论的书面理由：只做标记、不生成子文档，用户与审计都能看懂为什么。
REVIEW_NOTES = {
    "split": "已核对；该建议没有可拆分的边界与子文档正文，未生成子文档，"
             "如确需拆分请编辑原文后重新扫描。",
    "other": "已核对；该项只是待人工核对的提示（公式/页码/OCR 存疑），未改写原文。",
}


def acknowledge_review(item):
    """Accept a review-only suggestion as a durable mark without touching the document.

    ``split`` / ``other`` carry no boundaries or replacement text, so materialising a
    child document would invent structure. The acknowledged mark (with an explicit
    written reason) is the auditable decision: the item leaves the pending queue,
    rollback only clears ``rolled_back_at``.
    """
    item.after = {**(item.after or {}), "acknowledged": True,
                  "acknowledged_at": now().isoformat(),
                  "note": REVIEW_NOTES.get(item.kind, "已核对；未改写原文。")}


def undo_item(db, item, document):
    if item.kind == "title_normalize":
        if document.title != item.after["title"]:
            _conflict()
        document.title = item.before["title"]
    elif item.kind == "ocr_fix":
        current = db.scalar(select(Chunk).where(
            Chunk.id == item.after.get("chunk_id"), Chunk.user_id == item.user_id,
            Chunk.document_id == document.id, active_chunk()))
        previous = db.scalar(select(Chunk).where(
            Chunk.id == item.before.get("chunk_id"), Chunk.user_id == item.user_id,
            Chunk.document_id == document.id))
        if (current is None or previous is None or current.text != item.after["text"]
                or previous.text != item.before["text"]):
            _conflict()
        db.add(CurationRetiredChunk(chunk_id=current.id))
        db.execute(delete(CurationRetiredChunk).where(CurationRetiredChunk.chunk_id == previous.id))
        db.execute(text("DELETE FROM chunk_fts WHERE chunk_id=:id"), {"id": current.id})
        _fts(db, previous)
        document.char_count += len(previous.text) - len(current.text)
    elif item.kind == "misfile":
        target_subject = item.before.get("subject_id")
        target_chapter = item.before.get("chapter_id")
        # Already restored by the user: keep the rollback idempotent instead of failing.
        if (document.subject_id, document.chapter_id) == (target_subject, target_chapter):
            return
        if (document.subject_id != item.after.get("subject_id")
                or document.chapter_id != item.after.get("chapter_id")):
            _conflict()
        if target_subject is not None and db.scalar(select(Subject.id).where(
                Subject.id == target_subject, Subject.user_id == item.user_id)) is None:
            _conflict()
        if target_chapter is not None and db.scalar(select(Chapter.id).where(
                Chapter.id == target_chapter, Chapter.user_id == item.user_id)) is None:
            _conflict()
        document.subject_id, document.chapter_id = target_subject, target_chapter
    elif item.kind == "knowledge_map":
        point_id = item.after.get("knowledge_point_id")
        link = None if point_id is None else db.scalar(select(KnowledgePointDocument).where(
            KnowledgePointDocument.knowledge_point_id == point_id,
            KnowledgePointDocument.document_id == document.id))
        if link is None:
            # The link is already gone; the accepted suggestion is effectively undone.
            # The candidate knowledge point itself is retained, never silently deleted.
            return
        db.delete(link)
    elif item.kind not in ("duplicate", *REVIEW_KINDS):
        # duplicate = relation only; review marks = acknowledgement only. Neither
        # wrote document data, so rollback just releases the item.
        _conflict()
