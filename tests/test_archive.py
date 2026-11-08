import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event
from urllib.parse import quote

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text

from app import db
from app.config import get_settings
from app.llm import FakeLLM, LLMError
from app.models import (
    ArchiveJob, Chapter, Chunk, Document, KnowledgePoint, KnowledgePointDocument,
    KnowledgePointQuestion, Question, Quiz, ReviewItem, now,
)
from app.services import archive, prompts
from app.services.retrieval import retrieve


HEADINGS = [
    "## 一、课程总览", "## 二、知识大纲", "## 三、核心知识点",
    "## 四、考点分布与易错点", "## 五、复习优先级建议", "## 六、资料与进度",
]


@pytest.fixture
def subject(client):
    response = client.post("/api/subjects", json={"name": "高等数学"})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def material(client, subject):
    response = client.post("/api/documents/text", json={
        "title": "第一章 极限", "subject_id": subject["id"],
        "text": "极限描述函数在某一点附近的变化趋势，使用时要检查定义域。" * 80,
    })
    assert response.status_code == 200 and response.json()["status"] == "ready", response.text
    return response.json()


def start(client, subject, body=None):
    path = f"/api/subjects/{subject['id']}/archive"
    response = client.post(path, json=body) if body is not None else client.post(path)
    assert response.status_code == 202, response.text
    queued = response.json()
    assert queued["status"] == "queued" and queued["progress"] == 0 and queued["stage"] == "排队中"
    response = client.get(f"/api/archive/jobs/{queued['id']}")
    assert response.status_code == 200, response.text
    return response.json()


def download(client, job):
    response = client.get(f"/api/archive/jobs/{job['id']}/markdown")
    assert response.status_code == 200, response.text
    return response


def source_chunks(session, material, lengths):
    from app.services.documents import clear_chunks

    clear_chunks(session, material["id"])
    # Insert backwards to exercise ordinal sorting independently of insertion order.
    for ordinal, length in reversed(list(enumerate(lengths, 1))):
        session.add(Chunk(user_id="local", document_id=material["id"], ordinal=ordinal,
                          text=str(ordinal % 10) * length))
    session.commit()


class RecordingLLM(FakeLLM):
    def __init__(self):
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append((messages[0]["content"], json.loads(messages[1]["content"])))
        return super().chat(messages, **kwargs)


def record(monkeypatch):
    llm = RecordingLLM()
    monkeypatch.setattr(archive, "get_llm", lambda: llm)
    return llm


def test_empty_missing_and_unready_sources(client, subject, db_session):
    path = f"/api/subjects/{subject['id']}/archive"
    assert client.post(path).json() == {"detail": "该学科暂无可用资料"}
    assert client.post(path).status_code == 400
    assert client.post("/api/subjects/missing/archive").status_code == 404
    for status, kind in (("failed", "text"), ("processing", "text"), ("ready", "archive")):
        db_session.add(Document(user_id="local", subject_id=subject["id"], title=kind,
                                source_type=kind, status=status))
    db_session.commit()
    assert client.post(path).status_code == 400
    assert db_session.scalar(select(func.count()).select_from(ArchiveJob)) == 0


@pytest.mark.parametrize("value", [0, -1, 121, 1.5, "invalid", None])
def test_max_batches_validation(client, subject, material, value):
    assert client.post(f"/api/subjects/{subject['id']}/archive",
                       json={"max_batches": value}).status_code == 422


@pytest.mark.parametrize("body,expected", [(None, 40), ({}, 40), ({"max_batches": 120}, 120)])
def test_success_and_document_contract(client, subject, material, db_session, body, expected):
    job = start(client, subject, body)
    assert job["status"] == "ready" and job["progress"] == 100
    assert job["subject_name"] == subject["name"] and job["subject_id"] == subject["id"]
    assert job["doc_count"] == 1 and job["chunk_count"] == material["chunk_count"]
    assert job["document_id"] and job["error"] is None and job["elapsed_ms"] >= 0
    assert job["updated_at"] >= job["created_at"] and job["created_at"].endswith("+00:00")
    saved = db_session.get(ArchiveJob, job["id"])
    assert saved.max_batches == expected and saved.result["truncated"] is False
    document = client.get(f"/api/documents/{job['document_id']}")
    assert document.status_code == 200, document.text
    document = document.json()
    assert document["source_type"] == "archive" and document["subject_id"] == subject["id"]
    assert document["title"] == "高等数学 学科归档" and document["tags"] == ["归档"]
    assert document["status"] == "ready" and document["summary_status"] == "ready"
    assert document["chunk_count"] > 0 and document["char_count"] > 0
    summary = client.get(f"/api/documents/{job['document_id']}/summary").json()
    assert summary["status"] == "ready" and summary["summary"] == saved.result["overview"]
    assert any(doc["id"] == job["document_id"] for doc in client.get("/api/documents").json())


def test_markdown_download_and_search_chat(client, subject, material, db_session):
    job = start(client, subject)
    response = download(client, job)
    assert response.headers["content-type"] == "text/markdown; charset=utf-8"
    assert response.headers["content-disposition"] == (
        "attachment; filename*=UTF-8''" + quote("高等数学-学科归档.md", safe=""))
    assert response.text.startswith("# 高等数学 · 学科归档\n")
    assert [line for line in response.text.splitlines() if line.startswith("## ")] == HEADINGS
    assert "暂无知识点，建议先生成资料摘要" in response.text
    assert material["title"] in response.text and "仅归档前" not in response.text
    hits = retrieve(db_session, "课程涵盖基础概念", [job["document_id"]])
    assert hits and all(hit.chunk.document_id == job["document_id"] for hit in hits)
    chat = client.post("/api/chat/sessions", json={"document_ids": [job["document_id"]]}).json()
    answer = client.post(f"/api/chat/sessions/{chat['id']}/messages",
                         json={"content": "课程涵盖基础概念"})
    assert answer.status_code == 200, answer.text
    assert answer.json()["assistant_message"]["citations"][0]["document_id"] == job["document_id"]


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


def test_archives_excluded_from_next_run(client, subject, material, monkeypatch, db_session):
    first = start(client, subject)
    llm = record(monkeypatch)
    second = start(client, subject, {"incremental": False})
    assert second["status"] == "ready" and second["doc_count"] == 1
    assert second["chunk_count"] == material["chunk_count"]
    batches = [payload for prompt, payload in llm.calls if prompt == prompts.ARCHIVE_BATCH]
    assert {payload["document_id"] for payload in batches} == {material["id"]}
    assert second["document_id"] != first["document_id"]
    db_session.get(Document, material["id"]).status = "failed"
    db_session.commit()
    empty = start(client, subject)
    assert empty["status"] == "ready" and empty["removed"] == 1 and empty["doc_count"] == 0


@pytest.mark.parametrize("lengths,expected_sizes", [
    ([100] * 9, [8, 1]), ([4500, 4000, 4000], [1, 2]),
    ([8000, 1], [1, 1]), ([17000], [1, 1, 1]),
])
def test_batch_limits_and_ordinal_order(client, subject, material, db_session, monkeypatch,
                                       lengths, expected_sizes):
    source_chunks(db_session, material, lengths)
    llm = record(monkeypatch)
    job = start(client, subject)
    assert job["status"] == "ready", job
    batches = [payload["chunks"] for prompt, payload in llm.calls if prompt == prompts.ARCHIVE_BATCH]
    assert [len(batch) for batch in batches] == expected_sizes
    assert all(len(batch) <= 8 and sum(len(chunk["text"]) for chunk in batch) <= 8000 for batch in batches)
    contents = "".join(chunk["text"] for batch in batches for chunk in batch)
    assert contents == "".join(str(ordinal % 10) * length for ordinal, length in enumerate(lengths, 1))
    assert sum(prompt == prompts.ARCHIVE_DOC for prompt, _ in llm.calls) == 1
    assert llm.calls[-1][0] == prompts.ARCHIVE_SUBJECT


def test_batch_overflow_fails_and_per_document_reduction(client, subject, material, db_session, monkeypatch):
    source_chunks(db_session, material, [100] * 9)
    # Give source order explicit timestamps so a coarse system clock cannot change truncation order.
    db_session.get(Document, material["id"]).created_at = now() - timedelta(days=1)
    db_session.commit()
    other = client.post("/api/documents/text", json={
        "title": "第二章", "subject_id": subject["id"], "text": "导数的定义与计算。",
    }).json()
    llm = record(monkeypatch)
    job = start(client, subject, {"max_batches": 1})
    assert job["status"] == "failed" and job["doc_count"] == 2 and job["chunk_count"] == 10
    assert "提高 max_batches" in job["error"]
    assert job["document_id"] is None
    saved = db_session.get(ArchiveJob, job["id"])
    assert saved.result["truncated"] is False
    assert len(llm.calls) == 0
    llm.calls.clear()
    second = start(client, subject)
    assert second["status"] == "ready"
    batches = [payload for prompt, payload in llm.calls if prompt == prompts.ARCHIVE_BATCH]
    assert [batch["document_id"] for batch in batches] == [material["id"], material["id"], other["id"]]
    docs = [payload for prompt, payload in llm.calls if prompt == prompts.ARCHIVE_DOC]
    assert [len(payload["batches"]) for payload in docs] == [2, 1]
    assert len(llm.calls[-1][1]["documents"]) == 2


def test_delete_cleans_document_chunks_fts_only(client, subject, material, db_session):
    job = start(client, subject)
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts WHERE document_id=:id"),
                              {"id": job["document_id"]}) > 0
    assert client.delete(f"/api/archive/jobs/{job['id']}").json() == {"ok": True}
    assert client.get(f"/api/archive/jobs/{job['id']}").status_code == 404
    assert client.get(f"/api/documents/{job['document_id']}").status_code == 404
    assert db_session.scalar(select(func.count()).select_from(Chunk).where(
        Chunk.document_id == job["document_id"])) == 0
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts WHERE document_id=:id"),
                              {"id": job["document_id"]}) == 0
    assert client.get(f"/api/documents/{material['id']}").status_code == 200
    assert retrieve(db_session, "极限描述", [material["id"]])


def test_llm_initialization_failure(client, subject, material, monkeypatch, db_session):
    def fail():
        raise LLMError("模型不可用")

    monkeypatch.setattr(archive, "get_llm", fail)
    job = start(client, subject)
    assert job["status"] == "failed" and job["error"] == "模型不可用" and job["document_id"] is None
    assert client.get(f"/api/archive/jobs/{job['id']}/markdown").status_code == 409
    assert db_session.scalar(select(func.count()).select_from(Document)) == 1
    assert client.delete(f"/api/archive/jobs/{job['id']}").status_code == 200


@pytest.mark.parametrize("mode", ["exception", "json", "schema", "empty"])
def test_map_retries_once_then_succeeds(client, subject, material, monkeypatch, mode):
    class Flaky(FakeLLM):
        attempts = 0

        def chat(self, messages, **kwargs):
            if messages[0]["content"] == prompts.ARCHIVE_BATCH:
                self.attempts += 1
                if self.attempts == 1:
                    if mode == "exception":
                        raise LLMError("临时失败")
                    return {"json": "bad json", "schema": '{"points":42}', "empty": '{"points":[" "]}'}[mode]
            return super().chat(messages, **kwargs)

    llm = Flaky()
    monkeypatch.setattr(archive, "get_llm", lambda: llm)
    job = start(client, subject)
    assert job["status"] == "ready" and llm.attempts == 2


@pytest.mark.parametrize("stage", ["map", "doc", "subject", "write"])
def test_failure_preserves_partial_summaries_and_rolls_back(client, subject, material, db_session,
                                                           monkeypatch, stage):
    source_chunks(db_session, material, [100] * 9)

    class Broken(FakeLLM):
        map_calls = 0

        def chat(self, messages, **kwargs):
            prompt = messages[0]["content"]
            if prompt == prompts.ARCHIVE_BATCH:
                self.map_calls += 1
                if stage == "map" and self.map_calls > 1:
                    raise LLMError("批次失败" * 200)
            if (stage == "doc" and prompt == prompts.ARCHIVE_DOC
                    or stage == "subject" and prompt == prompts.ARCHIVE_SUBJECT):
                return "{}"
            return super().chat(messages, **kwargs)

    llm = Broken()
    monkeypatch.setattr(archive, "get_llm", lambda: llm)
    if stage == "write":
        original = archive._write_document

        def fail_write(*args):
            original(*args)
            raise RuntimeError("落库失败")

        monkeypatch.setattr(archive, "_write_document", fail_write)
    before_fts = db_session.scalar(text("SELECT count(*) FROM chunk_fts"))
    job = start(client, subject)
    assert job["status"] == "failed" and job["error"] and len(job["error"]) <= 500
    assert job["document_id"] is None and job["progress"] < 100
    saved = db_session.get(ArchiveJob, job["id"])
    assert len(saved.result["batches"]) == (1 if stage == "map" else 2)
    if stage == "map":
        assert llm.map_calls == 3  # First batch succeeds; second batch fails twice.
    assert db_session.scalar(select(func.count()).select_from(Document)) == 1
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts")) == before_fts


def test_progress_committed_in_independent_session(client, subject, material, monkeypatch):
    observed = []
    original = archive._checkpoint

    def checkpoint(session, job_id, progress, stage, result):
        original(session, job_id, progress, stage, result)
        with db.SessionLocal() as reader:
            job = reader.get(ArchiveJob, job_id)
            observed.append((job.progress, job.stage, job.status))
            assert job.progress == progress and job.stage == stage

    class Inspect(FakeLLM):
        def chat(self, messages, **kwargs):
            with db.SessionLocal() as reader:
                job = reader.scalar(select(ArchiveJob))
                assert job.status == "running" and 5 <= job.progress < 100
            return super().chat(messages, **kwargs)

    monkeypatch.setattr(archive, "_checkpoint", checkpoint)
    monkeypatch.setattr(archive, "get_llm", lambda: Inspect())
    job = start(client, subject)
    assert job["status"] == "ready"
    assert [progress for progress, _, _ in observed] == sorted(progress for progress, _, _ in observed)
    assert {10, 70, 85, 95}.issubset({progress for progress, _, _ in observed})
    assert all(status == "running" for _, _, status in observed)


def test_stats_and_existing_knowledge_chapters(client, subject, material, db_session, monkeypatch):
    chapter = Chapter(user_id="local", subject_id=subject["id"], name="第一章 极限")
    kp = KnowledgePoint(user_id="local", subject_id=subject["id"], name="极限|定义",
                        importance=5, wrong_count=2, review_count=1, review_correct=1)
    quiz = Quiz(user_id="local", title="练习")
    db_session.add_all([chapter, kp, quiz])
    db_session.flush()
    document = db_session.get(Document, material["id"])
    document.chapter_id = chapter.id
    db_session.add(KnowledgePointDocument(knowledge_point_id=kp.id, document_id=document.id))
    question = Question(user_id="local", quiz_id=quiz.id, ordinal=1, type="short_answer",
                        stem="极限是什么？", answer="变化趋势", source_document_id=document.id,
                        chapter_id=chapter.id)
    # Same question qualifies through all three paths; it must count once.
    db_session.add(question)
    db_session.flush()
    db_session.add_all([
        KnowledgePointQuestion(knowledge_point_id=kp.id, question_id=question.id),
        ReviewItem(user_id="local", question_id=question.id, document_id=document.id, due_at=now()),
    ])
    db_session.commit()
    llm = record(monkeypatch)
    job = start(client, subject)
    assert job["status"] == "ready", job
    markdown = download(client, job).text
    assert "| 知识点 | 重要度 | 掌握度 | 所属章节 |" in markdown
    assert "| 极限\\|定义 | 5 | 30% | 第一章 极限 |" in markdown
    assert "题量：1；错题数：1" in markdown
    payload = llm.calls[-1][1]
    assert payload["stats"]["question_count"] == payload["stats"]["wrong_count"] == 1
    assert payload["knowledge_points"][0] == {
        "name": "极限|定义", "importance": 5, "mastery": 30.0, "wrong_count": 2,
        "chapters": [chapter.name],
    }
    assert db_session.scalar(select(func.count()).select_from(KnowledgePoint)) == 1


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


def test_document_deleted_independently_then_job_deleted(client, subject, material, db_session):
    job = start(client, subject)
    assert client.delete(f"/api/documents/{job['document_id']}").status_code == 200
    assert client.get(f"/api/archive/jobs/{job['id']}").json()["document_id"] is None
    assert download(client, job).text
    assert client.delete(f"/api/archive/jobs/{job['id']}").status_code == 200
    assert db_session.scalar(select(func.count()).select_from(Document)) == 1


def test_archive_reindex_uses_saved_markdown(client, subject, material, db_session):
    from app.services.documents import clear_chunks

    job = start(client, subject)
    markdown = download(client, job).text
    clear_chunks(db_session, job["document_id"])
    db_session.commit()
    response = client.post(f"/api/documents/{job['document_id']}/reindex")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ready" and response.json()["chunk_count"] > 0
    assert response.json()["char_count"] == len(markdown)
    assert retrieve(db_session, "课程涵盖基础概念", [job["document_id"]])
    assert download(client, job).text == markdown


def test_no_chunks_fails_without_calling_llm(client, subject, material, db_session, monkeypatch):
    source_chunks(db_session, material, [])
    monkeypatch.setattr(archive, "get_llm", lambda: pytest.fail("empty input must not call LLM"))
    job = start(client, subject)
    assert job["status"] == "failed" and job["error"] == "该学科暂无可用资料片段"


@pytest.mark.parametrize("prompt,expected", [
    (prompts.ARCHIVE_BATCH, {"points": ["（测试）要点一", "（测试）要点二"]}),
    (prompts.ARCHIVE_DOC, {"summary": "（测试）文档摘要", "points": ["要点一"]}),
])
def test_fake_llm_stable_branches(prompt, expected):
    assert json.loads(FakeLLM().chat([{"role": "system", "content": prompt}])) == expected


def test_fake_subject_response_complete():
    value = json.loads(FakeLLM().chat([{"role": "system", "content": prompts.ARCHIVE_SUBJECT}]))
    assert all(value[key] for key in ("overview", "outline", "exam_focus", "pitfalls", "priorities"))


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
