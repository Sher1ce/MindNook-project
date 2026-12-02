"""资域：清洗层入库接线、详情体检字段、老数据回退与离线回填。"""

import importlib.util

from sqlalchemy import inspect, select, text

from app import db
from app.config import ROOT_DIR
from app.models import Chunk, Document

SCRIPT = ROOT_DIR / "scripts" / "tools" / "backfill_clean_text.py"


def _load_backfill():
    spec = importlib.util.spec_from_file_location("backfill_clean_text", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ingest_cleans_text_and_detail_reports_audit(client, db_session):
    raw = ("🐍 应力集中是局部应力增大的现象。😀\n"
           "★ 复习：弹性材料遵循胡克定律。★\n" + "句子保留测试，正文完整。" * 40)
    response = client.post("/api/documents/text", json={"title": "含装饰资料", "text": raw})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "ready"
    stored = db_session.get(Document, result["id"])
    assert stored.content_clean and "🐍" not in stored.content_clean
    assert "★" not in stored.content_clean
    assert "应力集中是局部应力增大的现象。" in stored.content_clean
    assert stored.clean_stats["removed_emoji"] >= 2
    assert stored.clean_stats["removed_decor"] >= 2
    chunks = db_session.scalars(select(Chunk).where(Chunk.document_id == result["id"])).all()
    assert chunks and all("🐍" not in chunk.text and "★" not in chunk.text for chunk in chunks)
    detail = client.get(f"/api/documents/{result['id']}").json()
    assert detail["has_clean"] is True
    assert detail["clean_stats"]["removed_emoji"] >= 2
    assert detail["chunk_count"] == result["chunk_count"]


def test_old_document_without_clean_text_falls_back_to_raw(client, db_session):
    response = client.post("/api/documents/text", json={
        "title": "老资料", "text": "老资料正文，需要重新切片。" * 30})
    identifier = response.json()["id"]
    db_session.execute(text(
        "UPDATE documents SET content_clean=NULL, clean_stats=NULL WHERE id=:id"), {"id": identifier})
    db_session.commit()
    detail = client.get(f"/api/documents/{identifier}").json()
    assert detail["has_clean"] is False and detail["clean_stats"] is None
    from app.services.materials.documents import clear_chunks
    clear_chunks(db_session, identifier)
    db_session.commit()
    response = client.post(f"/api/documents/{identifier}/reindex")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "ready" and payload["chunk_count"] > 0
    db_session.expire_all()
    stored = db_session.get(Document, identifier)
    assert stored.content_clean and stored.clean_stats["chars_after"] > 0


def test_backfill_dry_run_is_read_only_and_apply_fills(client, db_session):
    response = client.post("/api/documents/text", json={
        "title": "回填资料", "text": "回填资料正文，用于离线脚本校验。" * 30})
    identifier = response.json()["id"]
    db_session.execute(text(
        "UPDATE documents SET content_clean=NULL, clean_stats=NULL WHERE id=:id"), {"id": identifier})
    db_session.commit()
    module = _load_backfill()
    dry = module.backfill(db.engine, dry_run=True)
    assert dry["dry_run"] is True and dry["processed"] >= 1 and dry["updated"] == 0
    db_session.expire_all()
    assert db_session.get(Document, identifier).content_clean is None
    applied = module.backfill(db.engine, dry_run=False)
    assert applied["updated"] >= 1 and applied["failed"] == 0
    db_session.expire_all()
    stored = db_session.get(Document, identifier)
    assert stored.content_clean and stored.clean_stats["chars_after"] > 0


def test_clean_columns_added_idempotently(tmp_path):
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE documents (id VARCHAR(36) PRIMARY KEY, title TEXT)"))
    try:
        db.ensure_document_clean_columns(engine)
        db.ensure_document_clean_columns(engine)
        columns = {column["name"] for column in inspect(engine).get_columns("documents")}
        assert {"content_clean", "clean_stats"} <= columns
    finally:
        engine.dispose()
