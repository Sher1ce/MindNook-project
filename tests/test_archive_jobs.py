from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app import db
from app.config import get_settings
from app.llm import FakeLLM
from app.models import ArchiveJob, Document, now
from app.services.materials import archive
from test_archive import material as material
from test_archive import start
from test_archive import subject as subject


@pytest.mark.parametrize("state", ["queued", "running"])
def test_duplicate_active_job(client, subject, material, monkeypatch, state):
    def hold(job_id):
        with db.SessionLocal() as session:
            job = session.get(ArchiveJob, job_id)
            job.status = state
            if state == "running":
                job.lease_token = "live"
                job.lease_expires_at = now() + timedelta(seconds=120)
            session.commit()

    monkeypatch.setattr(archive, "run_job", hold)
    job = start(client, subject)
    assert job["status"] == state
    response = client.post(f"/api/subjects/{subject['id']}/archive")
    assert response.status_code == 409 and response.json()["detail"] == archive.CONFLICT
    assert client.get(f"/api/archive/jobs/{job['id']}/markdown").status_code == 409


def test_list_order_limit_and_user_isolation(client, subject, material, db_session, monkeypatch):
    job = start(client, subject)
    moment = now()
    for index in range(25):
        db_session.add(ArchiveJob(user_id="local", subject_id=subject["id"], status="failed",
                                  stage=str(index), created_at=moment + timedelta(seconds=index)))
    db_session.commit()
    rows = client.get(f"/api/subjects/{subject['id']}/archives").json()
    assert len(rows) == 20 and [row["stage"] for row in rows] == [str(i) for i in range(24, 4, -1)]
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    for method, path in (
        ("post", f"/api/subjects/{subject['id']}/archive"),
        ("get", f"/api/subjects/{subject['id']}/archives"),
        ("get", f"/api/archive/jobs/{job['id']}"),
        ("get", f"/api/archive/jobs/{job['id']}/markdown"),
        ("delete", f"/api/archive/jobs/{job['id']}"),
    ):
        assert getattr(client, method)(path).status_code == 404


def test_missing_job_endpoints(client):
    assert client.get("/api/archive/jobs/missing").status_code == 404
    assert client.get("/api/archive/jobs/missing/markdown").status_code == 404
    assert client.delete("/api/archive/jobs/missing").status_code == 404
    assert client.get("/api/subjects/missing/archives").status_code == 404


@pytest.mark.parametrize("delete_subject", [False, True])
def test_delete_during_llm_cancels_without_orphan_document(client, subject, material,
                                                         monkeypatch, db_session, delete_subject):
    class Deleting(FakeLLM):
        def chat(self, messages, **kwargs):
            if delete_subject:
                assert client.delete(f"/api/subjects/{subject['id']}").status_code == 200
            else:
                with db.SessionLocal() as reader:
                    job_id = reader.scalar(select(ArchiveJob.id))
                assert client.delete(f"/api/archive/jobs/{job_id}").status_code == 200
            return super().chat(messages, **kwargs)

    monkeypatch.setattr(archive, "get_llm", lambda: Deleting())
    response = client.post(f"/api/subjects/{subject['id']}/archive")
    assert response.status_code == 202
    assert client.get(f"/api/archive/jobs/{response.json()['id']}").status_code == 404
    assert db_session.scalar(select(func.count()).select_from(Document)) == 1


def test_duplicate_worker_and_missing_job_are_harmless(client, subject, material, db_session, monkeypatch):
    job = start(client, subject)
    monkeypatch.setattr(archive, "get_llm", lambda: pytest.fail("completed job must not call LLM"))
    archive.run_job(job["id"])
    archive.run_job("missing")
    assert db_session.scalar(select(func.count()).select_from(Document)) == 2


def test_concurrent_create_only_one_active_job(client, subject, material):
    barrier = Barrier(2)

    def create():
        with db.SessionLocal() as session:
            barrier.wait(timeout=10)
            try:
                return archive.create_job(session, "local", subject["id"], 40).status
            except HTTPException as exc:
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: create(), range(2)))
    assert sorted(results, key=str) == [409, "queued"]


@pytest.mark.parametrize("expiry", [None, -1])
def test_post_reclaims_abandoned_running_without_restart(client, subject, material, db_session, expiry):
    abandoned = ArchiveJob(subject_id=subject["id"], status="running", lease_token="old",
                           lease_expires_at=None if expiry is None else now() + timedelta(seconds=expiry))
    db_session.add(abandoned)
    db_session.commit()
    response = client.post(f"/api/subjects/{subject['id']}/archive")
    assert response.status_code == 202, response.text
    db_session.refresh(abandoned)
    assert abandoned.status == "failed" and abandoned.lease_token is None
    assert abandoned.input_snapshot is None and "重新归档" in abandoned.error
    assert client.get(f"/api/archive/jobs/{response.json()['id']}").json()["status"] == "ready"


def test_expired_worker_releases_lock_before_direct_post_retry(client, subject, material, db_session, monkeypatch):
    class Expiring(FakeLLM):
        def chat(self, messages, **kwargs):
            with db.SessionLocal() as writer:
                running = writer.scalar(select(ArchiveJob).where(ArchiveJob.status == "running"))
                running.lease_expires_at = now() - timedelta(seconds=1)
                writer.commit()
            return super().chat(messages, **kwargs)

    monkeypatch.setattr(archive, "get_llm", lambda: Expiring())
    response = client.post(f"/api/subjects/{subject['id']}/archive")
    abandoned = db_session.get(ArchiveJob, response.json()["id"])
    assert abandoned.status == "failed" and abandoned.lease_token is None
    assert db_session.scalar(select(func.count()).select_from(Document).where(Document.source_type == "archive")) == 0
    monkeypatch.setattr(archive, "get_llm", lambda: FakeLLM())
    retried = client.post(f"/api/subjects/{subject['id']}/archive")
    assert retried.status_code == 202
    assert client.get(f"/api/archive/jobs/{retried.json()['id']}").json()["status"] == "ready"


def test_online_recovery_preserves_renewed_lease_and_rejects_old_token(client, subject, material, db_session):
    job = ArchiveJob(subject_id=subject["id"], status="running", lease_token="live",
                     lease_expires_at=now() + timedelta(seconds=1))
    db_session.add(job)
    db_session.commit()
    assert archive.heartbeat(job.id, "live")
    assert not archive.heartbeat(job.id, "old")
    response = client.post(f"/api/subjects/{subject['id']}/archive")
    assert response.status_code == 409
    detail = client.get(f"/api/archive/jobs/{job.id}").json()
    assert detail["status"] == "running"
    db_session.refresh(job)
    assert job.lease_token == "live" and job.lease_expires_at > now() + timedelta(seconds=100)


def test_get_reclaims_expired_job_without_creating_another(client, subject, material, db_session):
    job = ArchiveJob(subject_id=subject["id"], status="running", lease_token="old",
                     lease_expires_at=now() - timedelta(seconds=1))
    db_session.add(job)
    db_session.commit()
    assert client.get(f"/api/archive/jobs/{job.id}").json()["status"] == "failed"
    assert client.get("/api/archive/jobs").json()["items"][0]["status"] == "failed"
    assert not archive.heartbeat(job.id, "old")


def test_cancelled_worker_cannot_reclaim_replacement_token(client, subject, material, db_session, monkeypatch):
    class Replaced(FakeLLM):
        def chat(self, messages, **kwargs):
            with db.SessionLocal() as writer:
                running = writer.scalar(select(ArchiveJob).where(ArchiveJob.status == "running"))
                running.lease_token = "replacement"
                running.lease_expires_at = now() + timedelta(seconds=120)
                writer.commit()
            return super().chat(messages, **kwargs)

    monkeypatch.setattr(archive, "get_llm", lambda: Replaced())
    response = client.post(f"/api/subjects/{subject['id']}/archive")
    job = db_session.get(ArchiveJob, response.json()["id"])
    assert job.status == "running" and job.lease_token == "replacement"
    assert db_session.scalar(select(func.count()).select_from(Document).where(Document.source_type == "archive")) == 0


def test_archive_timeout_stops_heartbeats_and_fences_late_model(client, subject, material, db_session, monkeypatch):
    started, release, finished = Event(), Event(), Event()

    class Stuck(FakeLLM):
        def chat(self, messages, **kwargs):
            started.set()
            release.wait(timeout=5)
            try:
                return super().chat(messages, **kwargs)
            finally:
                finished.set()

    monkeypatch.setattr(archive, "get_llm", lambda: Stuck())
    monkeypatch.setattr(archive, "JOB_TIMEOUT_SECONDS", 0.1)
    monkeypatch.setattr(archive, "HEARTBEAT_SECONDS", 0.01)
    try:
        response = client.post(f"/api/subjects/{subject['id']}/archive")
        job = db_session.get(ArchiveJob, response.json()["id"])
        assert started.is_set() and job.status == "failed" and "超时" in job.error
        assert job.lease_token is None and job.lease_expires_at is None
        heartbeat = job.heartbeat_at
    finally:
        release.set()
        assert finished.wait(timeout=5)
    db_session.refresh(job)
    assert job.status == "failed" and job.heartbeat_at == heartbeat
    assert db_session.scalar(select(func.count()).select_from(Document).where(Document.source_type == "archive")) == 0
    monkeypatch.setattr(archive, "get_llm", lambda: FakeLLM())
    monkeypatch.setattr(archive, "JOB_TIMEOUT_SECONDS", 600)
    retry = client.post(f"/api/subjects/{subject['id']}/archive")
    assert retry.status_code == 202
    assert client.get(f"/api/archive/jobs/{retry.json()['id']}").json()["status"] == "ready"


def test_archive_heartbeat_retries_transient_failure(client, subject, material, db_session, monkeypatch):
    renewed = Event()
    original = archive.heartbeat
    calls = []

    def flaky(identifier, token):
        calls.append(identifier)
        if len(calls) == 1:
            raise OSError("temporary heartbeat failure")
        changed = original(identifier, token)
        if changed:
            renewed.set()
        return changed

    class Waiting(FakeLLM):
        def chat(self, messages, **kwargs):
            assert renewed.wait(timeout=5)
            return super().chat(messages, **kwargs)

    monkeypatch.setattr(archive, "heartbeat", flaky)
    monkeypatch.setattr(archive, "HEARTBEAT_SECONDS", 0.02)
    monkeypatch.setattr(archive, "get_llm", lambda: Waiting())
    response = client.post(f"/api/subjects/{subject['id']}/archive")
    job = db_session.get(ArchiveJob, response.json()["id"])
    assert len(calls) >= 2 and job.status == "ready" and job.lease_token is None
