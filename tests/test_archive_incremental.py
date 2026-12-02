import json
import math
import platform
from collections import Counter
from copy import deepcopy
from datetime import timedelta
from time import perf_counter

import pytest
from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import sessionmaker

from app import db
from app.config import get_settings
from app.llm import FakeLLM, LLMError
from app.models import ArchiveJob, Chapter, Chunk, Document, KnowledgePoint, Subject, now
from app.services.materials import archive
from app.services.platform import prompts
from test_archive import RecordingLLM, record, subject


def request_archive(client, subject, body=None):
    response = client.post(f"/api/subjects/{subject['id']}/archive", json=body)
    assert response.status_code in (200, 202), response.text
    job = client.get(f"/api/archive/jobs/{response.json()['id']}").json()
    return response, job


def add_source(session, subject, title, content="原始资料\r\n内容"):
    source_count = session.scalar(select(func.count()).select_from(Document).where(
        Document.source_type != "archive"))
    # Coarse Windows clocks can give several inserts the same timestamp. Make the
    # intended A/B/C source order explicit, independently of random UUID ordering.
    doc = Document(user_id="local", subject_id=subject["id"], title=title,
                   source_type="text", status="ready",
                   created_at=now() - timedelta(days=1) + timedelta(seconds=source_count))
    session.add(doc)
    session.flush()
    session.add(Chunk(user_id="local", document_id=doc.id, ordinal=1, text=content))
    session.commit()
    return doc.id


def saved_result(identifier):
    with db.SessionLocal() as session:
        return deepcopy(session.get(ArchiveJob, identifier).result)


def stats(job):
    return job["changed"], job["unchanged"], job["removed"]


@pytest.mark.parametrize("mutation", ["text", "title", "delete", "add", "move", "unready", "legacy"])
def test_old_archive_summary_reports_stale_on_all_reads(client, subject, baseline, db_session, mutation):
    (identifier, _, _), job, _ = baseline
    original = saved_result(job["id"])
    assert client.get(f"/api/archive/jobs/{job['id']}").json()["stale"] is False
    source = db_session.get(Document, identifier)
    if mutation == "text":
        db_session.scalar(select(Chunk).where(Chunk.document_id == identifier)).text += "更新正文"
    elif mutation == "title":
        source.title += "修订"
    elif mutation == "delete":
        client.delete(f"/api/documents/{identifier}")
    elif mutation == "add":
        add_source(db_session, subject, "新增资料")
    elif mutation == "move":
        source.subject_id = None
    elif mutation == "unready":
        source.status = "failed"
    else:
        record = db_session.get(ArchiveJob, job["id"])
        value = deepcopy(record.result)
        value.pop("source_manifest")
        record.result = value
        original = deepcopy(value)
    db_session.commit()
    path = f"/api/archive/jobs/{job['id']}"
    detail = client.get(path).json()
    assert detail["status"] == "ready" and detail["stale"] is True
    assert "重新归档" in " ".join(detail["warnings"])
    for listing in (client.get("/api/archive/jobs").json()["items"],
                    client.get(f"/api/subjects/{subject['id']}/archives").json()):
        assert next(item for item in listing if item["id"] == job["id"])["stale"] is True
    for suffix in ("", "/summary"):
        response = client.get(f"/api/documents/{job['document_id']}{suffix}").json()
        assert response["stale"] and "重新归档" in " ".join(response["warnings"])
    exported = client.get(path + "/markdown").text
    assert "stale" in exported and "重新归档" in exported and exported.endswith(original["markdown"])
    assert saved_result(job["id"]) == original


def doc_calls(llm):
    return Counter(payload["document_id"] for prompt, payload in llm.calls
                   if prompt == prompts.ARCHIVE_DOC)


@pytest.fixture
def baseline(client, subject, db_session, monkeypatch):
    identifiers = [add_source(db_session, subject, name) for name in "ABC"]
    llm = record(monkeypatch)
    response, job = request_archive(client, subject)
    assert response.status_code == 202 and job["status"] == "ready", job
    assert job["mode"] == "full" and job["fallback_reason"] == "no_baseline"
    assert stats(job) == (3, 0, 0) and doc_calls(llm) == Counter(identifiers)
    assert sum(prompt == prompts.ARCHIVE_SUBJECT for prompt, _ in llm.calls) == 1
    result = saved_result(job["id"])
    assert result["snapshot_schema_version"] == 1 and result["hash_version"] == "archive-input-v1"
    assert result["summary_version"] == "archive-summary-v1"
    assert all(item["complete"] and len(item["content_hash"]) == 64 for item in result["source_manifest"])
    with db.SessionLocal() as reader:
        assert reader.get(ArchiveJob, job["id"]).input_snapshot is None
    llm.calls.clear()
    return identifiers, job, llm


def test_change_add_remove_and_repeated_noop(client, subject, baseline, db_session, monkeypatch):
    (a, b, c), first, llm = baseline
    original = saved_result(first["id"])
    db_session.scalar(select(Chunk).where(Chunk.document_id == a)).text += "已修改"
    db_session.commit()
    assert client.delete(f"/api/documents/{c}").status_code == 200
    d = add_source(db_session, subject, "D")
    _, job = request_archive(client, subject)
    assert job["status"] == "ready" and job["mode"] == "incremental" and stats(job) == (2, 1, 1)
    assert job["base_job_id"] == first["id"] and job["archive_version_id"] == job["id"]
    assert job["document_id"] != first["document_id"]
    assert doc_calls(llm) == Counter([a, d])
    assert Counter(payload["document_id"] for prompt, payload in llm.calls
                   if prompt == prompts.ARCHIVE_BATCH) == Counter([a, d])
    merged = llm.calls[-1][1]["documents"]
    assert [item["document_id"] for item in merged] == [a, b, d]
    old_b = next(item for item in original["document_summaries"] if item["document_id"] == b)
    assert merged[1] == old_b
    result = saved_result(job["id"])
    assert {item["document_id"] for item in result["batches"]} == {a, b, d}
    assert saved_result(first["id"]) == original
    llm.calls.clear()
    monkeypatch.setattr(archive, "run_job", lambda _: pytest.fail("noop must not schedule a worker"))
    for _ in range(2):
        response, noop = request_archive(client, subject)
        assert response.status_code == 200 and noop["status"] == "ready" and noop["mode"] == "noop"
        assert stats(noop) == (0, 3, 0) and noop["archive_version_id"] == job["id"]
        assert noop["document_id"] is None and noop["progress"] == 100
        assert saved_result(noop["id"]) == result and llm.calls == []
    assert db_session.scalar(select(func.count()).select_from(Document).where(
        Document.source_type == "archive")) == 2


@pytest.mark.parametrize("removal", ["delete", "move", "unready"])
def test_removal_sync_retains_history(client, subject, baseline, db_session, removal):
    (a, b, c), first, llm = baseline
    original = saved_result(first["id"])
    if removal == "delete":
        client.delete(f"/api/documents/{c}")
    elif removal == "move":
        other = Subject(user_id="local", name="其他学科")
        db_session.add(other)
        db_session.flush()
        db_session.get(Document, c).subject_id = other.id
    else:
        db_session.get(Document, c).status = "failed"
    db_session.commit()
    _, job = request_archive(client, subject)
    assert job["status"] == "ready" and stats(job) == (0, 2, 1)
    assert doc_calls(llm) == {} and [prompt for prompt, _ in llm.calls] == [prompts.ARCHIVE_SUBJECT]
    result = saved_result(job["id"])
    assert [item["document_id"] for item in result["source_manifest"]] == [a, b]
    assert c not in json.dumps(result, ensure_ascii=False)
    assert "B（已归档）" in result["markdown"] and "C（" not in result["markdown"]
    assert saved_result(first["id"]) == original
    historical = client.get(f"/api/archive/jobs/{first['id']}/markdown").text
    assert historical.endswith(original["markdown"]) and "stale" in historical and "重新归档" in historical


def test_delete_all_empty_version_and_noop(client, subject, baseline, db_session, monkeypatch):
    identifiers, first, llm = baseline
    for identifier in identifiers:
        client.delete(f"/api/documents/{identifier}")
    monkeypatch.setattr(archive, "get_llm", lambda: pytest.fail("empty version must not initialize LLM"))
    response, job = request_archive(client, subject)
    assert response.status_code == 202 and job["status"] == "ready" and stats(job) == (0, 0, 3)
    assert job["archive_version_id"] == job["id"] and job["document_id"] != first["document_id"]
    result = saved_result(job["id"])
    for key in ("source_manifest", "document_summaries", "batches", "outline", "exam_focus", "pitfalls", "priorities"):
        assert result[key] == []
    assert result["overview"] == "暂无可用资料" and llm.calls == []
    monkeypatch.setattr(archive, "run_job", lambda _: pytest.fail("noop must not schedule work"))
    response, noop = request_archive(client, subject)
    assert response.status_code == 200 and noop["mode"] == "noop" and stats(noop) == (0, 0, 0)
    assert noop["archive_version_id"] == job["id"] and noop["document_id"] is None
    assert db_session.scalar(select(func.count()).select_from(Document)) == 2


@pytest.mark.parametrize("change", ["timestamp", "newline", "title", "text", "chunk_id"])
def test_hash_input_semantics(client, subject, baseline, db_session, change):
    (a, _, _), _, llm = baseline
    doc = db_session.get(Document, a)
    chunk = db_session.scalar(select(Chunk).where(Chunk.document_id == a))
    if change == "timestamp":
        doc.created_at -= timedelta(seconds=1)
    elif change == "newline":
        chunk.text = chunk.text.replace("\r\n", "\n")
    elif change == "chunk_id":
        chunk.id = "reindexed-id"
    elif change == "title":
        doc.title += "新标题"
    else:
        chunk.text += " "  # Whitespace is a real input change.
    db_session.commit()
    response, job = request_archive(client, subject)
    if change in ("title", "text"):
        assert response.status_code == 202 and stats(job) == (1, 2, 0)
        assert doc_calls(llm) == Counter([a])
        batch = next(payload for prompt, payload in llm.calls if prompt == prompts.ARCHIVE_BATCH)
        assert "\r" not in batch["chunks"][0]["text"]
        assert batch["title"] == doc.title
    else:
        assert response.status_code == 200 and job["mode"] == "noop" and llm.calls == []


@pytest.mark.parametrize("change", ["name", "knowledge", "chapter", "subject_prompt"])
def test_context_change_reuses_documents(client, subject, baseline, db_session, monkeypatch, change):
    _, first, llm = baseline
    if change == "name":
        db_session.get(Subject, subject["id"]).name = "新学科名"
    elif change == "knowledge":
        db_session.add(KnowledgePoint(user_id="local", subject_id=subject["id"], name="重点", wrong_count=2))
    elif change == "chapter":
        db_session.add(Chapter(user_id="local", subject_id=subject["id"], name="新章节"))
    else:
        monkeypatch.setattr(prompts, "ARCHIVE_SUBJECT", prompts.ARCHIVE_SUBJECT + "\n更新要求")
    db_session.commit()
    response, job = request_archive(client, subject)
    assert response.status_code == 202 and job["status"] == "ready" and job["mode"] == "incremental"
    assert stats(job) == (0, 3, 0) and job["archive_version_id"] != first["archive_version_id"]
    assert len(llm.calls) == 1 and llm.calls[0][0] == prompts.ARCHIVE_SUBJECT
    if change == "name":
        assert saved_result(job["id"])["markdown"].startswith("# 新学科名")


def test_forced_full_keeps_comparison_stats(client, subject, baseline):
    identifiers, first, llm = baseline
    response, job = request_archive(client, subject, {"incremental": False})
    assert response.status_code == 202 and job["status"] == "ready" and job["mode"] == "full"
    assert job["incremental"] is False and job["fallback_reason"] is None and stats(job) == (0, 3, 0)
    assert doc_calls(llm) == Counter(identifiers) and job["archive_version_id"] != first["id"]
    llm.calls.clear()
    assert request_archive(client, subject)[0].status_code == 200 and llm.calls == []


@pytest.mark.parametrize("damage", ["legacy", "missing_hash", "summary", "batches", "truncated",
                                    "incomplete", "version", "prompt", "model", "malformed"])
def test_invalid_cache_falls_back_and_preserves_removed_stats(client, subject, baseline, db_session,
                                                            monkeypatch, damage):
    (a, b, c), first, llm = baseline
    saved = db_session.get(ArchiveJob, first["id"])
    value = deepcopy(saved.result)
    if damage == "legacy":
        for key in ("source_manifest", "hash_version", "snapshot_schema_version"):
            value.pop(key)
    elif damage == "missing_hash":
        value["source_manifest"][0].pop("content_hash")
    elif damage == "summary":
        value["document_summaries"][0]["summary"] = "被修改的有效字符串"
    elif damage == "batches":
        value["batches"] = []
    elif damage == "truncated":
        value["truncated"] = True
    elif damage == "incomplete":
        value["document_summaries"][0]["complete"] = False
    elif damage == "version":
        value["summary_version"] = "future"
    elif damage == "prompt":
        monkeypatch.setattr(prompts, "ARCHIVE_DOC", prompts.ARCHIVE_DOC + "\n更新要求")
    elif damage == "model":
        monkeypatch.setattr(get_settings(), "deepseek_model", "new-model")
    else:
        value["document_summaries"] = None
    saved.result = value
    db_session.commit()
    client.delete(f"/api/documents/{c}")
    _, job = request_archive(client, subject)
    assert job["status"] == "ready" and job["mode"] == "full" and job["fallback_reason"] == "cache_invalid"
    assert stats(job) == (2, 0, 1) and doc_calls(llm) == Counter([a, b])
    historical = client.get(f"/api/archive/jobs/{first['id']}/markdown").text
    assert historical.endswith(value["markdown"]) and "stale" in historical


@pytest.mark.parametrize("failure", ["batch", "doc", "subject", "initialize"])
def test_incremental_failure_falls_back_once(client, subject, baseline, db_session, monkeypatch, failure):
    (a, b, c), first, _ = baseline
    db_session.scalar(select(Chunk).where(Chunk.document_id == a)).text += "修改"
    db_session.commit()
    target = {"batch": prompts.ARCHIVE_BATCH, "doc": prompts.ARCHIVE_DOC,
              "subject": prompts.ARCHIVE_SUBJECT}.get(failure)

    class Flaky(RecordingLLM):
        failures = 0

        def chat(self, messages, **kwargs):
            if messages[0]["content"] == target and self.failures < (2 if failure == "batch" else 1):
                self.failures += 1
                raise LLMError("增量故障")
            return super().chat(messages, **kwargs)

    llm = Flaky()
    initializations = []

    def initialize():
        initializations.append(1)
        if failure == "initialize" and len(initializations) == 1:
            raise LLMError("初始化故障")
        return llm

    monkeypatch.setattr(archive, "get_llm", initialize)
    _, job = request_archive(client, subject)
    assert job["status"] == "ready" and job["mode"] == "full" and job["fallback_reason"] == "incremental_failed"
    assert stats(job) == (1, 2, 0) and job["base_job_id"] == first["id"]
    assert doc_calls(llm) == Counter([a, b, c])
    assert len(saved_result(job["id"])["document_summaries"]) == 3


def test_fallback_preserves_completed_changed_document(client, subject, baseline, db_session, monkeypatch):
    (a, b, c), _, _ = baseline
    for identifier in (a, b):
        db_session.scalar(select(Chunk).where(Chunk.document_id == identifier)).text += "修改"
    db_session.commit()

    class FailSecond(RecordingLLM):
        failed = False

        def chat(self, messages, **kwargs):
            payload = json.loads(messages[1]["content"])
            if messages[0]["content"] == prompts.ARCHIVE_DOC and payload["document_id"] == b and not self.failed:
                self.failed = True
                raise LLMError("第二份文档故障")
            return super().chat(messages, **kwargs)

    llm = FailSecond()
    monkeypatch.setattr(archive, "get_llm", lambda: llm)
    _, job = request_archive(client, subject)
    assert job["status"] == "ready" and job["mode"] == "full" and stats(job) == (2, 1, 0)
    assert doc_calls(llm) == Counter([a, b, c])
    assert sum(prompt == prompts.ARCHIVE_BATCH and payload["document_id"] == a
               for prompt, payload in llm.calls) == 1


def test_both_paths_fail_without_partial_publication(client, subject, baseline, db_session, monkeypatch):
    (a, _, _), first, _ = baseline
    original = saved_result(first["id"])
    db_session.scalar(select(Chunk).where(Chunk.document_id == a)).text += "修改"
    db_session.commit()
    before_fts = db_session.scalar(text("SELECT count(*) FROM chunk_fts"))

    class Broken(FakeLLM):
        def chat(self, messages, **kwargs):
            if messages[0]["content"] == prompts.ARCHIVE_DOC:
                raise LLMError("持续失败")
            return super().chat(messages, **kwargs)

    monkeypatch.setattr(archive, "get_llm", lambda: Broken())
    _, job = request_archive(client, subject)
    assert job["status"] == "failed" and job["mode"] == "full" and stats(job) == (1, 2, 0)
    assert job["fallback_reason"] == "incremental_failed" and job["document_id"] is None
    assert saved_result(first["id"]) == original
    assert db_session.scalar(select(func.count()).select_from(Document).where(Document.source_type == "archive")) == 1
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts")) == before_fts
    record(monkeypatch)
    _, next_job = request_archive(client, subject)
    assert next_job["base_job_id"] == first["id"] and stats(next_job) == (1, 2, 0)


def test_incremental_batch_budget_and_full_overflow(client, subject, baseline, db_session):
    (a, _, _), first, llm = baseline
    db_session.scalar(select(Chunk).where(Chunk.document_id == a)).text += "修改"
    db_session.commit()
    _, job = request_archive(client, subject, {"max_batches": 1})
    assert job["status"] == "ready" and doc_calls(llm) == Counter([a])
    llm.calls.clear()
    _, failed = request_archive(client, subject, {"max_batches": 1, "incremental": False})
    assert failed["status"] == "failed" and "提高 max_batches" in failed["error"]
    assert failed["document_id"] is None and llm.calls == [] and stats(failed) == (0, 3, 0)
    assert saved_result(first["id"])["markdown"]


@pytest.mark.parametrize("mutation", ["edit", "delete"])
def test_queue_freezes_sources_and_context(client, subject, baseline, db_session, mutation):
    (a, _, _), _, llm = baseline
    db_session.scalar(select(Chunk).where(Chunk.document_id == a)).text = "冻结的内容"
    db_session.commit()
    queued = archive.create_job(db_session, "local", subject["id"])
    if mutation == "edit":
        db_session.scalar(select(Chunk).where(Chunk.document_id == a)).text = "排队后编辑"
    else:
        client.delete(f"/api/documents/{a}")
    db_session.get(Subject, subject["id"]).name = "排队后改名"
    db_session.commit()
    archive.run_job(queued.id)
    db_session.refresh(queued)
    assert queued.status == "ready" and queued.result["markdown"].startswith("# 高等数学")
    assert any(payload["chunks"][0]["text"] == "冻结的内容" for prompt, payload in llm.calls
               if prompt == prompts.ARCHIVE_BATCH)
    llm.calls.clear()
    _, next_job = request_archive(client, subject)
    assert stats(next_job) == ((1, 2, 0) if mutation == "edit" else (0, 2, 1))


def test_corrupt_frozen_input_stops_without_fallback(client, subject, baseline, db_session, monkeypatch):
    (a, _, _), _, _ = baseline
    db_session.scalar(select(Chunk).where(Chunk.document_id == a)).text += "修改"
    db_session.commit()
    job = archive.create_job(db_session, "local", subject["id"])
    frozen = deepcopy(job.input_snapshot)
    frozen["data"]["sources"][0]["chunks"][0]["text"] = "损坏"
    job.input_snapshot = frozen
    db_session.commit()
    monkeypatch.setattr(archive, "get_llm", lambda: pytest.fail("corrupt input must not call model"))
    archive.run_job(job.id)
    db_session.refresh(job)
    assert job.status == "failed" and "快照损坏" in job.error
    assert job.mode == "incremental" and job.fallback_reason is None and job.document_id is None


@pytest.mark.parametrize("cancel", ["lease", "job", "subject"])
def test_incremental_cancellation_never_falls_back(client, subject, baseline, db_session, monkeypatch, cancel):
    (a, _, _), first, _ = baseline
    db_session.scalar(select(Chunk).where(Chunk.document_id == a)).text += "修改"
    db_session.commit()
    queued = archive.create_job(db_session, "local", subject["id"])
    calls = []

    class Cancelled(FakeLLM):
        def chat(self, messages, **kwargs):
            calls.append(messages[0]["content"])
            if cancel == "job":
                client.delete(f"/api/archive/jobs/{queued.id}")
            elif cancel == "subject":
                client.delete(f"/api/subjects/{subject['id']}")
            else:
                with db.SessionLocal() as writer:
                    writer.get(ArchiveJob, queued.id).lease_expires_at = now() - timedelta(seconds=1)
                    writer.commit()
                archive.recover_jobs()
            return super().chat(messages, **kwargs)

    monkeypatch.setattr(archive, "get_llm", lambda: Cancelled())
    archive.run_job(queued.id)
    with db.SessionLocal() as reader:
        job = reader.get(ArchiveJob, queued.id)
        if cancel == "lease":
            assert job.status == "failed" and job.fallback_reason is None and job.mode == "incremental"
        else:
            assert job is None
        assert reader.scalar(select(func.count()).select_from(Document).where(Document.source_type == "archive")) == 1
    assert calls == [prompts.ARCHIVE_BATCH]
    assert first["document_id"]


def test_default_session_does_not_hold_transaction_during_llm(client, subject, db_session, monkeypatch):
    add_source(db_session, subject, "资料")
    factory = sessionmaker(bind=db.engine)  # Default expire_on_commit=True.
    sessions = []

    def session_factory():
        session = factory()
        sessions.append(session)
        return session

    class Inspect(FakeLLM):
        def chat(self, messages, **kwargs):
            assert all(not session.in_transaction() for session in sessions)
            return super().chat(messages, **kwargs)

    monkeypatch.setattr(db, "SessionLocal", session_factory)
    monkeypatch.setattr(archive, "get_llm", lambda: Inspect())
    _, job = request_archive(client, subject)
    assert job["status"] == "ready", job


def test_noop_deletion_and_self_contained_history(client, subject, baseline, db_session):
    (a, _, _), first, _ = baseline
    _, noop = request_archive(client, subject)
    assert client.delete(f"/api/archive/jobs/{noop['id']}").status_code == 200
    assert client.get(f"/api/documents/{first['document_id']}").status_code == 200
    db_session.scalar(select(Chunk).where(Chunk.document_id == a)).text += "修改"
    db_session.commit()
    _, second = request_archive(client, subject)
    result = saved_result(second["id"])
    assert client.delete(f"/api/archive/jobs/{first['id']}").status_code == 200
    assert client.get(f"/api/archive/jobs/{second['id']}/markdown").text == result["markdown"]
    assert request_archive(client, subject)[0].status_code == 200


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"limit": "bad"}])
def test_jobs_page_validation(client, params):
    assert client.get("/api/archive/jobs", params=params).status_code == 422


def test_jobs_pagination_statistics_isolation_and_legacy(client, subject, baseline, db_session, monkeypatch):
    _, first, _ = baseline
    _, second = request_archive(client, subject)
    legacy = ArchiveJob(user_id="local", subject_id=subject["id"], status="failed", created_at=now() + timedelta(days=1))
    db_session.add(legacy)
    db_session.commit()
    page = client.get("/api/archive/jobs", params={"subject_id": subject["id"], "limit": 2}).json()
    assert page["total"] == 3 and [row["id"] for row in page["items"]] == [legacy.id, second["id"]]
    assert stats(page["items"][0]) == (None, None, None) and page["items"][0]["mode"] is None
    tail = client.get("/api/archive/jobs?limit=2&offset=2").json()
    assert tail["total"] == 3 and tail["items"][0] == first
    old_list = client.get(f"/api/subjects/{subject['id']}/archives").json()
    assert old_list == page["items"] + tail["items"]
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get("/api/archive/jobs").json() == {"items": [], "total": 0}
    assert client.get("/api/archive/jobs", params={"subject_id": subject["id"]}).status_code == 404


@pytest.mark.parametrize("value", [None, "true", 0, 1, [], {}])
def test_incremental_boolean_is_strict(client, subject, value):
    assert client.post(f"/api/subjects/{subject['id']}/archive", json={"incremental": value}).status_code == 422


def test_archive_migration_idempotent_preserves_legacy(client, subject, db_session):
    job = ArchiveJob(user_id="local", subject_id=subject["id"], status="ready", result={"markdown": "旧归档"})
    db_session.add(job)
    db_session.commit()
    columns = ("incremental", "mode", "base_job_id", "archive_version_id", "changed", "unchanged",
               "removed", "fallback_reason", "input_snapshot")
    with db.engine.begin() as connection:
        for column in columns:
            connection.execute(text(f"ALTER TABLE archive_jobs DROP COLUMN {column}"))
    db.init_db()
    db.init_db()
    with db.engine.connect() as connection:
        assert set(columns) <= {item["name"] for item in inspect(connection).get_columns("archive_jobs")}
    db_session.refresh(job)
    assert job.incremental is True and job.result == {"markdown": "旧归档"}
    assert all(getattr(job, key) is None for key in columns if key != "incremental")


def test_noop_performance_100_documents(client, subject, db_session, monkeypatch):
    # Two successful increments establish a baseline with 200 cached batches while
    # respecting the existing maximum of 120 newly computed batches per request.
    for _ in range(2):
        for index in range(50):
            add_source(db_session, subject, f"资料 {index}", "x" * 8192)
        _, job = request_archive(client, subject, {"max_batches": 120})
        assert job["status"] == "ready"
    monkeypatch.setattr(archive, "get_llm", lambda: pytest.fail("noop initialized model"))
    monkeypatch.setattr(archive, "run_job", lambda _: pytest.fail("noop scheduled worker"))
    assert request_archive(client, subject)[0].status_code == 200
    durations = []
    for _ in range(20):
        started = perf_counter()
        response = client.post(f"/api/subjects/{subject['id']}/archive")
        durations.append(perf_counter() - started)
        assert response.status_code == 200 and response.json()["mode"] == "noop"
        assert stats(response.json()) == (0, 100, 0)
    p95 = sorted(durations)[math.ceil(len(durations) * .95) - 1]
    print(f"archive noop benchmark {platform.system()} Python {platform.python_version()} "
          f"SQLite temp file, 100 x 8 KiB, n=20, P95={p95:.4f}s, max={max(durations):.4f}s")
    assert p95 <= 1
    assert db_session.scalar(select(func.count()).select_from(Document).where(Document.source_type == "archive")) == 2
