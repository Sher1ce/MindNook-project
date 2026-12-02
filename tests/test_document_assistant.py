import json

import pytest
from sqlalchemy import select, text

from app.models.curation_models import DocumentVersion, active_chunk
from app.models import Chunk, Document
from app.services.materials import document_assistant
from app.services.materials.retrieval import retrieve


def ingest(client, text_value, title="课程讲义"):
    response = client.post("/api/documents/text", json={"title": title, "text": text_value})
    assert response.status_code == 200
    return "/api/documents/" + response.json()["id"]


def test_analyze_without_write_and_whitelists_bounded_context(client, db_session, monkeypatch):
    url = ingest(client, "teh concept is introduced here.\n\n" + "多语言内容需要按字节限制。" * 1200)
    secret = "private-summary-field"
    doc = db_session.get(Document, url.rsplit("/", 1)[1])
    doc.summary = secret
    db_session.commit()
    previous_versions = set(db_session.scalars(select(DocumentVersion.id)))

    class Model:
        def chat_once(self, messages, **kwargs):
            assert kwargs["timeout"] == 8 and kwargs["json_mode"]
            assert sum(len(message["content"].encode()) for message in messages) <= 8192
            assert not any(secret in message["content"] for message in messages)
            data = json.loads(messages[1]["content"])
            assert set(data) == {"title", "source_type", "doc_role", "segments"}
            locator = data["segments"][0]["locator"]
            return json.dumps({
                "suggested_title": "Corrected lecture", "suggested_role": "lecture_notes",
                "errata_findings": [
                    {"locator": locator, "original": "teh", "correction": "the", "reason": "typo"},
                    {"locator": locator, "original": "invented", "correction": "x", "reason": "unverified"},
                ],
                "layout_summary": "Two sections",
            })

    monkeypatch.setattr(document_assistant, "get_llm", Model)
    response = client.post(url + "/assistant-analyze")
    assert response.status_code == 200
    draft = response.json()
    assert draft["degraded"] is False and len(draft["base_hash"]) == 64
    assert [item["original"] for item in draft["errata_findings"]] == ["teh"]
    db_session.refresh(doc)
    assert doc.title == "课程讲义" and doc.summary == secret
    assert set(db_session.scalars(select(DocumentVersion.id))) == previous_versions


@pytest.mark.parametrize("model_result", ["not json", TimeoutError("timed out")])
def test_analyze_degrades_on_bad_model_result(client, monkeypatch, model_result):
    class Model:
        def chat_once(self, *_args, **_kwargs):
            if isinstance(model_result, Exception):
                raise model_result
            return model_result

    monkeypatch.setattr(document_assistant, "get_llm", Model)
    response = client.post(ingest(client, "Learning content.") + "/assistant-analyze")
    assert response.status_code == 200
    assert response.json()["degraded"] and response.json()["errata_findings"] == []
    assert len(response.json()["base_hash"]) == 64


def test_answer_isolated_and_role_persisted_before_rename(client, monkeypatch):
    def forbidden():
        pytest.fail("answer material must never reach the model")

    monkeypatch.setattr(document_assistant, "get_llm", forbidden)
    url = ingest(client, "Reference material.", title="习题答案")
    analyze = client.post(url + "/assistant-analyze").json()
    assert analyze["degraded"] and analyze["errata_findings"] == []
    update = client.post(url + "/assistant-apply", json={
        "base_hash": analyze["base_hash"], "title": "复习资料", "doc_role": "lecture_notes",
    })
    assert update.status_code == 200
    assert update.json()["document"]["doc_role"] == "answer"
    assert client.post(url + "/assistant-analyze").json()["degraded"] is True
    assert client.get("/api/documents/search", params={"q": "Reference"}).json()


def test_apply_conflict_atomic_rollback_and_versioned_fts(client, db_session, monkeypatch):
    url = ingest(client, "A pneumonoultra typo appears once. Other content stays.")
    doc_id = url.rsplit("/", 1)[1]
    doc = db_session.get(Document, doc_id)
    old_chunk = db_session.scalar(select(Chunk).where(Chunk.document_id == doc_id))
    old_chunk_text = old_chunk.text
    doc.summary, doc.summary_status = "Prior summary", "ready"
    db_session.commit()
    previous_versions = set(db_session.scalars(select(DocumentVersion.id)))
    base = client.post(url + "/assistant-analyze").json()["base_hash"]
    body = {"base_hash": base, "title": "Updated lecture", "doc_role": "notes",
            "errata_patches": [{"locator": old_chunk.locator, "original": "pneumonoultra",
                                "correction": "ultrasonography"}]}
    assert client.post(url + "/assistant-apply", json={**body, "base_hash": "0" * 64}).status_code == 409
    assert client.post(url + "/assistant-apply", json={**body, "errata_patches": [
        {**body["errata_patches"][0], "locator": "missing"},
    ]}).status_code == 409
    original_fts = document_assistant.curation_changes._fts

    def broken_index(*_args):
        raise RuntimeError("FTS unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(document_assistant.curation_changes, "_fts", broken_index)
        with pytest.raises(RuntimeError, match="FTS unavailable"):
            client.post(url + "/assistant-apply", json=body)
    assert document_assistant.curation_changes._fts is original_fts
    db_session.expire_all()
    assert set(db_session.scalars(select(DocumentVersion.id))) == previous_versions
    assert doc.title == "课程讲义" and doc.summary == "Prior summary"
    assert retrieve(db_session, "pneumonoultra", [doc_id])

    response = client.post(url + "/assistant-apply", json=body)
    assert response.status_code == 200, response.text
    changed = response.json()
    assert changed["document"]["summary_status"] == "none" and changed["base_hash"] != base
    version = client.get(url + "/versions/" + changed["version_id"]).json()["snapshot"]
    assert version["title"] == "课程讲义" and version["doc_role"] is None
    assert version["chunks"][0]["text"] == old_chunk_text
    assert version["summary"] == "Prior summary" and "pneumonoultra" in version["content_clean"]
    db_session.expire_all()
    assert old_chunk.text == old_chunk_text
    assert db_session.scalar(select(Chunk).where(Chunk.document_id == doc_id, active_chunk())).id != old_chunk.id
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts WHERE chunk_id=:id"), {"id": old_chunk.id}) == 0
    assert retrieve(db_session, "ultrasonography", [doc_id])
    assert retrieve(db_session, "pneumonoultra", [doc_id]) == []
    assert client.post(url + "/assistant-apply", json=body).status_code == 409


def test_patch_preserves_independently_edited_index_and_clean_layer(client, db_session):
    clean = "Original heading\n\nThe typo teh is here."
    url = ingest(client, clean)
    doc_id = url.rsplit("/", 1)[1]
    old_chunk = db_session.scalar(select(Chunk).where(Chunk.document_id == doc_id))
    old_chunk.text = old_chunk.text.replace("Original heading", "Curated heading")
    db_session.commit()

    base = client.post(url + "/assistant-analyze").json()["base_hash"]
    response = client.post(url + "/assistant-apply", json={
        "base_hash": base, "errata_patches": [
            {"locator": old_chunk.locator, "original": "teh", "correction": "the"},
        ],
    })
    assert response.status_code == 200
    document = db_session.get(Document, doc_id)
    assert document.content_clean == clean.replace("teh", "the")
    result = db_session.scalar(select(Chunk).where(Chunk.document_id == doc_id, active_chunk()))
    assert result.text.startswith("Curated heading") and "the is here" in result.text
