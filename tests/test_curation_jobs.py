"""资域：持久任务的租约、并发、事务与历史版本。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from sqlalchemy import func, select, text

from app import db
from app.models.curation_models import CurationItem, CurationJob, DocumentVersion, active_chunk
from app.models import Chunk, Document, now
from app.services.materials import curation
from test_curation import BASE, NETWORK, content, rows


def queued(client, *, title="  网络   笔记  ", body=NETWORK):
    with db.SessionLocal() as session:
        session.info["curation_suppress"] = True
        document = Document(title=title, source_type="text", status="ready", char_count=len(body))
        session.add(document)
        session.flush()
        chunk = Chunk(document_id=document.id, ordinal=1, text=body, locator="p.1")
        session.add(chunk)
        session.flush()
        session.execute(text("INSERT INTO chunk_fts(text,heading,locator,chunk_id,document_id) "
                             "VALUES (:text,'',:locator,:chunk_id,:document_id)"),
                        {"text": body, "locator": chunk.locator, "chunk_id": chunk.id, "document_id": document.id})
        session.commit()
        job = curation.create_job(session, "local", document.id)
        return document.id, job.id, chunk.id


def test_duplicate_workers_claim_one_job_and_produce_one_atomic_effect(client):
    document_id, job_id, old_chunk_id = queued(client)
    with ThreadPoolExecutor(max_workers=2) as workers:
        list(workers.map(curation.run_job, [job_id, job_id]))
    with db.SessionLocal() as session:
        job = session.get(CurationJob, job_id)
        assert job.status == "done" and job.finished_at
        items = session.scalars(select(CurationItem).where(CurationItem.job_id == job_id)).all()
        assert sum(i.kind == "title_normalize" for i in items) == 1
        assert sum(i.kind == "ocr_fix" for i in items) == 1
        assert session.get(Chunk, old_chunk_id).text == NETWORK
        current = session.scalars(select(Chunk).where(Chunk.document_id == document_id, active_chunk())).all()
        assert len(current) == 1 and "TCP/IP" in current[0].text


def test_expired_lease_requeues_and_recovers_without_duplicate_items(client):
    document_id, job_id, _ = queued(client)
    with db.SessionLocal() as session:
        job = session.get(CurationJob, job_id)
        job.status, job.lease_token = "running", "abandoned-worker"
        job.lease_expires_at = now() - timedelta(seconds=1)
        session.commit()
    assert job_id in curation.recover_jobs()
    assert curation.heartbeat(job_id, "abandoned-worker") is False
    curation.run_job(job_id)
    curation.run_job(job_id)
    jobs = rows(client, "jobs", document_id=document_id)
    assert len(jobs) == 1 and jobs[0]["status"] == "done"
    assert len(rows(client, "items", document_id=document_id)) == 2


def test_recovery_does_not_steal_a_live_lease(client):
    _, job_id, _ = queued(client)
    with db.SessionLocal() as session:
        job = session.get(CurationJob, job_id)
        job.status, job.lease_token = "running", "active-worker"
        job.lease_expires_at = now() + timedelta(seconds=90)
        session.commit()
    assert job_id not in curation.recover_jobs()
    assert curation.heartbeat(job_id, "wrong-worker") is False
    assert curation.heartbeat(job_id, "active-worker") is True


def test_change_during_analysis_fails_without_overwriting_user_content(client, monkeypatch):
    document_id, job_id, _ = queued(client)
    original = curation.rules.analyze

    def concurrently_edited(session, frozen):
        proposed = original(session, frozen)
        with db.SessionLocal() as writer:
            writer.get(Document, document_id).title = "分析期间用户编辑"
            writer.commit()
        return proposed

    monkeypatch.setattr(curation.rules, "analyze", concurrently_edited)
    curation.run_job(job_id)
    job = rows(client, "jobs", document_id=document_id)[0]
    assert job["status"] == "failed" and job["error"]
    assert rows(client, "items", document_id=document_id) == []
    assert content(client, document_id)["text"] == NETWORK
    assert content(client, document_id)["title"] == "分析期间用户编辑"


def test_failed_second_automatic_edit_rolls_back_first_and_keeps_input_snapshot(client, monkeypatch, caplog):
    document_id, job_id, chunk_id = queued(client)
    original = curation.changes.apply_item

    def fail_ocr(session, item, document):
        if item.kind == "ocr_fix":
            raise RuntimeError("模拟第二个修改失败")
        return original(session, item, document)

    monkeypatch.setattr(curation.changes, "apply_item", fail_ocr)
    curation.run_job(job_id)
    assert "curation_job_failed" in caplog.text
    assert "模拟第二个修改失败" not in caplog.text
    with db.SessionLocal() as session:
        assert session.get(CurationJob, job_id).status == "failed"
        assert session.get(Document, document_id).title == "  网络   笔记  "
        assert session.get(Chunk, chunk_id).text == NETWORK
        assert session.scalar(select(func.count()).select_from(CurationItem)) == 0
        version = session.scalar(select(DocumentVersion).where(DocumentVersion.job_id == job_id))
        assert version and version.snapshot["chunks"][0]["id"] == chunk_id
        assert version.snapshot["chunks"][0]["text"] == NETWORK
        assert session.execute(text("SELECT chunk_id,text FROM chunk_fts WHERE document_id=:id"),
                               {"id": document_id}).one() == (chunk_id, NETWORK)


def test_snapshot_failure_prevents_manual_job_creation(client, monkeypatch):
    document_id, job_id, _ = queued(client)
    curation.run_job(job_id)
    with db.SessionLocal() as session:
        before = session.scalar(select(func.count()).select_from(CurationJob))

    def fail(*args, **kwargs):
        raise RuntimeError("模拟版本快照写入失败")

    monkeypatch.setattr(curation.changes, "save_version", fail)
    with pytest.raises(RuntimeError, match="快照"):
        client.post(f"{BASE}/scan/{document_id}")
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(CurationJob)) == before


def test_rollback_conflict_leaves_all_automatic_changes_atomic(client):
    document_id, job_id, chunk_id = queued(client)
    curation.run_job(job_id)
    before_text = content(client, document_id)["text"]
    with db.SessionLocal() as session:
        session.get(Document, document_id).title = "用户修改标题"
        session.commit()
    response = client.post(f"{BASE}/jobs/{job_id}/rollback")
    assert response.status_code == 409, response.text
    assert content(client, document_id)["text"] == before_text
    with db.SessionLocal() as session:
        assert session.get(CurationJob, job_id).rolled_back_at is None
        assert session.get(Chunk, chunk_id).text == NETWORK
        assert all(i.rolled_back_at is None for i in session.scalars(select(CurationItem)))


def test_public_job_response_does_not_expose_internal_snapshot_or_lease(client):
    document_id, job_id, _ = queued(client)
    job = rows(client, "jobs", document_id=document_id)[0]
    assert job["id"] == job_id
    assert "input_snapshot" not in job and "lease_token" not in job and "auto_key" not in job
