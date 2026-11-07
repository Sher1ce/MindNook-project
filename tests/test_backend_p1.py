"""Regression coverage for the remaining backend P1 audit findings."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import gzip
from threading import Barrier, Event
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from fastapi import HTTPException
from fastapi.testclient import TestClient
import httpx
import numpy as np
from pypdf import PdfWriter
import pytest
from sqlalchemy import event, func, inspect, select, text

from app import db, router_quizzes
from app.config import get_settings
from app.llm import FakeLLM, LLMError
from app.main import app
from app.models import (
    ArchiveJob, Chapter, Chunk, Document, IdempotentRequest, KnowledgePoint,
    KnowledgePointDocument, KnowledgePointQuestion, Question, Quiz, QuizAttempt,
    ReviewItem, Subject, UserWord, WordReview, WritingSubmission, WritingTask, now,
)
from app.request_limits import UploadBudgetMiddleware
from app.services import archive, documents, downloads, embeddings, idempotency, knowledge, limits, ocr, packs, parsing, srs, wordbook
from app.services.quiz import Grade
from app.services.retrieval import retrieve
from test_ocr import PNG
from test_review import submit_wrong
from test_writing import INLINE


def count(session, model):
    return session.scalar(select(func.count()).select_from(model))


def link_point(session, quiz):
    point = KnowledgePoint(name="Shared knowledge")
    session.add(point)
    session.flush()
    session.add_all([KnowledgePointQuestion(knowledge_point_id=point.id, question_id=q["id"])
                     for q in quiz["questions"]])
    session.commit()
    return point


def test_grading_finishes_before_any_writes(client, quiz, db_session, monkeypatch):
    point = link_point(db_session, quiz)
    calls = []

    def grade(question, answer):
        # A second connection must be able to write even after earlier wrong answers.
        with db.SessionLocal() as writer:
            writer.execute(text("PRAGMA busy_timeout=100"))
            assert count(writer, ReviewItem) == 0
            writer.add(Subject(name=f"During grading {len(calls)}"))
            writer.commit()
        calls.append(question.id)
        return Grade(False, 0, "incorrect")

    monkeypatch.setattr(router_quizzes, "grade_question", grade)
    result = submit_wrong(client, quiz)
    assert result.status_code == 200, result.text
    assert len(calls) == len(quiz["questions"])
    db_session.refresh(point)
    assert point.wrong_count == len(calls)
    assert count(db_session, ReviewItem) == len(calls)
    assert count(db_session, QuizAttempt) == 1


def test_parallel_quiz_grading_keeps_all_error_increments(client, quiz, db_session, monkeypatch):
    point = link_point(db_session, quiz)
    barrier = Barrier(2)

    def grade(question, answer):
        barrier.wait(timeout=5)
        return Grade(False, 0, "incorrect")

    monkeypatch.setattr(router_quizzes, "grade_question", grade)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(submit_wrong, client, quiz) for _ in range(2)]
        assert all(future.result(timeout=10).status_code == 200 for future in futures)
    db_session.refresh(point)
    assert point.wrong_count == 2 * len(quiz["questions"])
    assert count(db_session, QuizAttempt) == 2
    assert all(item.wrong_count == 2 for item in db_session.scalars(select(ReviewItem)))


@pytest.mark.parametrize("failure", ["grade", "persist"])
def test_grading_failure_rolls_back_all_statistics(client, quiz, db_session, monkeypatch, failure):
    point = link_point(db_session, quiz)
    calls = []

    def grade(question, answer):
        calls.append(question.id)
        if failure == "grade" and len(calls) == 2:
            raise LLMError("grading interrupted")
        return Grade(False, 0, "incorrect")

    def fail_insert(connection, cursor, statement, parameters, context, many):
        if statement.startswith("INSERT INTO quiz_attempts"):
            raise RuntimeError("attempt persistence interrupted")

    monkeypatch.setattr(router_quizzes, "grade_question", grade)
    if failure == "persist":
        event.listen(db.engine, "before_cursor_execute", fail_insert)
    try:
        if failure == "persist":
            with pytest.raises(RuntimeError, match="persistence interrupted"):
                submit_wrong(client, quiz)
        else:
            assert submit_wrong(client, quiz).status_code == 502
    finally:
        if failure == "persist":
            event.remove(db.engine, "before_cursor_execute", fail_insert)
    db_session.refresh(point)
    assert point.wrong_count == 0
    assert count(db_session, ReviewItem) == count(db_session, QuizAttempt) == 0


def test_pack_parsing_and_embedding_allow_other_writers(client, monkeypatch):
    original_parse = packs.parse_text
    calls = []

    def probe(stage):
        with db.SessionLocal() as writer:
            writer.execute(text("PRAGMA busy_timeout=100"))
            writer.add(Subject(name=f"{stage} {len(calls)}"))
            writer.commit()
        calls.append(stage)

    def parse(content):
        probe("parse")
        return original_parse(content)

    def embed(texts):
        probe("embed")
        return None

    monkeypatch.setattr(packs, "parse_text", parse)
    monkeypatch.setattr(embeddings, "embed", embed)
    result = client.post("/api/packs/cet4-writing/install", json={})
    assert result.status_code == 200, result.text
    assert result.json()["created"] == 3
    assert calls == ["parse", "embed"] * 3


def test_parallel_pack_preparation_deduplicates_inside_short_transaction(client, db_session, monkeypatch):
    barrier = Barrier(2)

    def embed(texts):
        barrier.wait(timeout=10)
        return None

    monkeypatch.setattr(embeddings, "embed", embed)

    def install():
        with db.SessionLocal() as session:
            result = packs.install_pack(session, "local", "cet4-writing")
            return result["created"], result["skipped"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(install) for _ in range(2)]
        assert sorted(future.result(timeout=15) for future in futures) == [(0, 3), (3, 0)]
    assert count(db_session, Document) == 3
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts")) == count(db_session, Chunk)


def test_stale_review_schedule_conflicts_and_retry_uses_latest_state(client, quiz, db_session):
    submit_wrong(client, quiz)
    identifier = db_session.scalar(select(ReviewItem.id))
    with db.SessionLocal() as first, db.SessionLocal() as second:
        a, b = first.get(ReviewItem, identifier), second.get(ReviewItem, identifier)
        first.commit()
        second.commit()
        srs.schedule(a, True)
        first.commit()
        with pytest.raises(HTTPException) as error:
            srs.schedule(b, False)
        assert error.value.status_code == 409
        second.rollback()
        second.refresh(b)
        srs.schedule(b, True)
        second.commit()
    item = db_session.get(ReviewItem, identifier)
    assert item.interval_days == 3 and item.ease == 2.7
    assert item.wrong_count == 1 and item.version == 3


def test_stale_word_review_preserves_history_and_counters(client, db_session):
    wordbook.add(db_session, "local", "abandon")
    with db.SessionLocal() as first, db.SessionLocal() as second:
        a, b = wordbook.get(first, "local", "abandon"), wordbook.get(second, "local", "abandon")
        first.commit()
        second.commit()
        wordbook.review(first, "local", "abandon", "known")
        with pytest.raises(HTTPException) as error:
            wordbook.review(second, "local", "abandon", "forgot")
        assert error.value.status_code == 409
        second.rollback()
        wordbook.review(second, "local", "abandon", "forgot")
        assert a.id == b.id
    db_session.expire_all()
    item = wordbook.get(db_session, "local", "abandon")
    assert (item.review_count, item.correct_count, item.wrong_count) == (2, 1, 1)
    assert item.version == 3 and item.mastery == 45
    assert count(db_session, WordReview) == 2


def test_stale_knowledge_counter_conflicts_without_overwrite(client, db_session):
    point = KnowledgePoint(name="Atomic counters")
    db_session.add(point)
    db_session.commit()
    with db.SessionLocal() as first, db.SessionLocal() as second:
        a, b = first.get(KnowledgePoint, point.id), second.get(KnowledgePoint, point.id)
        first.commit()
        second.commit()
        knowledge.touch(a, wrong=True)
        first.commit()
        with pytest.raises(HTTPException) as error:
            knowledge.touch(b, correct=True)
        assert error.value.status_code == 409
        second.rollback()
        second.refresh(b)
        knowledge.touch(b, correct=True)
        second.commit()
    db_session.refresh(point)
    assert (point.wrong_count, point.review_count, point.review_correct) == (1, 1, 1)
    assert point.mastery == 45 and point.version == 3


def test_quiz_error_invalidates_an_older_review_schedule(client, quiz):
    submit_wrong(client, quiz)
    with db.SessionLocal() as stale:
        item = stale.scalar(select(ReviewItem))
        stale.commit()
        submit_wrong(client, quiz)
        with pytest.raises(HTTPException) as error:
            srs.schedule(item, True)
        assert error.value.status_code == 409
        stale.rollback()
        stale.refresh(item)
        assert item.wrong_count == 2 and item.interval_days == 0


def test_review_api_returns_conflict_if_state_changes_while_grading(client, quiz, db_session, monkeypatch):
    from app import router_review
    point = link_point(db_session, quiz)
    submit_wrong(client, quiz)
    item = client.get("/api/review/items").json()[0]

    def grade(question, answer):
        with db.SessionLocal() as writer:
            current = writer.get(ReviewItem, item["id"])
            srs.schedule(current, True)
            writer.commit()
        return Grade(False, 0, "incorrect")

    monkeypatch.setattr(router_review, "grade_question", grade)
    response = client.post(f"/api/review/items/{item['id']}/attempt", json={"answer": "answer"})
    assert response.status_code == 409
    db_session.refresh(point)
    assert point.review_count == 0
    saved = db_session.get(ReviewItem, item["id"])
    assert saved.interval_days == 1 and saved.wrong_count == 1


def archive_source(session, document):
    subject = Subject(name="Recovery subject")
    session.add(subject)
    session.flush()
    session.get(Document, document["id"]).subject_id = subject.id
    session.commit()
    return subject


@pytest.mark.parametrize("expiry", [None, -1, 3600])
def test_archive_recovery_expires_only_abandoned_running(client, document, db_session, expiry):
    subject = archive_source(db_session, document)
    job = ArchiveJob(subject_id=subject.id, status="running", lease_token="owner",
                     lease_expires_at=None if expiry is None else now() + timedelta(seconds=expiry))
    db_session.add(job)
    db_session.commit()
    assert archive.recover_jobs() == []
    db_session.refresh(job)
    assert job.status == ("running" if expiry and expiry > 0 else "failed")
    if job.status == "failed":
        assert job.error and job.lease_token is None
        assert archive.create_job(db_session, "local", subject.id).status == "queued"


def test_startup_resumes_queued_archive(client, document, db_session):
    subject = archive_source(db_session, document)
    job = archive.create_job(db_session, "local", subject.id)
    with TestClient(app):
        pass  # Lifespan shutdown joins the recovery worker.
    db_session.refresh(job)
    assert job.status == "ready" and job.document_id


def test_archive_heartbeat_runs_during_model_call(client, document, db_session, monkeypatch):
    subject = archive_source(db_session, document)
    seen = Event()
    original = archive.heartbeat

    def heartbeat(identifier, token):
        updated = original(identifier, token)
        if updated:
            seen.set()
        return updated

    class SlowLLM(FakeLLM):
        def chat(self, *args, **kwargs):
            assert seen.wait(5)
            with db.SessionLocal() as reader:
                running = reader.scalar(select(ArchiveJob))
                assert running.heartbeat_at and running.lease_expires_at > now()
                assert archive.recover_jobs() == []
            return super().chat(*args, **kwargs)

    monkeypatch.setattr(archive, "HEARTBEAT_SECONDS", 0.01)
    monkeypatch.setattr(archive, "heartbeat", heartbeat)
    monkeypatch.setattr(archive, "get_llm", lambda: SlowLLM())
    job = archive.create_job(db_session, "local", subject.id)
    archive.run_job(job.id)
    db_session.refresh(job)
    assert seen.is_set() and job.status == "ready" and job.lease_token is None


def test_expired_archive_worker_cannot_heartbeat_or_publish(client, document, db_session):
    subject = archive_source(db_session, document)
    job = ArchiveJob(subject_id=subject.id, status="running", lease_token="stale",
                     lease_expires_at=now() - timedelta(seconds=1))
    db_session.add(job)
    db_session.commit()
    assert archive.heartbeat(job.id, "stale") is False
    with db.SessionLocal() as worker:
        worker.info["archive_lease_token"] = "stale"
        with pytest.raises(archive._JobDeleted):
            archive._checkpoint(worker, job.id, 95, "stale publication", {})
        worker.rollback()
    archive.recover_jobs()
    db_session.refresh(job)
    assert job.status == "failed" and count(db_session, Document) == 1


def test_archive_final_write_rolls_back_after_lease_loss(client, document, db_session, monkeypatch):
    subject = archive_source(db_session, document)
    job = archive.create_job(db_session, "local", subject.id)
    original = archive.render_markdown
    before_fts = db_session.scalar(text("SELECT count(*) FROM chunk_fts"))

    def render(*args):
        result = original(*args)
        with db.SessionLocal() as writer:
            current = writer.get(ArchiveJob, job.id)
            current.lease_expires_at = now() - timedelta(seconds=1)
            writer.commit()
        archive.recover_jobs()
        return result

    monkeypatch.setattr(archive, "render_markdown", render)
    archive.run_job(job.id)
    db_session.refresh(job)
    assert job.status == "failed" and job.document_id is None
    assert count(db_session, Document) == 1
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts")) == before_fts


IDEMPOTENT_ROUTES = [
    ("/api/quizzes/generate", {"count": 2}, Quiz),
    ("/api/writing/tasks/generate", {"type": "essay", "level": "cet4"}, WritingTask),
    ("/api/writing/submissions", INLINE, WritingSubmission),
]


@pytest.mark.parametrize("route,payload,model", IDEMPOTENT_ROUTES)
@pytest.mark.parametrize("key_source", ["header", "body"])
def test_idempotency_reuses_persisted_result(client, document, db_session, monkeypatch, route, payload, model, key_source):
    options = {"headers": {"Idempotency-Key": "request-1"}} if key_source == "header" else {}
    body = {**payload, **({"idempotency_key": "request-1"} if key_source == "body" else {})}
    first = client.post(route, json=body, **options)
    assert first.status_code == 200, first.text

    def forbidden(*args, **kwargs):
        pytest.fail("duplicate request must reuse its completed result")

    monkeypatch.setattr(FakeLLM, "chat", forbidden)
    with TestClient(app):
        second = client.post(route, json=body, **options)
    assert second.status_code == 200 and second.json() == first.json()
    assert count(db_session, model) == count(db_session, IdempotentRequest) == 1


@pytest.mark.parametrize("route,payload,model", IDEMPOTENT_ROUTES)
def test_concurrent_idempotent_requests_call_model_once(client, document, db_session, monkeypatch, route, payload, model):
    started, release = Event(), Event()
    original = FakeLLM.chat
    calls = []

    def slow(self, *args, **kwargs):
        calls.append(1)
        started.set()
        assert release.wait(5)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", slow)

    def send():
        return client.post(route, json=payload, headers={"Idempotency-Key": "concurrent-1"})

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(send)
        assert started.wait(5)
        second = pool.submit(send)
        release.set()
        a, b = first.result(timeout=10), second.result(timeout=10)
    assert a.status_code == b.status_code == 200, (a.text, b.text)
    assert a.json() == b.json() and len(calls) == 1
    assert count(db_session, model) == 1


def test_idempotency_key_conflicts_user_isolation_and_validation(client, document, monkeypatch):
    route = "/api/writing/tasks/generate"
    payload = {"type": "essay", "level": "cet4", "idempotency_key": "same"}
    first = client.post(route, json=payload)
    assert first.status_code == 200
    assert client.post(route, json={**payload, "topic": "changed"}).status_code == 409
    assert client.post(route, json=payload, headers={"Idempotency-Key": "different"}).status_code == 422
    assert client.post(route, json=payload, headers={"Idempotency-Key": " " * 201}).status_code == 422
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    other = client.post(route, json=payload)
    assert other.status_code == 200 and other.json()["id"] != first.json()["id"]


def test_failed_idempotent_request_can_retry(client, document, db_session, monkeypatch):
    headers = {"Idempotency-Key": "failed-request"}
    original = FakeLLM.chat
    monkeypatch.setattr(FakeLLM, "chat", lambda *args, **kwargs: "invalid json")
    assert client.post("/api/writing/tasks/generate", json={"type": "essay", "level": "cet4"}, headers=headers).status_code == 502
    assert count(db_session, WritingTask) == count(db_session, IdempotentRequest) == 0
    monkeypatch.setattr(FakeLLM, "chat", original)
    assert client.post("/api/writing/tasks/generate", json={"type": "essay", "level": "cet4"}, headers=headers).status_code == 200


def test_task_backed_submission_replays_complete_response(client, db_session, monkeypatch):
    task = client.post("/api/writing/tasks", json={
        "type": "essay", "level": "cet4", "prompt": "Write about campus life.",
    }).json()
    payload = {"task_id": task["id"], "content": INLINE["content"], "idempotency_key": "task-submission"}
    first = client.post("/api/writing/submissions", json=payload)
    assert first.status_code == 200, first.text
    monkeypatch.setattr(FakeLLM, "chat", lambda *args, **kwargs: pytest.fail("must reuse report"))
    repeated = client.post("/api/writing/submissions", json=payload)
    assert repeated.status_code == 200 and repeated.json() == first.json()
    assert repeated.json()["task"]["reference"] is None and count(db_session, WritingSubmission) == 1


def test_idempotent_inflight_timeout_preserves_original_request(client, monkeypatch):
    started, release = Event(), Event()
    original = FakeLLM.chat
    calls = []

    def slow(self, *args, **kwargs):
        calls.append(1)
        started.set()
        assert release.wait(5)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", slow)
    monkeypatch.setattr(idempotency, "WAIT_SECONDS", 0)
    payload = {"type": "essay", "level": "cet4", "idempotency_key": "pending"}
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(client.post, "/api/writing/tasks/generate", json=payload)
        assert started.wait(5)
        try:
            pending = client.post("/api/writing/tasks/generate", json=payload)
            assert pending.status_code == 409 and pending.headers["retry-after"] == "2"
        finally:
            release.set()
        completed = first.result(timeout=10)
    assert completed.status_code == 200 and len(calls) == 1
    assert client.post("/api/writing/tasks/generate", json=payload).json() == completed.json()


def test_idempotency_expired_owner_cannot_commit_duplicate_result(client, db_session, monkeypatch):
    started, release = Event(), Event()
    original = FakeLLM.chat
    calls = []

    def slow_first(self, *args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            started.set()
            assert release.wait(5)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", slow_first)
    payload = {"type": "essay", "level": "cet4", "idempotency_key": "expired"}
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(client.post, "/api/writing/tasks/generate", json=payload)
        assert started.wait(5)
        try:
            with db.SessionLocal() as writer:
                record = writer.scalar(select(IdempotentRequest))
                record.lease_expires_at = now() - timedelta(seconds=1)
                writer.commit()
            successor = client.post("/api/writing/tasks/generate", json=payload)
            assert successor.status_code == 200, successor.text
        finally:
            release.set()
        expired = first.result(timeout=10)
    assert expired.status_code == 409 and count(db_session, WritingTask) == 1
    assert client.post("/api/writing/tasks/generate", json=payload).json() == successor.json()


def test_idempotency_completion_and_business_write_roll_back_together(client, db_session):
    def fail_completion(connection, cursor, statement, parameters, context, many):
        if statement.startswith("UPDATE idempotent_requests SET") and "response=" in statement:
            raise RuntimeError("completion interrupted")

    event.listen(db.engine, "before_cursor_execute", fail_completion)
    try:
        with pytest.raises(RuntimeError, match="completion interrupted"):
            client.post("/api/writing/tasks/generate", json={"type": "essay", "level": "cet4"},
                        headers={"Idempotency-Key": "atomic-completion"})
    finally:
        event.remove(db.engine, "before_cursor_execute", fail_completion)
    assert count(db_session, WritingTask) == count(db_session, IdempotentRequest) == 0


@pytest.mark.parametrize("route,max_queries", [
    ("/api/documents", 4), ("/api/subjects", 4), ("/api/quizzes", 1), ("/api/knowledge-points", 4),
])
def test_list_queries_are_batched_and_limited(client, db_session, route, max_queries):
    for index in range(12):
        subject = Subject(name=f"Subject {index}")
        db_session.add(subject)
        db_session.flush()
        chapter = Chapter(subject_id=subject.id, name=f"Chapter {index}")
        db_session.add(chapter)
        db_session.flush()
        document = Document(title=f"Document {index}", source_type="text", status="ready",
                            subject_id=subject.id, chapter_id=chapter.id, tags=["tag"])
        quiz = Quiz(title=f"Quiz {index}")
        point = KnowledgePoint(name=f"Point {index}", subject_id=subject.id)
        db_session.add_all([document, quiz, point])
        db_session.flush()
        question = Question(quiz_id=quiz.id, ordinal=1, type="short_answer", stem="Stem", answer="Answer",
                            source_document_id=document.id)
        db_session.add(question)
        db_session.flush()
        db_session.add_all([
            Chunk(document_id=document.id, ordinal=1, text="Text"),
            KnowledgePointDocument(knowledge_point_id=point.id, document_id=document.id),
            KnowledgePointQuestion(knowledge_point_id=point.id, question_id=question.id),
            QuizAttempt(quiz_id=quiz.id, score=75),
            ArchiveJob(subject_id=subject.id, status="ready"),
        ])
    db_session.commit()
    queries = []

    def trace(connection, cursor, statement, parameters, context, many):
        if statement.lstrip().upper().startswith(("SELECT", "WITH")):
            queries.append(statement)

    event.listen(db.engine, "before_cursor_execute", trace)
    try:
        result = client.get(route, params={"limit": 7})
    finally:
        event.remove(db.engine, "before_cursor_execute", trace)
    assert result.status_code == 200 and len(result.json()) == 7, result.text
    assert len(queries) <= max_queries
    row = result.json()[0]
    if route.endswith("documents"):
        assert row["chunk_count"] == 1 and row["chapter_name"] and row["subject_name"]
    elif route.endswith("subjects"):
        assert (row["document_count"], row["chunk_count"], row["archive_count"]) == (1, 1, 1)
    elif route.endswith("quizzes"):
        assert row["question_count"] == 1 and row["last_score"] == 75
    else:
        assert len(row["document_ids"]) == len(row["chapter_ids"]) == 1 and row["subject_name"]
    assert client.get(route, params={"limit": 0}).status_code == 422
    assert client.get(route, params={"limit": 501}).status_code == 422


def test_document_filtering_happens_before_limit_with_unicode_casefold(client):
    for title, tags in [("Straße", ["wanted"]), ("STRASSE", ["other"]), ("Other", ["wanted"])]:
        client.post("/api/documents/text", json={"title": title, "tags": tags, "text": "Study text"})
    result = client.get("/api/documents", params={"q": "strasse", "tag": "wanted", "limit": 1})
    assert result.status_code == 200 and [row["title"] for row in result.json()] == ["Straße"]


def test_knowledge_sort_filter_and_limit_preserve_decayed_mastery(client, db_session):
    points = [KnowledgePoint(name=f"Straße {index}", wrong_count=index % 4,
                             review_count=index % 3, review_correct=index % 3,
                             last_activity_at=now() - timedelta(days=index * 3))
              for index in range(15)]
    db_session.add_all(points)
    db_session.commit()
    expected = sorted(points, key=lambda point: (knowledge.mastery_of(point), point.created_at, point.id))[:3]
    result = client.get("/api/knowledge-points", params={"q": "STRASSE", "limit": 3})
    assert result.status_code == 200
    assert [row["id"] for row in result.json()] == [point.id for point in expected]
    assert [row["mastery"] for row in result.json()] == [knowledge.mastery_of(point) for point in expected]


def test_vector_candidates_and_heap_are_bounded(client, document, db_session, monkeypatch):
    vector = np.array([1, 0], dtype=np.float32).tobytes()
    for index in range(80):
        db_session.add(Chunk(document_id=document["id"], ordinal=index + 100, text="No lexical overlap", embedding=vector))
    db_session.commit()
    from app.services import retrieval
    monkeypatch.setattr(retrieval, "MAX_VECTOR_CANDIDATES", 40)
    monkeypatch.setattr(embeddings, "is_available", lambda: True)
    monkeypatch.setattr(embeddings, "embed", lambda _: [vector])
    decoded = []
    original = np.frombuffer

    def frombuffer(value, **kwargs):
        decoded.append(1)
        return original(value, **kwargs)

    monkeypatch.setattr(np, "frombuffer", frombuffer)
    hits = retrieve(db_session, "unmatchedquery", k=10000)
    assert len(decoded) == 41 and len(hits) == 30
    assert all(hit.chunk.document_id == document["id"] for hit in hits)
    assert retrieve(db_session, "unmatchedquery", ["missing"]) == []
    assert retrieve(db_session, "", k=0) == []


@pytest.mark.parametrize("route", ["/api/documents/upload", "/api/ocr/preview"])
@pytest.mark.parametrize("image", [b"fake image", PNG])
def test_images_validated_before_ocr(client, monkeypatch, route, image):
    monkeypatch.setattr(limits, "MAX_IMAGE_PIXELS", 0)
    monkeypatch.setattr(ocr, "extract_items", lambda _: pytest.fail("OCR must follow validation"))
    result = client.post(route, files={"file": ("image.png", image)})
    assert result.status_code == (413 if image == PNG else 422)
    assert client.get("/api/documents").json() == []


def test_non_image_file_read_is_bounded(client, monkeypatch):
    monkeypatch.setattr(limits, "MAX_DOCUMENT_BYTES", 10)
    result = client.post("/api/documents/upload", files={"file": ("large.txt", b"x" * 11)})
    assert result.status_code == 413 and client.get("/api/documents").json() == []


@pytest.mark.parametrize("declared", [False, True])
def test_multipart_request_budget_precedes_parser(monkeypatch, declared):
    monkeypatch.setattr(limits, "MAX_DOCUMENT_BYTES", 1)
    blocks = iter([b"x" * 40000, b"x" * 40000])
    sent = []

    async def receive():
        return {"type": "http.request", "body": next(blocks), "more_body": True}

    async def send(message):
        sent.append(message)

    async def forbidden(*args):
        pytest.fail("oversized multipart must be rejected before parsing")

    scope = {"type": "http", "method": "POST", "path": "/api/documents/upload",
             "headers": [(b"content-length", b"80000")] if declared else []}
    asyncio.run(UploadBudgetMiddleware(forbidden)(scope, receive, send))
    assert sent[0]["status"] == 413


def test_pdf_page_budget_precedes_text_extraction(tmp_path, monkeypatch):
    writer = PdfWriter()
    for _ in range(3):
        writer.add_blank_page(width=100, height=100)
    path = tmp_path / "pages.pdf"
    writer.write(path)
    monkeypatch.setattr(limits, "MAX_PDF_PAGES", 2)
    monkeypatch.setattr(parsing.pdfplumber, "open", lambda _: pytest.fail("page budget must precede extraction"))
    with pytest.raises(parsing.ParseError, match="页数"):
        parsing.parse_file(path, "pdf")


@pytest.mark.parametrize("budget", ["entries", "expanded", "member", "ratio"])
def test_docx_expansion_budget_precedes_document_parser(tmp_path, monkeypatch, budget):
    path = tmp_path / "archive.docx"
    with ZipFile(path, "w", compression=ZIP_DEFLATED if budget == "ratio" else ZIP_STORED) as archive_file:
        archive_file.writestr("word/document.xml", b"x" * 1000)
        archive_file.writestr("word/other.xml", b"y" * 1000)
    overrides = {"entries": ("MAX_DOCX_ENTRIES", 1), "expanded": ("MAX_DOCX_EXPANDED_BYTES", 1000),
                 "member": ("MAX_DOCX_MEMBER_BYTES", 500), "ratio": ("MAX_DOCX_COMPRESSION_RATIO", 2)}
    monkeypatch.setattr(limits, *overrides[budget])
    monkeypatch.setattr(parsing, "Document", lambda _: pytest.fail("DOCX budget must precede parsing"))
    with pytest.raises(parsing.ParseError, match="DOCX"):
        parsing.parse_file(path, "docx")


class DownloadStream(httpx.SyncByteStream):
    def __init__(self, blocks):
        self.blocks = blocks
        self.closed = False
        self.reads = 0

    def __iter__(self):
        for block in self.blocks:
            self.reads += 1
            yield block

    def close(self):
        self.closed = True


@pytest.mark.parametrize("mode", ["declared", "stream", "gzip"])
def test_download_budget_bounds_stream_and_decompression(client, monkeypatch, mode):
    monkeypatch.setattr(limits, "MAX_DOCUMENT_BYTES", 100)
    stream = DownloadStream([gzip.compress(b"x" * 10000)] if mode == "gzip" else [b"x" * 101])
    headers = {"Content-Length": "101"} if mode == "declared" else {"Content-Encoding": "gzip"} if mode == "gzip" else {}
    monkeypatch.setattr(downloads, "resolve_target", lambda _: (httpx.URL("https://example.com"), ["93.184.216.34"]))

    def handle(self, request):
        return httpx.Response(200, request=request, headers=headers, stream=stream)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    result = client.post("/api/documents/ingest-url", json={"url": "https://example.com"})
    assert result.status_code == 413, result.text
    assert stream.closed and (stream.reads == 0 if mode == "declared" else stream.reads == 1)
    assert client.get("/api/documents").json() == []


def test_bounded_download_preserves_valid_compressed_content(monkeypatch):
    body = b"Valid content" * 100
    response = httpx.Response(200, headers={"content-encoding": "gzip"}, stream=DownloadStream([gzip.compress(body)]))
    try:
        assert downloads._read_bounded(response) == body
    finally:
        response.close()


def test_existing_database_gets_versions_and_archive_leases(client, db_session):
    db_session.add_all([KnowledgePoint(name="Legacy point"), UserWord(word="legacy")])
    db_session.commit()
    with db.engine.begin() as connection:
        connection.execute(text("DROP INDEX ix_archive_jobs_lease_expires_at"))
        for table, columns in {
            "review_items": ["version"], "knowledge_points": ["version"], "user_words": ["version"],
            "archive_jobs": ["lease_token", "lease_expires_at", "heartbeat_at"],
        }.items():
            for column in columns:
                connection.execute(text(f"ALTER TABLE {table} DROP COLUMN {column}"))
    db.init_db()
    db.init_db()
    with db.engine.connect() as connection:
        for table in ("review_items", "knowledge_points", "user_words"):
            assert "version" in {column["name"] for column in inspect(connection).get_columns(table)}
        assert connection.scalar(text("SELECT version FROM user_words")) == 1
        assert connection.scalar(text("SELECT version FROM knowledge_points")) == 1
        assert {"lease_token", "lease_expires_at", "heartbeat_at"} <= {
            column["name"] for column in inspect(connection).get_columns("archive_jobs")}
