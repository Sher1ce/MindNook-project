import json

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.llm import LLMError
from app.models import Chapter, Chunk, Course, CourseLesson, Document, Subject
from app.models.auth_models import AuthAccount
from app.services.materials import classify, document_ingest, documents
from app.services.platform import user_llm_secrets
from app.services.platform.auth_context import bind_user_context, current_user_id
from test_documents import pdf_bytes


@pytest.fixture
def catalog(db_session):
    subject = Subject(user_id="local", name="Elasticity")
    other = Subject(user_id="local", name="Chemistry")
    foreign = Subject(user_id="other", name="Foreign Subject")
    db_session.add_all([subject, other, foreign])
    db_session.flush()
    chapter = Chapter(user_id="local", subject_id=subject.id, name="Stress concentration")
    course = Course(user_id="local", subject_id=subject.id, title="Solid Mechanics")
    foreign_course = Course(user_id="other", subject_id=subject.id, title="Solid Mechanics")
    db_session.add_all([chapter, course, foreign_course])
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, title=chapter.name, order_index=2)
    foreign_lesson = CourseLesson(user_id="other", course_id=course.id, title="Private lesson", order_index=3)
    db_session.add_all([lesson, foreign_lesson])
    db_session.commit()
    return subject, other, foreign, chapter, course, lesson


def note(client, title, body, **extra):
    response = client.post("/api/documents/text", json={"title": title, "text": body, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def detail(client, identifier):
    response = client.get(f"/api/documents/{identifier}")
    assert response.status_code == 200, response.text
    return response.json()


def block_model(monkeypatch):
    monkeypatch.setattr(classify, "get_llm", lambda: pytest.fail("意外调用模型"))


def test_pdf_default_matches_extracted_text_and_recommends_without_writing_links(
        client, db_session, catalog, monkeypatch):
    block_model(monkeypatch)
    subject, _, _, chapter, course, lesson = catalog
    response = client.post("/api/documents/upload",
                           files={"file": ("Solid Mechanics lesson-02.pdf", pdf_bytes(), "application/pdf")})
    assert response.status_code == 200, response.text
    document = response.json()
    assert document["status"] == "ready" and document["subject_id"] == subject.id
    assert document["chapter_id"] is None
    suggestion = document["classification"]
    assert suggestion["auto"] and suggestion["chapter_id"] == chapter.id
    assert suggestion["course_recommendation"]["course_id"] == course.id
    assert suggestion["course_recommendation"]["lesson_id"] == lesson.id
    assert suggestion["course_recommendation"]["course_title"] == course.title
    assert detail(client, document["id"])["classification"] == suggestion
    db_session.refresh(course)
    db_session.refresh(lesson)
    assert course.source_document_ids == lesson.attached_document_ids == []
    db_session.delete(chapter)
    db_session.delete(course)
    db_session.commit()
    refreshed = detail(client, document["id"])["classification"]
    assert refreshed["chapter_id"] is refreshed["course_recommendation"] is None


def test_ambiguous_notes_opt_out_and_explicit_scope(client, catalog, monkeypatch):
    block_model(monkeypatch)
    subject, other, foreign, chapter, _, _ = catalog
    ambiguous = note(client, "课堂随记", "Chemistry and Elasticity")
    assert ambiguous["subject_id"] is None
    assert ambiguous["classification"]["needs_confirmation"] is True
    skipped = note(client, "Elasticity", "Stress concentration", auto_classify=False)
    assert skipped["subject_id"] is skipped["classification"] is None
    duplicate = client.post("/api/documents/text", json={
        "title": "Elasticity", "text": "Stress concentration", "subject_id": other.id,
    })
    assert duplicate.status_code == 409
    assert detail(client, skipped["id"])["subject_id"] is None
    assigned = note(client, "Elasticity", "Stress concentration at a notch", subject_id=other.id)
    assert assigned["subject_id"] == other.id and assigned["classification"]["chapter_id"] is None
    assert assigned["classification"]["course_recommendation"] is None
    pinned = note(client, "Chemistry", "Chemistry", chapter_id=chapter.id, auto_classify=True)
    assert [pinned[key] for key in ("subject_id", "chapter_id")] == [subject.id, chapter.id]
    assert pinned["classification"]["auto"] is False
    unmatched = note(client, "Elasticity 第3讲", "课堂随记")
    assert unmatched["classification"]["course_recommendation"] is None
    assert foreign.id not in {item["id"] for item in ambiguous["classification"]["candidates"]["subjects"]}
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get(f"/api/documents/{pinned['id']}").status_code == 404


def test_model_opt_in_uses_bounded_owner_context_and_low_confidence_is_read_only(
        client, catalog, monkeypatch):
    subject, _, foreign, chapter, course, _ = catalog
    calls = []

    class Model:
        def chat_once(self, messages, **settings):
            calls.append(messages)
            assert current_user_id() == "local"
            assert sum(len(message["content"].encode()) for message in messages) <= 8192
            payload = json.loads(messages[1]["content"])
            assert foreign.id not in {row["id"] for row in payload["subjects"]}
            assert "PRIVATE_END" not in payload["text"]
            return json.dumps({"subject_id": subject.id, "chapter_id": chapter.id, "confidence": 0.5,
                               "reason": "PRIVATE_MODEL_TEXT"})

    monkeypatch.setattr(classify, "get_llm", Model)
    document = note(client, "Solid Mechanics 笔记", "待核对。 " * 1500 + "PRIVATE_END", auto_classify=True)
    assert len(calls) == 1
    assert document["subject_id"] is document["chapter_id"] is None
    assert document["classification"]["needs_confirmation"]
    assert document["classification"]["chapter_id"] == chapter.id
    assert document["classification"]["course_recommendation"]["course_id"] == course.id
    assert "PRIVATE_MODEL_TEXT" not in json.dumps(document)
    answer = note(client, "Elasticity 参考答案", "Stress concentration", auto_classify=True)
    assert answer["subject_id"] == subject.id and len(calls) == 1


def test_unavailable_model_does_not_fail_index(client, monkeypatch, catalog):
    def unavailable():
        raise LLMError("offline")

    monkeypatch.setattr(classify, "get_llm", unavailable)
    document = note(client, "课堂摘录", "等待整理的课程内容", auto_classify=True)
    assert document["status"] == "ready" and document["chunk_count"] > 0
    assert document["subject_id"] is None and document["classification"]["degraded"]


@pytest.mark.parametrize("index_completed", [False, True])
def test_recovery_preserves_pending_classification_without_duplicate_index(
        client, db_session, catalog, monkeypatch, index_completed):
    block_model(monkeypatch)
    queued = []
    monkeypatch.setattr(document_ingest, "enqueue_background_index", lambda identifier, **kwargs: queued.append(identifier))
    response = client.post("/api/documents/upload", data={"background": "true"},
                           files={"file": ("Elasticity #2.md", b"# Stress concentration\nA local note.")})
    assert response.status_code == 200, response.text
    upload = response.json()
    identifier = upload["id"]
    assert upload["status"] == "processing" and upload["classification"] is None
    assert queued.pop() == identifier
    stored = db_session.get(Document, identifier)
    assert stored.ingest_classification_mode == "local"
    if index_completed:
        documents.index_document(db_session, stored)
        before = set(db_session.scalars(select(Chunk.id).where(Chunk.document_id == identifier)))
        assert detail(client, identifier)["status"] == "processing"
    assert document_ingest.recover_processing_documents() == 1 and queued == [identifier]
    document_ingest._run_background_index(queued.pop())
    completed = detail(client, identifier)
    assert completed["status"] == "ready" and completed["subject_id"] == catalog[0].id
    assert completed["classification"]["chapter_id"] == catalog[3].id
    if index_completed:
        assert before == set(db_session.scalars(select(Chunk.id).where(Chunk.document_id == identifier)))
    assert document_ingest.recover_processing_documents() == 0


def test_manual_edit_while_worker_classifies_wins(client, db_session, catalog, monkeypatch):
    subject, other, _, _, _, _ = catalog
    monkeypatch.setattr(document_ingest, "enqueue_background_index", lambda *args, **kwargs: None)
    upload = client.post("/api/documents/upload", data={"background": "true", "auto_classify": "true"},
                         files={"file": ("note.txt", b"Unassigned note")}).json()
    identifier = upload["id"]

    class Model:
        def chat_once(self, messages, **settings):
            changed = client.patch(f"/api/documents/{identifier}", json={"subject_id": other.id})
            assert changed.status_code == 200, changed.text
            return json.dumps({"subject_id": subject.id, "confidence": 0.99})

    monkeypatch.setattr(classify, "get_llm", Model)
    document_ingest._run_background_index(identifier)
    result = detail(client, identifier)
    assert result["subject_id"] == other.id and result["classification"] is None
    assert db_session.scalar(select(func.count()).select_from(Chunk).where(Chunk.document_id == identifier)) == 1


def test_recovered_model_job_resolves_owner_and_handles_missing_upload(
        db_session, catalog, monkeypatch):
    foreign = catalog[2]
    db_session.add(AuthAccount(user_id="other", username="test_other", display_name="Test user", password_hash="unused"))
    db_session.commit()
    monkeypatch.setattr(get_settings(), "auth_enabled", True)
    seen = []

    class Model:
        def chat_once(self, messages, **settings):
            assert current_user_id() == "other"
            payload = json.loads(messages[1]["content"])
            assert [row["id"] for row in payload["subjects"]] == [foreign.id]
            return json.dumps({"subject_id": foreign.id, "confidence": 0.9})

    monkeypatch.setattr(user_llm_secrets, "build_user_llm_override", lambda db, user_id: seen.append(user_id))
    monkeypatch.setattr(classify, "get_llm", Model)
    enqueued = []
    monkeypatch.setattr(document_ingest, "enqueue_background_index", lambda identifier: enqueued.append(identifier))
    with bind_user_context("other"):
        saved = documents.new_document(db_session, title="Unassigned", source_type="txt")
        saved.ingest_classification_mode = "model"
        documents.save_for_background_index(db_session, saved, b"Course notes without a name", ".txt")
        missing = documents.new_document(db_session, title="Missing", source_type="txt")
        missing.ingest_classification_mode = "model"
        db_session.add(missing)
        db_session.commit()

    assert document_ingest.recover_processing_documents() == 1 and enqueued == [saved.id]
    with bind_user_context("local"):
        document_ingest._run_background_index(enqueued.pop())
        assert current_user_id() == "local"
    db_session.refresh(saved)
    db_session.refresh(missing)
    assert saved.subject_id == foreign.id and seen == ["other"]
    assert missing.status == "failed" and "原文件缺失" in missing.error
