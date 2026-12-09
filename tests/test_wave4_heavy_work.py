from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event

import pytest
from sqlalchemy import select

from app.llm import FakeLLM
from app.models import Course, Document
from app.services.agent import ai_tools
from app.services.materials import document_ingest, documents, papers
from app.services.platform import heavy_work
from app.services.teaching import course_bootstrap, course_generation
from test_documents import pdf_bytes


@contextmanager
def held_slot(operation):
    entered, release = Event(), Event()

    def hold():
        with heavy_work.heavy_work_slot(operation):
            entered.set()
            assert release.wait(10)

    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(hold)
        try:
            assert entered.wait(5)
            yield
        finally:
            release.set()
            running.result(timeout=5)


def assert_busy(response):
    assert response.status_code == 503, response.text
    assert response.headers["Retry-After"] == "2"
    assert "重试" in response.json()["detail"]


def upload_pdf(client, **data):
    return client.post("/api/documents/upload", data=data, files={"file": ("fixture.pdf", pdf_bytes())})


def test_pdf_ingest_repair_and_render_share_admission(client, db_session, tmp_path):
    initial = upload_pdf(client).json()
    assert initial["status"] == "ready"
    endpoint = f"/api/documents/{initial['id']}"
    with held_slot(heavy_work.COURSE_WORK):
        assert_busy(upload_pdf(client))
        for action in ("reindex", "reparse", "repair-weak-pages"):
            assert_busy(client.post(f"{endpoint}/{action}", json={"page_numbers": [1]}))
        for action in ("weak-pages", "pages/1/image"):
            assert_busy(client.get(f"{endpoint}/{action}"))
        assert client.get(endpoint).json()["status"] == "ready"
        assert list(db_session.scalars(select(Document.id))) == [initial["id"]]
        assert len(list((tmp_path / "data" / "uploads").glob("*.pdf"))) == 1
        path, = (tmp_path / "data" / "uploads").glob("*.pdf")
        with pytest.raises(heavy_work.HeavyWorkBusy):
            papers.parse_source(path, "pdf")

    repaired = client.post(f"{endpoint}/repair-weak-pages", json={"page_numbers": [1]})
    assert repaired.status_code == 200
    assert upload_pdf(client).json()["status"] == "ready"


def test_background_pdf_retries_in_place_with_ingest_options(client, monkeypatch):
    busy, finished = Event(), Event()
    settings = []
    original_worker = document_ingest._run_background_index
    original_index = documents.index_document
    monkeypatch.setattr(document_ingest, "RETRY_AFTER_SECONDS", 0.1)

    def observe_worker(identifier, ai_enhance=False):
        complete = original_worker(identifier, ai_enhance)
        (finished if complete else busy).set()
        return complete

    def observe_index(*args, ai_enhance=False, **kwargs):
        settings.append(ai_enhance)
        # This test exercises admission and context transfer with a local PDF.
        return original_index(*args, **kwargs)

    monkeypatch.setattr(document_ingest, "_run_background_index", observe_worker)
    monkeypatch.setattr(documents, "index_document", observe_index)
    with held_slot(heavy_work.COURSE_WORK):
        queued = upload_pdf(client, background="true", ai_enhance="true")
        assert queued.status_code == 200
        assert queued.json()["status"] == "processing"
        identifier = queued.json()["id"]
        assert busy.wait(5)
        current = client.get(f"/api/documents/{identifier}").json()
        assert current["status"] == "processing"
        assert current["error"] is None

    assert finished.wait(5)
    current = client.get(f"/api/documents/{identifier}").json()
    assert current["status"] == "ready" and current["chunk_count"] > 0
    assert len(settings) >= 2 and all(settings)


def test_course_http_and_agent_worker_share_admission(client, document, monkeypatch):
    payload = {"document_ids": [document["id"]], "request_id": "already-created"}
    generated = client.post("/api/courses/generate", json=payload)
    assert generated.status_code == 200
    course = generated.json()
    base = f"/api/courses/{course['id']}"
    lesson_id = course["lessons"][0]["id"]
    entered, release = Event(), Event()
    original = course_bootstrap._general_course_plan

    def block_model(body, deadline, **kwargs):
        assert 100 < course_generation.time_left(deadline) < 120
        entered.set()
        assert release.wait(10)
        return original(body, deadline, offline=True)

    monkeypatch.setattr(course_bootstrap, "_general_course_plan", block_model)
    args = {"title": "课程任务", "goal": "学会课程核心知识"}
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(ai_tools.call, "create_study_course", args, user_id="local")
        try:
            assert entered.wait(5)
            assert_busy(client.post("/api/courses/generate", json={"title": "另一门课"}))
            assert_busy(client.post("/api/courses/generate", json={"document_ids": [document["id"]]}))
            assert_busy(client.post("/api/courses/bootstrap", json={"title": "冷启动"}))
            assert_busy(client.post(f"{base}/regenerate"))
            assert_busy(client.post(f"{base}/lessons/{lesson_id}/regenerate"))
            assert_busy(upload_pdf(client))
            saved = client.post("/api/courses/generate", json=payload)
            assert saved.json()["id"] == course["id"]
            result = ai_tools.call("create_study_course", args, user_id="local")
            assert result["reason_code"] == "UNAVAILABLE" and result["retryable"] is True
        finally:
            release.set()
        assert running.result(timeout=5)["status"] == "ok"
    assert client.post("/api/courses/bootstrap", json={"title": "释放后"}).status_code == 200


def test_course_deadline_returns_retryable_timeout_without_writing(client, document, db_session, monkeypatch):
    clock = [100.0]
    requests = []
    original = FakeLLM.chat_once

    def late_model(self, *args, timeout, **kwargs):
        requests.append(timeout)
        if len(requests) == 2:
            clock[0] += 120
        return original(self, *args, timeout=timeout, **kwargs)

    monkeypatch.setattr(course_generation, "monotonic", lambda: clock[0])
    monkeypatch.setattr(FakeLLM, "chat_once", late_model)
    payload = {"document_ids": [document["id"]], "request_id": "budgeted"}
    response = client.post("/api/courses/generate", json=payload)
    assert response.status_code == 504 and "重试" in response.json()["detail"]
    assert requests == [119.75, 119.75]
    assert db_session.scalars(select(Course.id)).all() == []
    assert client.post("/api/courses/generate", json=payload).status_code == 200


def test_agent_timeout_keeps_admission_until_worker_exits(client, db_session, monkeypatch):
    entered, release, finished = Event(), Event(), Event()
    plan = course_bootstrap._general_course_plan
    execute = ai_tools._execute

    def slow_plan(body, deadline, **kwargs):
        entered.set()
        assert release.wait(5)
        return plan(body, deadline, offline=True)

    def observe_worker(*args, **kwargs):
        try:
            return execute(*args, **kwargs)
        finally:
            finished.set()

    monkeypatch.setattr(course_bootstrap, "_general_course_plan", slow_plan)
    monkeypatch.setattr(ai_tools, "_execute", observe_worker)
    args = {"title": "超时建课", "goal": "生成练习路线"}
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(ai_tools.call, "create_study_course", args, user_id="local", timeout=2)
        try:
            assert entered.wait(5)
            result = running.result(timeout=5)
            assert result["reason_code"] == "TIMEOUT" and result["retryable"] is True
            assert_busy(client.post("/api/courses/bootstrap", json={"title": "仍满载"}))
        finally:
            release.set()
    assert finished.wait(5)
    assert db_session.scalars(select(Course.id)).all() == []
    assert client.post("/api/courses/bootstrap", json={"title": "结束后重试"}).status_code == 200


def test_nested_sync_admission_releases_slot_on_exception():
    with pytest.raises(ValueError), heavy_work.heavy_work_slot(heavy_work.PDF_WORK):
        with heavy_work.heavy_work_slot(heavy_work.PDF_WORK):
            raise ValueError("processing failed")
    with held_slot(heavy_work.COURSE_WORK):
        with pytest.raises(heavy_work.HeavyWorkBusy):
            with heavy_work.heavy_work_slot(heavy_work.PDF_WORK):
                pytest.fail("another thread already holds the slot")
