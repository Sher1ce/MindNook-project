"""index_document replace 模式（Q11 根因修复）：重复索引不增行、旧行清除、FTS 一致。"""

from sqlalchemy import func, select, text

from app.models import Chunk, Document
from app.services.materials import documents
from app.services.materials.parsing import ParsedPage


def make_document(client, db_session):
    response = client.post("/api/documents/text", json={
        "title": "替换测试", "text": "原始正文内容，含脏标记🐍。" * 60})
    assert response.status_code == 200, response.text
    return db_session.get(Document, response.json()["id"])


def chunk_total(db_session, document_id):
    return db_session.scalar(select(func.count()).select_from(Chunk).where(
        Chunk.document_id == document_id))


def duplicate_groups(db_session, document_id):
    return db_session.scalar(text(
        "SELECT COUNT(*) FROM (SELECT document_id, ordinal FROM chunks "
        "WHERE document_id=:id GROUP BY document_id, ordinal HAVING COUNT(*) > 1)"
    ).bindparams(id=document_id))


def test_replace_index_twice_does_not_grow_rows(client, db_session):
    document = make_document(client, db_session)
    prepared = documents.prepare_index([ParsedPage(
        "清洗后正文，含 ε 与 ∑，公式保留。" * 60, "第1页")])
    documents.index_document(db_session, document, commit=True, prepared=prepared,
                             replace=True)
    first = chunk_total(db_session, document.id)
    assert first == len(prepared.pieces)
    documents.index_document(db_session, db_session.get(Document, document.id),
                             commit=True, prepared=prepared, replace=True)
    second = chunk_total(db_session, document.id)
    assert second == first == len(prepared.pieces)
    assert duplicate_groups(db_session, document.id) == 0
    texts = [chunk.text for chunk in db_session.scalars(
        select(Chunk).where(Chunk.document_id == document.id))]
    assert all("🐍" not in text and "原始正文" not in text for text in texts)
    assert any("ε" in text and "∑" in text for text in texts)
    fts = db_session.scalar(text(
        "SELECT COUNT(*) FROM chunk_fts WHERE document_id=:id").bindparams(
        id=document.id))
    assert fts == first
    assert db_session.scalar(select(func.count()).select_from(Chunk).where(
        Chunk.document_id == document.id)) == first


def test_replace_clears_previously_retired_rows(client, db_session):
    from app.models.curation_models import CurationRetiredChunk
    document = make_document(client, db_session)
    old_ids = list(db_session.scalars(select(Chunk.id).where(
        Chunk.document_id == document.id)))
    assert old_ids
    for chunk_id in old_ids:
        db_session.add(CurationRetiredChunk(chunk_id=chunk_id))
    db_session.commit()
    prepared = documents.prepare_index([ParsedPage("新正文。" * 80, "第1页")])
    documents.index_document(db_session, document, commit=True, prepared=prepared,
                             replace=True)
    db_session.expire_all()
    assert old_ids[0] not in set(db_session.scalars(select(Chunk.id)))
    assert chunk_total(db_session, document.id) == len(prepared.pieces)
    assert duplicate_groups(db_session, document.id) == 0
