"""Q11 老 chunk 按清洗层重索引：差异、幂等、失败隔离、FTS 与 dry-run。"""

import importlib.util
import json
import sys
from pathlib import Path

from sqlalchemy import func, select, text

from app import db
from app.config import ROOT_DIR
from app.models.curation_models import CurationItem, CurationJob, DocumentVersion
from app.models import Chunk, Document, Subject
from app.services.materials.retrieval import retrieve

SCRIPT = ROOT_DIR / "scripts" / "tools" / "reindex_clean_chunks.py"


def load_module():
    spec = importlib.util.spec_from_file_location("reindex_clean_chunks", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclass 需要模块可回查（字符串注解）
    spec.loader.exec_module(module)
    return module


def make_legacy_document(db_session, *, title="老资料", subject_id=None,
                         raw=None, clean=None, ordinal=1, locator="第1页#1"):
    raw = raw or ("🐍 应力集中是局部应力增大的现象。✅ "
                  "弹性材料遵循胡克定律。" * 40)
    clean = clean or raw.replace("🐍 ", "").replace("✅ ", "").replace("✅", "")
    document = Document(
        user_id="local", subject_id=subject_id, title=title, source_type="text",
        status="ready", content_clean=clean, char_count=len(raw),
        clean_stats={"chars_before": len(raw), "chars_after": len(clean),
                     "removed_emoji": 2, "removed_decor": 0, "removed_headers": 0,
                     "unknown_glyphs": 0, "unknown_positions": []},
    )
    db_session.add(document)
    db_session.flush()
    chunk = Chunk(user_id="local", document_id=document.id, ordinal=ordinal,
                  text=raw, heading=None, locator=locator)
    db_session.add(chunk)
    db_session.flush()
    db_session.execute(text(
        "INSERT INTO chunk_fts(text, heading, locator, chunk_id, document_id) "
        "VALUES (:text, NULL, :locator, :chunk_id, :document_id)"),
        {"text": raw, "locator": locator, "chunk_id": chunk.id,
         "document_id": document.id})
    db_session.commit()
    return document, chunk


def active_chunks(db_session, document_id):
    from app.models.curation_models import active_chunk
    return list(db_session.scalars(select(Chunk).where(
        Chunk.document_id == document_id, active_chunk()).order_by(Chunk.ordinal)))


def fts_texts(db_session, document_id):
    return list(db_session.scalars(text(
        "SELECT text FROM chunk_fts WHERE document_id=:id").bindparams(id=document_id)))


def test_apply_rebuilds_chunks_from_clean_text_and_keeps_metadata(client, db_session):
    module = load_module()
    subject = Subject(user_id="local", name="材料力学")
    db_session.add(subject)
    db_session.commit()
    document, legacy = make_legacy_document(db_session, title="脏资料",
                                            subject_id=subject.id)
    legacy_id = legacy.id
    metadata = (document.id, document.title, document.subject_id,
                document.source_type, document.content_clean,
                dict(document.clean_stats), document.char_count)

    report = module.reindex(db.engine, apply=True)
    assert report["apply"] is True and report["scanned"] == 1
    assert report["changed"] == 1 and report["failed"] == 0
    assert report["chunks_before"] == 1 and report["chunks_after"] > 1

    db_session.expire_all()
    stored = db_session.get(Document, document.id)
    assert (stored.id, stored.title, stored.subject_id, stored.source_type,
            stored.content_clean, stored.clean_stats, stored.char_count) == metadata
    chunks = active_chunks(db_session, document.id)
    assert len(chunks) == report["chunks_after"] and chunks
    assert all("🐍" not in chunk.text and "✅" not in chunk.text for chunk in chunks)
    assert "应力集中" in "".join(chunk.text for chunk in chunks)
    assert all(chunk.locator and chunk.locator.startswith("清洗层") for chunk in chunks)

    # 硬替换：旧 chunk 行整体删除（不再保留退休行），旧 FTS 行同步删除。
    retired = db_session.scalar(text(
        "SELECT COUNT(*) FROM curation_retired_chunks WHERE chunk_id=:id"
    ).bindparams(id=legacy_id))
    assert retired == 0
    assert db_session.scalar(text(
        "SELECT COUNT(*) FROM chunk_fts WHERE chunk_id=:id"
    ).bindparams(id=legacy_id)) == 0
    texts = list(db_session.scalars(text(
        "SELECT text FROM chunk_fts WHERE document_id=:id").bindparams(
        id=document.id)))
    assert len(texts) == len(chunks) and all("🐍" not in value for value in texts)

    db_session.expire_all()
    hits = retrieve(db_session, "应力集中")
    assert hits and hits[0].chunk.document_id == document.id
    assert "🐍" not in hits[0].chunk.text


def test_dry_run_is_read_only_and_prints_samples(client, db_session, capsys):
    module = load_module()
    document, legacy = make_legacy_document(db_session)
    versions_before = db_session.scalar(
        select(func.count()).select_from(DocumentVersion))
    report = module.reindex(db.engine, apply=False)
    assert report["apply"] is False and report["changed"] == 1
    assert report["chunks_before"] == 1 and report["chunks_after"] > 1
    assert report["samples"] and report["samples"][0]["diff"]
    assert "🐍" in report["samples"][0]["diff"][0]["before"]
    db_session.expire_all()
    assert [chunk.id for chunk in active_chunks(db_session, document.id)] == [legacy.id]
    assert db_session.scalar(select(func.count()).select_from(DocumentVersion)) == \
        versions_before
    assert "🐍" in fts_texts(db_session, document.id)[0]

    path = db.engine.url.database
    assert module.main(["--database-url", f"sqlite:///{Path(path).as_posix()}",
                        "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["apply"] is False and payload["changed"] == 1
    assert module.main(["--database-url", f"sqlite:///{Path(path).as_posix()}"]) == 0
    assert "DRY-RUN" in capsys.readouterr().out


def test_apply_is_idempotent(client, db_session):
    module = load_module()
    document, legacy = make_legacy_document(db_session)
    first = module.reindex(db.engine, apply=True)
    assert first["changed"] == 1
    db_session.expire_all()
    chunks_after_first = active_chunks(db_session, document.id)
    total_after_first = db_session.scalar(select(func.count()).select_from(Chunk))
    assert total_after_first == len(chunks_after_first)
    assert db_session.scalar(text(
        "SELECT COUNT(*) FROM (SELECT document_id, ordinal FROM chunks "
        "WHERE document_id=:id GROUP BY document_id, ordinal HAVING COUNT(*) > 1)"
    ).bindparams(id=document.id)) == 0
    versions_after_first = db_session.scalar(
        select(func.count()).select_from(DocumentVersion))
    fts_after_first = sorted(fts_texts(db_session, document.id))

    second = module.reindex(db.engine, apply=True)
    assert second["scanned"] == 1 and second["changed"] == 0
    assert second["unchanged"] == 1 and second["failed"] == 0
    assert second["chunks_before"] == second["chunks_after"] == len(chunks_after_first)
    db_session.expire_all()
    assert [chunk.id for chunk in active_chunks(db_session, document.id)] == \
        [chunk.id for chunk in chunks_after_first]
    assert db_session.scalar(select(func.count()).select_from(Chunk)) == total_after_first
    assert db_session.scalar(select(func.count()).select_from(DocumentVersion)) == \
        versions_after_first
    assert sorted(fts_texts(db_session, document.id)) == fts_after_first


def test_failure_isolated_and_other_documents_reindexed(client, db_session, monkeypatch):
    module = load_module()
    bad, _ = make_legacy_document(db_session, title="失败资料")
    good, good_legacy = make_legacy_document(db_session, title="正常资料")
    good_legacy_id = good_legacy.id
    original = module._pieces

    def flaky(document):
        if document.id == bad.id:
            raise ValueError("模拟切片失败")
        return original(document)

    monkeypatch.setattr(module, "_pieces", flaky)
    report = module.reindex(db.engine, apply=True)
    assert report["scanned"] == 2 and report["changed"] == 1
    assert report["failed"] == 1 and report["failures"][0]["id"] == bad.id
    db_session.expire_all()
    bad_document = db_session.get(Document, bad.id)
    assert bad_document.status == "ready"  # 失败不把资料标成 failed
    assert [chunk.text for chunk in active_chunks(db_session, bad.id)] != []
    good_chunks = active_chunks(db_session, good.id)
    assert good_chunks and all("🐍" not in chunk.text for chunk in good_chunks)
    assert good_legacy_id not in {chunk.id for chunk in good_chunks}


def test_curated_corrections_document_is_skipped(client, db_session):
    module = load_module()
    document, legacy = make_legacy_document(db_session)
    job = CurationJob(user_id="local", document_id=document.id, status="done",
                      input_hash="hash", input_snapshot={"chunks": []})
    db_session.add(job)
    db_session.flush()
    db_session.add(CurationItem(
        user_id="local", job_id=job.id, document_id=document.id, kind="ocr_fix",
        risk="low", status="auto_applied", before={}, after={}))
    db_session.commit()

    report = module.reindex(db.engine, apply=True)
    assert report["changed"] == 0 and report["skipped"] == 1
    assert report["skipped_documents"][0]["reason"] == "curated_corrections"
    db_session.expire_all()
    assert [chunk.id for chunk in active_chunks(db_session, document.id)] == [legacy.id]


def test_empty_clean_documents_are_not_scanned(client, db_session):
    module = load_module()
    blank = Document(user_id="local", title="无清洗层", source_type="text",
                     status="failed", content_clean="   ")
    missing = Document(user_id="local", title="空", source_type="text", status="ready",
                       content_clean=None)
    db_session.add_all([blank, missing])
    db_session.commit()
    report = module.reindex(db.engine, apply=False)
    assert report["scanned"] == 0 and report["changed"] == 0
