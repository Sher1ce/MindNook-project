import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app import db
from app.llm import FakeLLM, LLMError, LLMNotConfigured
from app.models import Chunk, Document, PaperAnalysis, Question, Quiz
from app.schemas.paper_schemas import PaperQuestionsIn
from app.services.materials import papers
from app.services.materials.parsing import ParseError


@pytest.fixture
def paper_document(client):
    path = next((Path(__file__).resolve().parents[1] / "samples").rglob("*.pdf"))
    result = client.post("/api/documents/upload", files={
        "file": (path.name, path.read_bytes(), "application/pdf"),
    })
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "ready"
    return result.json()


@pytest.fixture
def analysis(client, paper_document):
    result = client.post("/api/papers/analyze", json={"document_id": paper_document["id"]})
    assert result.status_code == 200, result.text
    return result.json()


def test_analyze_pdf_and_reload(client, analysis, paper_document):
    assert analysis["document_id"] == paper_document["id"]
    assert analysis["source_url"] == f"/api/documents/{paper_document['id']}/raw"
    assert set(analysis["analysis"]) == {
        "research_question", "methods", "data_and_experiments", "main_findings",
        "limitations", "reproducibility", "glossary", "key_formulas",
    }
    assert analysis["quiz_id"] is None
    assert client.get(f"/api/papers/{analysis['id']}").json() == analysis


@pytest.mark.parametrize("body", [{}, {"url": " "}, {"document_id": ""},
                                 {"url": "https://example.com", "document_id": "d"}])
def test_analyze_requires_exactly_one_source(client, body):
    assert client.post("/api/papers/analyze", json=body).status_code == 422


@pytest.mark.parametrize("url", ["file:///secret", "https://[", "http://127.0.0.1/paper",
                                "http://169.254.169.254/latest/meta-data"])
def test_url_uses_shared_download_validation(client, url):
    response = client.post("/api/papers/analyze", json={"url": url})
    assert response.status_code == 422, response.text


def test_url_import_reuses_existing_source(client, db_session, monkeypatch):
    calls = []
    url = "https://papers.example/study"

    def download(value):
        calls.append(value)
        return httpx.Response(200, text="<html><title>研究论文</title><article>" +
                              "研究方法与实验结果说明。" * 60 + "</article></html>",
                              request=httpx.Request("GET", value))

    monkeypatch.setattr(papers, "download", download)
    for _ in range(2):
        response = client.post("/api/papers/analyze", json={"url": url})
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["source_url"] == url and data["title"] == "研究论文"
        assert data["warnings"]
    assert calls == [url]
    assert db_session.scalar(select(func.count()).select_from(Document)) == 1


def test_url_pdf_detection_without_extension(client, monkeypatch):
    path = next((Path(__file__).resolve().parents[1] / "samples").rglob("*.pdf"))
    monkeypatch.setattr(papers, "download", lambda url: httpx.Response(
        200, content=path.read_bytes(), headers={"content-type": "application/pdf"},
        request=httpx.Request("GET", url)))
    result = client.post("/api/papers/analyze", json={"url": "https://papers.example/download?id=5"})
    assert result.status_code == 200, result.text
    document = client.get(f"/api/documents/{result.json()['document_id']}").json()
    assert document["source_type"] == "pdf" and document["status"] == "ready"


@pytest.mark.parametrize("error,status,phrase", [
    (ParseError("bad PDF"), 422, "解析失败"),
    (httpx.ConnectError("offline"), 502, "下载失败"),
    (httpx.ReadTimeout("slow"), 504, "超时"),
])
def test_source_failure_is_actionable_and_has_no_partial_record(client, db_session, monkeypatch,
                                                               error, status, phrase):
    def fail(url):
        raise error

    monkeypatch.setattr(papers, "download_source", fail)
    response = client.post("/api/papers/analyze", json={"url": "https://papers.example/bad"})
    assert response.status_code == status, response.text
    assert phrase in response.json()["detail"]
    assert db_session.scalar(select(func.count()).select_from(PaperAnalysis)) == 0
    assert db_session.scalar(select(func.count()).select_from(Document)) == 0


def test_failed_or_unsupported_document(client, document, paper_document, db_session):
    assert client.post("/api/papers/analyze", json={"document_id": document["id"]}).status_code == 422
    stored = db_session.get(Document, paper_document["id"])
    stored.status = "failed"
    db_session.commit()
    response = client.post("/api/papers/analyze", json={"document_id": stored.id})
    assert response.status_code == 422 and "尚未解析" in response.json()["detail"]


def test_analysis_repairs_invalid_json(client, paper_document, monkeypatch):
    original = FakeLLM.chat
    calls = []

    def chat(self, messages, **kwargs):
        calls.append(messages)
        return "{}" if len(calls) == 1 else original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", chat)
    response = client.post("/api/papers/analyze", json={"document_id": paper_document["id"]})
    assert response.status_code == 200 and len(calls) == 2
    assert len(calls[1]) == 4
    payload = json.loads(calls[0][1]["content"])
    assert payload["sources"][0]["document_id"] == paper_document["id"]


@pytest.mark.parametrize("error,status,phrase", [
    ("{}", 502, "格式不完整"), (LLMError("service failure"), 502, "生成失败"),
    (LLMNotConfigured("请配置模型密钥"), 503, "配置"),
    (TimeoutError("slow"), 504, "超时"),
])
def test_model_failure_keeps_source(client, paper_document, db_session, monkeypatch, error, status, phrase):
    def chat(*args, **kwargs):
        if isinstance(error, Exception):
            raise error
        return error

    monkeypatch.setattr(FakeLLM, "chat", chat)
    response = client.post("/api/papers/analyze", json={"document_id": paper_document["id"]})
    assert response.status_code == status, response.text
    assert phrase in response.json()["detail"]
    assert db_session.scalar(select(func.count()).select_from(PaperAnalysis)) == 0
    assert client.get(f"/api/documents/{paper_document['id']}").json()["status"] == "ready"


@pytest.mark.parametrize("count", [3, 4, 5])
def test_checks_preview_save_retry_and_shared_grading(client, analysis, count, monkeypatch):
    path = f"/api/papers/{analysis['id']}/questions"
    preview = client.post(path, json={"count": count})
    assert preview.status_code == 200, preview.text
    items = preview.json()["questions"]
    assert len(items) == count and preview.json()["quiz"] is None
    assert client.get("/api/quizzes").json() == []
    for item in items:
        assert item["source_document_id"] == analysis["document_id"] and item["source_quote"]

    # Saving the preview reuses exactly these questions without calling the model.
    original = FakeLLM.chat
    monkeypatch.setattr(FakeLLM, "chat", lambda *args, **kwargs: pytest.fail("unexpected generation"))
    saved = client.post(path, json={"count": count, "save_as_quiz": True}).json()
    assert saved["questions"] == items
    quiz = saved["quiz"]
    assert len(quiz["questions"]) == count
    assert all("answer" not in item for item in quiz["questions"])
    assert client.post(path, json={"count": count, "save_as_quiz": True}).json()["quiz"]["id"] == quiz["id"]
    assert len(client.get("/api/quizzes").json()) == 1
    assert client.get(f"/api/papers/{analysis['id']}").json()["quiz_id"] == quiz["id"]
    monkeypatch.setattr(FakeLLM, "chat", original)
    answers = [{"question_id": question["id"], "answer": item["answer"]}
               for question, item in zip(quiz["questions"], items)]
    result = client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": answers})
    assert result.status_code == 200, result.text
    assert result.json()["score"] == 100


@pytest.mark.parametrize("count", [2, 6])
def test_checks_count_validation(client, analysis, count):
    assert client.post(f"/api/papers/{analysis['id']}/questions", json={"count": count}).status_code == 422


def test_checks_reject_fabricated_quotes(client, analysis, monkeypatch):
    original = FakeLLM.chat

    def forged(self, *args, **kwargs):
        items = json.loads(original(self, *args, **kwargs))
        items[0]["source_quote"] = "伪造的论文实验结果，原文没有该句"
        return json.dumps(items)

    monkeypatch.setattr(FakeLLM, "chat", forged)
    result = client.post(f"/api/papers/{analysis['id']}/questions", json={"save_as_quiz": True})
    assert result.status_code == 502, result.text
    assert client.get("/api/quizzes").json() == []


def test_save_analysis_as_subject_note(client, analysis):
    subject = client.post("/api/subjects", json={"name": "论文阅读"}).json()
    source = analysis["source_url"]
    response = client.post("/api/documents/text", json={
        "title": f"论文分析：{analysis['title']}", "text": f"原文链接：{source}\n{analysis['analysis']['methods']}",
        "tags": ["论文分析"], "source_url": source, "subject_id": subject["id"],
    })
    assert response.status_code == 200, response.text
    note = response.json()
    assert note["source_type"] == "text" and note["status"] == "ready"
    assert note["source_url"] == source and note["subject_id"] == subject["id"]
    assert note["tags"] == ["论文分析"]
    assert client.get("/api/documents", params={"tag": "论文分析"}).json()[0]["id"] == note["id"]


def test_deleted_source_preserves_analysis_but_blocks_new_checks(client, analysis):
    assert client.delete(f"/api/documents/{analysis['document_id']}").status_code == 200
    detail = client.get(f"/api/papers/{analysis['id']}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["document_id"] is None
    result = client.post(f"/api/papers/{analysis['id']}/questions", json={})
    assert result.status_code == 422 and "已删除" in result.json()["detail"]


def test_ownership(client, analysis, paper_document, db_session):
    db_session.get(PaperAnalysis, analysis["id"]).user_id = "other"
    db_session.get(Document, paper_document["id"]).user_id = "other"
    db_session.commit()
    assert client.get(f"/api/papers/{analysis['id']}").status_code == 404
    assert client.post(f"/api/papers/{analysis['id']}/questions", json={}).status_code == 404
    assert client.post("/api/papers/analyze", json={"document_id": paper_document["id"]}).status_code == 404


def test_long_paper_context_is_bounded_and_samples_conclusion(client, document, db_session):
    stored = db_session.get(Document, document["id"])
    for index in range(100):
        db_session.add(Chunk(document_id=stored.id, ordinal=index + 100,
                             text=f"论文片段{index}" + "论" * 1000, locator=f"p.{index}"))
    db_session.commit()
    hits, truncated = papers.source_hits(db_session, stored)
    assert truncated
    assert sum(len(hit.chunk.text) for hit in hits) <= papers.MAX_CONTEXT_CHARS
    assert hits[-1].chunk.locator == "p.99"


def test_concurrent_quiz_saves_share_one_quiz(client, analysis, db_session, monkeypatch):
    barrier = Barrier(2)
    original = papers.quiz_service.generate_questions

    def generate(*args):
        result = original(*args)
        barrier.wait(timeout=10)
        return result

    monkeypatch.setattr(papers.quiz_service, "generate_questions", generate)

    def save():
        with db.SessionLocal() as session:
            record = session.get(PaperAnalysis, analysis["id"])
            return papers.questions(session, record, PaperQuestionsIn(save_as_quiz=True))["quiz"].id

    with ThreadPoolExecutor(max_workers=2) as workers:
        a, b = list(workers.map(lambda _: save(), range(2)))
    assert a == b
    assert db_session.scalar(select(func.count()).select_from(Quiz)) == 1
    assert db_session.scalar(select(func.count()).select_from(Question)) == 4


def test_bounded_work_timeout_and_busy_do_not_write(client, monkeypatch):
    started, release = Event(), Event()

    def slow():
        started.set()
        release.wait(timeout=5)

    try:
        with pytest.raises(HTTPException) as error:
            papers.bounded_call(slow, 0.02)
        assert error.value.status_code == 504 and started.is_set()
    finally:
        release.set()
    with pytest.raises(HTTPException) as error:
        papers.bounded_call(lambda: None, 0)
    assert error.value.status_code == 504


# ---------- F1 验收 P-B：下载与解析分离预算 ----------

def test_url_slow_parse_uses_separate_parse_budget(client, monkeypatch):
    """P-B：解析不再挤占 30s 下载预算——慢解析（>下载预算、<解析预算）不再 504。"""
    path = next((Path(__file__).resolve().parents[1] / "samples").rglob("*.pdf"))
    monkeypatch.setattr(papers, "download", lambda value: httpx.Response(
        200, content=path.read_bytes(), headers={"content-type": "application/pdf"},
        request=httpx.Request("GET", value)))
    monkeypatch.setattr(papers, "DOWNLOAD_BUDGET", 0.5)
    monkeypatch.setattr(papers, "PARSE_BUDGET", 20.0)
    real_parse = papers.parse_source

    def slow_parse(p, source_type):
        time.sleep(1.2)  # 超过下载预算（0.5s），但在解析预算（20s）内
        return real_parse(p, source_type)

    monkeypatch.setattr(papers, "parse_source", slow_parse)
    result = client.post("/api/papers/analyze", json={"url": "https://papers.example/paper.pdf"})
    assert result.status_code == 200, result.text
    assert result.json()["title"]


def test_url_parse_beyond_parse_budget_times_out(client, db_session, monkeypatch):
    """P-B：解析超过自身预算仍 504，且不写入任何 Document/Analysis 记录。"""
    path = next((Path(__file__).resolve().parents[1] / "samples").rglob("*.pdf"))
    monkeypatch.setattr(papers, "download", lambda value: httpx.Response(
        200, content=path.read_bytes(), headers={"content-type": "application/pdf"},
        request=httpx.Request("GET", value)))
    monkeypatch.setattr(papers, "PARSE_BUDGET", 0.5)

    def slow_parse(p, source_type):
        time.sleep(1.0)
        raise AssertionError("解析超预算后不应继续")

    monkeypatch.setattr(papers, "parse_source", slow_parse)
    result = client.post("/api/papers/analyze", json={"url": "https://papers.example/slow.pdf"})
    assert result.status_code == 504, result.text
    assert "超时" in result.json()["detail"]
    assert db_session.scalar(select(func.count()).select_from(Document)) == 0
    assert db_session.scalar(select(func.count()).select_from(PaperAnalysis)) == 0
