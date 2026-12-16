"""Regression coverage for backend P1 query, resource limit, and migration findings."""
import asyncio
from contextvars import copy_context
from datetime import timedelta
import gzip
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import httpx
import numpy as np
from pypdf import PdfWriter
import pytest
from sqlalchemy import event, inspect, text

from app import db
from app.models import (
    ArchiveJob, Chapter, Chunk, Document, KnowledgePoint,
    KnowledgePointDocument, KnowledgePointQuestion, Question, Quiz, QuizAttempt,
    Subject, UserWord, now,
)
from app.request_limits import UploadBudgetMiddleware
from app.services.materials import downloads, embeddings, ocr, parsing
from app.services.knowledge import knowledge
from app.services.platform import limits, user_llm_secrets
from app.services.platform.auth_context import bind_user_context
from app.services.materials.retrieval import retrieve
from test_ocr import PNG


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


@pytest.mark.parametrize("configured", [False, True])
def test_request_provider_config_is_lazy_and_shared_across_copied_contexts(client, monkeypatch, configured):
    reads = []
    override = user_llm_secrets.UserLLMOverride(api_key="test-key") if configured else None
    monkeypatch.setattr(user_llm_secrets, "build_user_llm_override", lambda db, uid: reads.append(uid) or override)
    resolver = user_llm_secrets.resolve_effective_llm_config
    with bind_user_context("local", "admin", llm_override=user_llm_secrets.RequestLLMOverride("local")):
        copied = copy_context()
        assert reads == []
        assert copied.run(resolver).source == ("personal" if configured else "none")
        assert resolver().source == ("personal" if configured else "none")
    with bind_user_context("other", "admin", llm_override=user_llm_secrets.RequestLLMOverride("other")):
        resolver()
    assert reads == ["local", "other"]


def test_knowledge_sort_filter_and_limit_use_status_with_legacy_display(client, db_session):
    points = [KnowledgePoint(name=f"Straße {index}", wrong_count=index % 4,
                             review_count=index % 3, review_correct=index % 3,
                             last_activity_at=now() - timedelta(days=index * 3))
              for index in range(15)]
    db_session.add_all(points)
    db_session.commit()
    expected = sorted(points, key=lambda point: (point.created_at, point.id))[:3]
    result = client.get("/api/knowledge-points", params={"q": "STRASSE", "limit": 3})
    assert result.status_code == 200
    assert [row["id"] for row in result.json()] == [point.id for point in expected]
    assert [row["mastery"] for row in result.json()] == [knowledge.mastery_of(point) for point in expected]


def test_vector_candidates_and_heap_are_bounded(client, document, db_session, monkeypatch):
    vector = np.array([1, 0], dtype=np.float32).tobytes()
    for index in range(80):
        db_session.add(Chunk(document_id=document["id"], ordinal=index + 100, text="No lexical overlap", embedding=vector))
    db_session.commit()
    from app.services.materials import retrieval
    monkeypatch.setattr(retrieval, "VECTOR_BATCH_SIZE", 40)
    monkeypatch.setattr(embeddings, "is_available", lambda: True)
    monkeypatch.setattr(embeddings, "embed", lambda _: [vector])
    decoded = []
    original = np.frombuffer

    def frombuffer(value, **kwargs):
        decoded.append(len(value) // len(vector))
        return original(value, **kwargs)

    monkeypatch.setattr(np, "frombuffer", frombuffer)
    hits = retrieve(db_session, "unmatchedquery", k=10000)
    assert decoded == [1, 40, 40] and len(hits) == 30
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
