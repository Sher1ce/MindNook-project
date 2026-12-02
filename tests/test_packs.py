import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import numpy as np
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text

from app import db
from app.config import get_settings
from app.models import Chunk, Document, Subject, WritingSubmission, WritingTask, now
from app.services.materials import documents, embeddings, packs


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    path = tmp_path / "catalog"
    path.mkdir()
    for source in packs.PACKS_DIR.glob("*.json"):
        (path / source.name).write_bytes(source.read_bytes())
    monkeypatch.setattr(packs, "PACKS_DIR", path)
    return path


def install(client, pack_id="cet4-writing", **body):
    response = client.post(f"/api/packs/{pack_id}/install", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_catalog_is_lazy_and_not_installed(client, db_session):
    response = client.get("/api/packs")
    assert response.status_code == 200
    rows = response.json()
    assert [item["id"] for item in rows] == list(packs.PACK_IDS)
    for item in rows:
        assert set(item) == {"id", "name", "description", "subject_hint", "doc_count", "installed"}
        assert item["doc_count"] == 3 and item["installed"] is False
    assert packs.list_packs() == rows
    assert db_session.scalar(select(func.count(Document.id))) == 0
    assert db_session.scalar(select(func.count(Chunk.id))) == 0
    assert not (documents.STORAGE_ROOT / "data" / "uploads").exists()


@pytest.mark.parametrize("pack_id", packs.PACK_IDS)
def test_pack_content_quality_and_detail(client, pack_id):
    pack = packs.get_pack(pack_id)
    assert 2 <= len(pack["documents"]) <= 4
    assert sum(len("".join(item["content"].split())) for item in pack["documents"]) >= 3000
    assert len({item["title"] for item in pack["documents"]}) == len(pack["documents"])
    assert all(item["content"].startswith("# ") for item in pack["documents"])
    assert "原创" in "".join(item["content"] for item in pack["documents"])
    response = client.get(f"/api/packs/{pack_id}")
    assert response.status_code == 200
    detail = response.json()
    assert detail["id"] == pack_id and detail["tags"] == pack["tags"]
    assert detail["doc_count"] == len(pack["documents"])
    assert detail["documents"] == [
        {"title": item["title"], "char_count": len(item["content"])} for item in pack["documents"]
    ]
    assert all("content" not in item for item in detail["documents"])


@pytest.mark.parametrize("pack_id", packs.PACK_IDS)
def test_preview_returns_first_800_characters_without_installing(client, db_session, pack_id):
    first = packs.get_pack(pack_id)["documents"][0]
    response = client.get(f"/api/packs/{pack_id}/preview")
    assert response.status_code == 200
    assert response.json() == {"id": pack_id, "title": first["title"], "preview": first["content"][:800]}
    assert len(response.json()["preview"]) == 800
    assert db_session.scalar(select(func.count(Document.id))) == 0


def test_preview_handles_short_document(client, catalog):
    path = catalog / "cet4-writing.json"
    pack = json.loads(path.read_text(encoding="utf-8"))
    pack["documents"][0]["content"] = "# 简短原创预览\n\n完整展示。"
    path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
    assert client.get("/api/packs/cet4-writing/preview").json()["preview"] == pack["documents"][0]["content"]


@pytest.mark.parametrize("pack_id", packs.PACK_IDS)
def test_install_pipeline_and_idempotency(client, db_session, monkeypatch, pack_id):
    subject = Subject(user_id="local", name="自选学科")
    db_session.add(subject)
    db_session.commit()
    calls = []
    vector = np.array([1, 0, 0], dtype=np.float32).tobytes()

    def embed(texts):
        calls.append(texts)
        return [vector] * len(texts)

    monkeypatch.setattr(embeddings, "embed", embed)
    pack = packs.get_pack(pack_id)
    count = len(pack["documents"])
    result = install(client, pack_id, subject_id=subject.id)
    assert result["created"] == count and result["skipped"] == 0
    assert len(result["documents"]) == len(calls) == count
    ids = [item["id"] for item in result["documents"]]
    for item in result["documents"]:
        assert item["source_type"] == "pack" and item["status"] == "ready"
        assert item["subject_id"] == subject.id and item["subject_name"] == subject.name
        assert set(pack["tags"]) <= set(item["tags"])
        assert item["chunk_count"] > 0 and item["char_count"] > 0
        assert client.get(f"/api/documents/{item['id']}").status_code == 200
    chunks = db_session.scalars(select(Chunk)).all()
    assert all(chunk.embedding == vector and chunk.user_id == "local" for chunk in chunks)
    assert len(chunks) == sum(len(call) for call in calls)
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts")) == len(chunks)
    assert {row.id for row in db_session.scalars(select(Document))} == set(ids)
    paths = [documents.STORAGE_ROOT / row.file_path for row in db_session.scalars(select(Document))]
    assert [path.read_text(encoding="utf-8") for path in paths] == [item["content"] for item in pack["documents"]]
    second = install(client, pack_id)
    assert second["created"] == 0 and second["skipped"] == count
    assert second["documents"] == result["documents"]
    assert len(calls) == count
    assert db_session.scalar(select(func.count(Document.id))) == count
    assert db_session.scalar(select(func.count(Chunk.id))) == len(chunks)
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts")) == len(chunks)
    assert next(item for item in client.get("/api/packs").json() if item["id"] == pack_id)["installed"] is True
    assert {item["id"] for item in client.get("/api/documents").json()} == set(ids)


def test_subject_hint_matches_only_current_user(client, db_session):
    db_session.add(Subject(user_id="other", name="英语四级"))
    db_session.add(Subject(user_id="local", name="英语四级"))
    db_session.commit()
    subject_id = db_session.scalar(select(Subject.id).where(Subject.user_id == "local"))
    assert all(item["subject_id"] == subject_id for item in install(client)["documents"])


def test_no_matching_subject_uses_uncategorized_without_creating_subject(client, db_session):
    db_session.add(Subject(user_id="other", name="英语四级"))
    db_session.commit()
    assert all(item["subject_id"] is None for item in install(client)["documents"])
    assert db_session.scalar(select(func.count(Subject.id)).where(Subject.user_id == "local")) == 0


@pytest.mark.parametrize("body", [None, {}, {"subject_id": None}])
def test_optional_install_body(client, body):
    response = client.post("/api/packs/cet4-writing/install", **({"json": body} if body is not None else {}))
    assert response.status_code == 200
    assert response.json()["created"] == 3


@pytest.mark.parametrize("subject_id", ["missing", "private"])
def test_invalid_or_foreign_subject_is_rejected_without_writes(client, db_session, subject_id):
    db_session.add(Subject(id="private", user_id="other", name="私有学科"))
    db_session.commit()
    response = client.post("/api/packs/cet4-writing/install", json={"subject_id": subject_id})
    assert response.status_code == 400
    assert db_session.scalar(select(func.count(Document.id))) == 0
    assert not (documents.STORAGE_ROOT / "data" / "uploads").exists()


def test_install_user_isolation_and_explicit_service_user(client, db_session):
    first = install(client)
    subject = Subject(user_id="other", name="英语四级")
    db_session.add(subject)
    db_session.commit()
    assert not any(item["installed"] for item in packs.list_packs(db_session, "other"))
    second = packs.install_pack(db_session, "other", "cet4-writing", subject.id)
    assert second["created"] == 3 and second["skipped"] == 0
    second_ids = {item.id for item in second["documents"]}
    assert not second_ids.intersection(item["id"] for item in first["documents"])
    assert all(row.user_id == "other" for row in db_session.scalars(select(Document).where(Document.id.in_(second_ids))))
    assert all(row.user_id == "other" for row in db_session.scalars(select(Chunk).where(Chunk.document_id.in_(second_ids))))
    assert len(client.get("/api/documents").json()) == 3


def test_same_title_text_is_not_deduplicated_and_document_tags_are_merged(client, catalog):
    path = catalog / "cet4-writing.json"
    pack = json.loads(path.read_text(encoding="utf-8"))
    pack["documents"][0]["tags"] = [pack["tags"][0], "练习"]
    path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
    response = client.post("/api/documents/text", json={"title": pack["documents"][0]["title"], "text": "用户自己的材料"})
    assert response.status_code == 200
    result = install(client)
    assert result["created"] == 3
    tags = result["documents"][0]["tags"]
    assert tags == [*pack["tags"], "练习"]
    assert len(client.get("/api/documents").json()) == 4


def test_reindex_delete_and_reinstall_missing_document(client, db_session):
    original = install(client)
    item = original["documents"][0]
    reindexed = client.post(f"/api/documents/{item['id']}/reindex")
    assert reindexed.status_code == 200 and reindexed.json()["status"] == "ready"
    assert reindexed.json()["chunk_count"] == item["chunk_count"]
    assert client.get(f"/api/documents/{item['id']}/raw").text == packs.get_pack("cet4-writing")["documents"][0]["content"]
    assert client.delete(f"/api/documents/{item['id']}").status_code == 200
    assert client.get("/api/packs").json()[0]["installed"] is False
    restored = install(client)
    assert restored["created"] == 1 and restored["skipped"] == 2
    assert db_session.scalar(select(func.count(Document.id))) == 3
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts")) == sum(item["chunk_count"] for item in restored["documents"])


@pytest.mark.parametrize("broken", ["{", "[]", '{"id":"cet4-writing"}', "\ufeff{}"])
def test_broken_json_is_skipped_and_warns(client, catalog, caplog, broken):
    (catalog / "cet4-writing.json").write_text(broken, encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger=packs.__name__):
        response = client.get("/api/packs")
    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == list(packs.PACK_IDS[1:])
    assert "cet4-writing" in caplog.text and "跳过" in caplog.text
    assert client.get("/api/packs/cet4-writing").status_code == 404
    assert client.get("/api/packs/cet4-writing/preview").status_code == 404
    assert client.post("/api/packs/cet4-writing/install", json={}).status_code == 404
    assert install(client, "cet4-translation")["created"] == 3


def test_missing_and_non_utf8_json_are_skipped(client, catalog, caplog):
    (catalog / "cet4-writing.json").unlink()
    (catalog / "cet4-translation.json").write_bytes(b"\xff\xfe")
    with caplog.at_level(logging.WARNING, logger=packs.__name__):
        assert len(client.get("/api/packs").json()) == 2
    assert "cet4-writing" in caplog.text and "cet4-translation" in caplog.text


@pytest.mark.parametrize("change", ["id", "duplicate", "blank", "tags"])
def test_invalid_pack_schema_is_skipped(client, catalog, change):
    path = catalog / "cet4-writing.json"
    pack = json.loads(path.read_text(encoding="utf-8"))
    if change == "id":
        pack["id"] = "some-other-pack"
    elif change == "duplicate":
        pack["documents"][1]["title"] = pack["documents"][0]["title"]
    elif change == "blank":
        pack["documents"][0]["content"] = " \n "
    else:
        pack["tags"] = "writing"
    path.write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
    assert len(client.get("/api/packs").json()) == 3


@pytest.mark.parametrize("suffix,method", [("", "get"), ("/preview", "get"), ("/install", "post")])
def test_unknown_pack_returns_404(client, suffix, method):
    assert getattr(client, method)(f"/api/packs/missing{suffix}").status_code == 404
    with pytest.raises(HTTPException) as error:
        packs.get_pack("../config")
    assert error.value.status_code == 404


def test_install_rolls_back_all_documents_indexes_and_files_on_failure(client, db_session, monkeypatch):
    original = documents.save_and_index
    attempts = []

    def fail_second(*args, **kwargs):
        result = original(*args, **kwargs)
        attempts.append(result.id)
        if len(attempts) == 2:
            raise RuntimeError("模拟第二篇索引中断")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(documents, "save_and_index", fail_second)
        with pytest.raises(RuntimeError, match="索引中断"):
            packs.install_pack(db_session, "local", "cet4-writing")
    assert db_session.scalar(select(func.count(Document.id))) == 0
    assert db_session.scalar(select(func.count(Chunk.id))) == 0
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts")) == 0
    assert list((documents.STORAGE_ROOT / "data" / "uploads").iterdir()) == []
    assert install(client)["created"] == 3


def test_legacy_failed_document_is_retried_with_same_id_and_existing_tags(client, db_session):
    first = packs.get_pack("cet4-writing")["documents"][0]
    row = Document(user_id="local", title=first["title"], source_type="pack", status="failed", tags=["保留标签"])
    db_session.add(row)
    db_session.commit()
    result = install(client)
    assert result["created"] == 3 and result["skipped"] == 0
    assert result["documents"][0]["id"] == row.id
    assert result["documents"][0]["tags"][0] == "保留标签"
    db_session.refresh(row)
    assert row.status == "ready" and row.error is None
    assert install(client)["skipped"] == 3


def test_existing_raw_file_is_restored_when_retry_index_fails(client, db_session, monkeypatch):
    item = install(client)["documents"][0]
    row = db_session.get(Document, item["id"])
    row.status = "failed"
    db_session.commit()
    path = documents.STORAGE_ROOT / row.file_path
    path.write_text("以前保留的正文", encoding="utf-8")
    before_fts = db_session.scalar(text("SELECT count(*) FROM chunk_fts"))

    def broken_embed(_):
        raise RuntimeError("模拟向量异常")

    original_rollback = db_session.rollback

    def rollback_after_restoration():
        assert path.read_text(encoding="utf-8") == "以前保留的正文"
        original_rollback()

    monkeypatch.setattr(embeddings, "embed", broken_embed)
    monkeypatch.setattr(db_session, "rollback", rollback_after_restoration)
    with pytest.raises(RuntimeError, match="向量异常"):
        packs.install_pack(db_session, "local", "cet4-writing")
    assert path.read_text(encoding="utf-8") == "以前保留的正文"
    db_session.refresh(row)
    assert row.status == "failed"
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts")) == before_fts


def test_concurrent_installs_are_serialized_by_database(client, db_session):
    barrier = Barrier(2)

    def run_install():
        with db.SessionLocal() as session:
            barrier.wait(timeout=10)
            result = packs.install_pack(session, "local", "cet4-writing")
            return result["created"], result["skipped"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: run_install(), range(2)))
    assert sorted(results) == [(0, 3), (3, 0)]
    assert db_session.scalar(select(func.count(Document.id))) == 3
    assert db_session.scalar(text("SELECT count(*) FROM chunk_fts")) == db_session.scalar(select(func.count(Chunk.id)))


def test_writing_history_task_prompt_filter_and_limit(client, db_session):
    prompt = "请围绕校园公共空间的安排写一篇英文短文。" * 8
    first = WritingTask(user_id="local", type="essay", level="cet4", prompt=prompt)
    second = WritingTask(user_id="local", type="essay", level="cet4", prompt="Another task")
    db_session.add_all([first, second])
    db_session.flush()
    submissions = []
    for index, task_id in enumerate((first.id, first.id, second.id, None)):
        row = WritingSubmission(user_id="local", task_id=task_id, type="essay", level="cet4",
                                content="An original submission.", score=10 + index,
                                created_at=now() + timedelta(seconds=index))
        db_session.add(row)
        submissions.append(row)
    db_session.add(WritingSubmission(user_id="other", task_id=first.id, type="essay", level="cet4", content="Private"))
    db_session.commit()
    history = client.get("/api/writing/submissions").json()
    assert len(history) == 4
    assert history[0]["task_id"] is None and history[0]["task_prompt"] is None
    assert all(item["task_prompt"] == prompt[:60] for item in history if item["task_id"] == first.id)
    assert history[-1]["score"] == 10
    filtered = client.get("/api/writing/submissions", params={"task_id": first.id}).json()
    assert [item["id"] for item in filtered] == [row.id for row in reversed(submissions[:2])]
    assert client.get("/api/writing/submissions", params={"task_id": first.id, "limit": 1}).json() == filtered[:1]
    assert client.get("/api/writing/submissions?task_id=missing").json() == []
    assert client.get("/api/writing/submissions?task_id=").json() == []


def test_writing_history_deleted_task_and_foreign_prompt_are_safe(client, db_session, monkeypatch):
    foreign = WritingTask(user_id="other", type="essay", level="cet4", prompt="不应泄漏的题目")
    deleted = WritingTask(user_id="local", type="essay", level="cet4", prompt="将被删除的题目")
    db_session.add_all([foreign, deleted])
    db_session.flush()
    for task in (foreign, deleted):
        db_session.add(WritingSubmission(user_id="local", task_id=task.id, type="essay", level="cet4", content="Old content"))
    db_session.commit()
    db_session.delete(deleted)
    db_session.commit()
    history = client.get("/api/writing/submissions").json()
    assert len(history) == 2 and all(item["task_prompt"] is None for item in history)
    assert {item["task_id"] for item in history} == {foreign.id, None}
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get("/api/writing/submissions", params={"task_id": foreign.id}).json() == []
