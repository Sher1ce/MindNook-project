"""Q11 chunk 去重脚本：dry-run 只读、保留最新、FTS 同步、幂等。"""

import importlib.util
import json
import sys
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, select, text

from app import db as app_db
from app.config import ROOT_DIR
from app.models.curation_models import CurationRetiredChunk
from app.models import Chunk, Document, now

SCRIPT = ROOT_DIR / "scripts" / "tools" / "dedupe_chunks.py"


def load_module():
    spec = importlib.util.spec_from_file_location("dedupe_chunks", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def make_document(db_session, title="重复资料"):
    document = Document(user_id="local", title=title, source_type="text", status="ready")
    db_session.add(document)
    db_session.commit()
    return document


def add_chunk(db_session, document, ordinal, body, *, created_at, locator="第1页#1",
              chunk_id=None):
    chunk = Chunk(id=chunk_id, user_id="local", document_id=document.id,
                  ordinal=ordinal, text=body, locator=locator)
    chunk.created_at = created_at
    db_session.add(chunk)
    db_session.flush()
    db_session.execute(text(
        "INSERT INTO chunk_fts(text, heading, locator, chunk_id, document_id) "
        "VALUES (:text, NULL, :locator, :chunk_id, :document_id)"),
        {"text": body, "locator": locator, "chunk_id": chunk.id,
         "document_id": document.id})
    db_session.commit()
    return chunk


def chunk_count(db_session, document_id):
    return db_session.scalar(select(func.count()).select_from(Chunk).where(
        Chunk.document_id == document_id))


def fts_rows(db_session, document_id):
    return list(db_session.scalars(text(
        "SELECT text FROM chunk_fts WHERE document_id=:id").bindparams(
        id=document_id)))


def seed_duplicate(db_session):
    document = make_document(db_session)
    old = add_chunk(db_session, document, 1, "旧脏文本🐍", created_at=now() - timedelta(hours=2))
    new = add_chunk(db_session, document, 1, "新净化文本 ε", created_at=now())
    db_session.add(CurationRetiredChunk(chunk_id=old.id))
    db_session.commit()
    return document, old, new


def test_dry_run_reports_without_writes(client, db_session):
    module = load_module()
    document, old, new = seed_duplicate(db_session)
    report = module.dedupe(app_db.engine, apply=False)
    assert report["apply"] is False
    assert report["total_before"] == 2 and report["distinct_before"] == 1
    assert report["duplicate_groups"] == 1 and report["to_delete"] == 1
    assert report["deleted"] == 0
    assert report["total_after"] == 1 and report["unique_after"] is True
    entry = report["documents"][0]
    assert entry["document_id"] == document.id
    assert (entry["before"], entry["after"], entry["deleted"]) == (2, 1, 1)
    db_session.expire_all()
    assert chunk_count(db_session, document.id) == 2
    assert len(fts_rows(db_session, document.id)) == 2


def test_apply_keeps_newest_and_syncs_fts(client, db_session):
    module = load_module()
    document, old, new = seed_duplicate(db_session)
    old_id, new_id = old.id, new.id
    report = module.dedupe(app_db.engine, apply=True)
    assert report["deleted"] == 1 and report["failures"] == []
    assert report["total_after"] == report["distinct_after"] == 1
    assert report["unique_after"] is True
    db_session.expire_all()
    chunks = list(db_session.scalars(select(Chunk).where(
        Chunk.document_id == document.id)))
    assert [chunk.id for chunk in chunks] == [new_id]
    assert chunks[0].text == "新净化文本 ε"
    assert fts_rows(db_session, document.id) == ["新净化文本 ε"]
    assert db_session.scalar(select(CurationRetiredChunk.chunk_id).where(
        CurationRetiredChunk.chunk_id == old_id)) is None


def test_same_created_at_keeps_larger_id(client, db_session):
    module = load_module()
    document = make_document(db_session)
    stamp = now() - timedelta(hours=1)
    add_chunk(db_session, document, 1, "较小 id", created_at=stamp, chunk_id="aaa")
    add_chunk(db_session, document, 1, "较大 id", created_at=stamp, chunk_id="bbb")
    module.dedupe(app_db.engine, apply=True)
    db_session.expire_all()
    assert [chunk.id for chunk in db_session.scalars(select(Chunk).where(
        Chunk.document_id == document.id))] == ["bbb"]


def test_apply_is_idempotent(client, db_session):
    module = load_module()
    seed_duplicate(db_session)
    first = module.dedupe(app_db.engine, apply=True)
    assert first["deleted"] == 1
    second = module.dedupe(app_db.engine, apply=True)
    assert second["duplicate_groups"] == 0 and second["to_delete"] == 0
    assert second["deleted"] == 0 and second["unique_after"] is True
    assert second["total_after"] == first["total_after"]


def test_cli_dry_run_is_read_only_and_exit_zero(client, db_session, capsys):
    module = load_module()
    document, old, new = seed_duplicate(db_session)
    url = "sqlite:///" + Path(app_db.engine.url.database).as_posix()
    assert module.main(["--database-url", url, "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["apply"] is False and report["to_delete"] == 1
    db_session.expire_all()
    assert chunk_count(db_session, document.id) == 2
    module.dedupe(app_db.engine, apply=True)
    assert module.main(["--database-url", url, "--json"]) == 0
    clean = json.loads(capsys.readouterr().out)
    assert clean["duplicate_groups"] == 0 and clean["deleted"] == 0
