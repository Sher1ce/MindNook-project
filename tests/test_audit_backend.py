import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import db
from app.config import get_settings
from app.models import (
    ChatMessage, Chunk, Document, KnowledgePoint, KnowledgePointDocument,
    KnowledgePointQuestion, Question, ReviewItem, UserWord, WordReview,
)
from app.services.materials import documents, embeddings
from app.services.agent import websearch
from app.services.review import wordbook
from app.services.materials.parsing import ParseError
from test_review import submit_wrong


@pytest.mark.parametrize("suffix", ["html", "htm", "HTML"])
def test_html_original_is_attachment_with_script_sandbox(client, suffix):
    content = b"<script>alert(document.domain)</script><p>Study material</p>"
    uploaded = client.post("/api/documents/upload", files={"file": (f"study.{suffix}", content)}).json()
    response = client.get(f"/api/documents/{uploaded['id']}/raw")
    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-disposition"].startswith("attachment;")
    assert "sandbox" in response.headers["content-security-policy"]
    assert "script-src 'none'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"


def chunk_snapshot(session, identifier):
    from app.models.curation_models import active_chunk

    chunks = session.execute(select(Chunk.id, Chunk.text, Chunk.embedding).where(
        Chunk.document_id == identifier, active_chunk()).order_by(Chunk.ordinal)).all()
    fts = session.execute(text("SELECT chunk_id, text FROM chunk_fts WHERE document_id=:id ORDER BY rowid"),
                          {"id": identifier}).all()
    return chunks, fts


@pytest.mark.parametrize("failure", ["parse", "embedding", "insert", "commit"])
def test_failed_reindex_preserves_old_chunks_and_fts(client, document, db_session, monkeypatch, failure):
    identifier = document["id"]
    before = chunk_snapshot(db_session, identifier)
    preview = client.get(f"/api/documents/{identifier}").json()["preview"]
    stored = db_session.get(Document, identifier)
    (documents.STORAGE_ROOT / stored.file_path).write_text("新索引内容。" * 500, encoding="utf-8")

    error = ParseError("模拟解析失败") if failure == "parse" else RuntimeError("模拟索引失败")

    def fail(*args, **kwargs):
        raise error

    with monkeypatch.context() as patch:
        if failure == "parse":
            patch.setattr(documents, "parse_file", fail)
        elif failure == "embedding":
            patch.setattr(embeddings, "embed", fail)
        elif failure == "insert":
            execute = Session.execute
            inserts = []

            def broken_insert(self, statement, *args, **kwargs):
                if str(statement).startswith("INSERT INTO chunk_fts"):
                    inserts.append(1)
                    if len(inserts) == 2:
                        raise RuntimeError("模拟第二个 FTS 片段写入失败")
                return execute(self, statement, *args, **kwargs)

            patch.setattr(Session, "execute", broken_insert)
        else:
            commit = Session.commit
            calls = []

            def broken_commit(self):
                calls.append(1)
                if len(calls) == 1:
                    raise RuntimeError("模拟提交失败")
                return commit(self)

            patch.setattr(Session, "commit", broken_commit)
        response = client.post(f"/api/documents/{identifier}/reindex")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ready"
    assert response.json()["error"]
    assert response.json()["char_count"] == document["char_count"]
    db_session.expire_all()
    assert chunk_snapshot(db_session, identifier) == before
    assert client.get(f"/api/documents/{identifier}").json()["preview"] == preview
    # 失败后可直接重试；成功只替换当前片段/FTS，旧实体保留历史引用。
    result = client.post(f"/api/documents/{identifier}/reindex").json()
    assert result["status"] == "ready" and result["error"] is None
    db_session.expire_all()
    chunks, fts = chunk_snapshot(db_session, identifier)
    assert set(row[0] for row in chunks).isdisjoint(row[0] for row in before[0])
    assert {row[0] for row in chunks} == {row[0] for row in fts}
    for identifier, old_text, old_embedding in before[0]:
        historical = db_session.get(Chunk, identifier)
        assert historical is not None
        assert (historical.text, historical.embedding) == (old_text, old_embedding)


@pytest.mark.parametrize("failure", ["move", "chunks", "commit"])
def test_failed_delete_restores_original_and_database(client, document, db_session, monkeypatch, failure):
    identifier = document["id"]
    path = documents.STORAGE_ROOT / db_session.get(Document, identifier).file_path
    content = path.read_bytes()
    before = chunk_snapshot(db_session, identifier)

    def fail(*args, **kwargs):
        if failure != "move":
            assert not path.exists()
            assert len(list((path.parent / ".quarantine").iterdir())) == 1
        raise OSError("模拟删除失败")

    with monkeypatch.context() as patch:
        if failure == "move":
            patch.setattr(Path, "replace", fail)
        elif failure == "chunks":
            patch.setattr(documents, "clear_chunks", fail)
        else:
            patch.setattr(Session, "commit", fail)
        if failure == "move":
            assert client.delete(f"/api/documents/{identifier}").status_code == 500
        else:
            with pytest.raises(OSError, match="模拟删除失败"):
                client.delete(f"/api/documents/{identifier}")
    assert path.read_bytes() == content
    assert not list(path.parent.glob(".quarantine/*"))
    assert client.get(f"/api/documents/{identifier}").json()["status"] == "ready"
    db_session.expire_all()
    assert chunk_snapshot(db_session, identifier) == before


def test_delete_commits_before_cleanup(client, document, db_session, monkeypatch):
    identifier = document["id"]
    path = documents.STORAGE_ROOT / db_session.get(Document, identifier).file_path
    unlink = Path.unlink
    calls = []

    def checked_unlink(self, *args, **kwargs):
        if self.parent.name == ".quarantine":
            with db.SessionLocal() as check:
                assert check.get(Document, identifier) is None
                assert chunk_snapshot(check, identifier) == ([], [])
            assert not path.exists()
            calls.append(self)
        return unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", checked_unlink)
    assert client.delete(f"/api/documents/{identifier}").json() == {"ok": True}
    assert len(calls) == 1 and not calls[0].exists()


def test_delete_cleanup_failure_keeps_quarantined_file(client, document, db_session, monkeypatch, caplog):
    identifier = document["id"]
    path = documents.STORAGE_ROOT / db_session.get(Document, identifier).file_path
    content = path.read_bytes()
    unlink = Path.unlink

    def denied(self, *args, **kwargs):
        if self.parent.name == ".quarantine":
            raise PermissionError("模拟清理失败")
        return unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", denied)
    assert client.delete(f"/api/documents/{identifier}").json() == {"ok": True}
    assert client.get(f"/api/documents/{identifier}").status_code == 404
    assert not path.exists()
    assert next((path.parent / ".quarantine").iterdir()).read_bytes() == content
    assert "隔离文件清理失败" in caplog.text


@pytest.mark.parametrize("missing", ["file", "path"])
def test_delete_without_original_file(client, document, db_session, missing):
    stored = db_session.get(Document, document["id"])
    if missing == "file":
        (documents.STORAGE_ROOT / stored.file_path).unlink()
    else:
        stored.file_path = None
        db_session.commit()
    assert client.delete(f"/api/documents/{stored.id}").status_code == 200


@pytest.mark.parametrize("result", ["known", "fuzzy", "forgot"])
def test_today_new_word_first_review_is_saved_atomically(client, db_session, result):
    task = client.get("/api/wordbook/today?new=1&review=0").json()[0]
    assert task["mode"] == "new" and task["user_word"] is None
    word = task["word"]["word"]
    response = client.post(f"/api/wordbook/{word}/review", json={"result": result})
    assert response.status_code == 200, response.text
    stored = wordbook.get(db_session, "local", word)
    assert stored.review_count == 1
    assert stored.correct_count == int(result == "known")
    assert stored.wrong_count == int(result == "forgot")
    logs = db_session.scalars(select(WordReview).where(WordReview.word == word)).all()
    assert len(logs) == 1 and logs[0].result == result
    assert all(task["word"]["word"] != word for task in client.get("/api/wordbook/today?review=0").json())


def test_first_word_review_failure_rolls_back_addition(client, db_session, monkeypatch):
    def failed_commit(self):
        raise RuntimeError("模拟首次学习提交失败")

    with monkeypatch.context() as patch:
        patch.setattr(Session, "commit", failed_commit)
        with pytest.raises(RuntimeError, match="首次学习"):
            client.post("/api/wordbook/abandon/review", json={"result": "known"})
    assert db_session.scalars(select(UserWord)).all() == []
    assert db_session.scalars(select(WordReview)).all() == []


def test_concurrent_first_word_reviews_share_one_word(client, db_session, monkeypatch):
    barrier = threading.Barrier(2)
    get = wordbook.get

    def synchronized_get(session, user_id, word):
        item = get(session, user_id, word)
        if item is None:
            barrier.wait(timeout=5)
        return item

    monkeypatch.setattr(wordbook, "get", synchronized_get)

    def review():
        with db.SessionLocal() as session:
            return wordbook.review(session, "local", "abandon", "known")

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(review) for _ in range(2)]
        assert all(future.result(timeout=10)["status"] == "learning" for future in pending)
    words = db_session.scalars(select(UserWord)).all()
    assert len(words) == 1 and words[0].review_count == 2 and words[0].correct_count == 2
    assert len(db_session.scalars(select(WordReview)).all()) == 2


def test_knowledge_chapters_derive_from_documents_and_questions(client, document, quiz, db_session, monkeypatch):
    subject = client.post("/api/subjects", json={"name": "数学"}).json()
    chapters = [client.post("/api/chapters", json={"subject_id": subject["id"], "name": name}).json()
                for name in ("第一章", "第二章")]
    client.patch(f"/api/documents/{document['id']}", json={"chapter_id": chapters[0]["id"]})
    question = db_session.get(Question, quiz["questions"][0]["id"])
    question.chapter_id = chapters[1]["id"]
    linked = KnowledgePoint(name="跨章节", subject_id=subject["id"])
    unlinked = KnowledgePoint(name="未关联")
    db_session.add_all([linked, unlinked])
    db_session.flush()
    db_session.add_all([
        KnowledgePointDocument(knowledge_point_id=linked.id, document_id=document["id"]),
        KnowledgePointQuestion(knowledge_point_id=linked.id, question_id=question.id),
    ])
    db_session.commit()
    expected = sorted(chapter["id"] for chapter in chapters)
    assert client.get(f"/api/knowledge-points/{linked.id}").json()["chapter_ids"] == expected
    for chapter in chapters:
        result = client.get("/api/knowledge-points", params={"chapter_id": chapter["id"], "subject_id": subject["id"]}).json()
        assert [point["id"] for point in result] == [linked.id]
        assert result[0]["chapter_ids"] == expected
    assert [point["id"] for point in client.get("/api/knowledge-points?chapter_id=none").json()] == [unlinked.id]
    assert client.get("/api/knowledge-points?chapter_id=unknown").json() == []
    # 仅关联题目时，缺少题目章节可沿来源文档推导，重复章节只返回一次。
    question.chapter_id = None
    db_session.commit()
    assert client.get(f"/api/knowledge-points/{linked.id}").json()["chapter_ids"] == [chapters[0]["id"]]
    question_only = KnowledgePoint(name="仅关联题目", subject_id=subject["id"])
    db_session.add(question_only)
    db_session.flush()
    db_session.add(KnowledgePointQuestion(knowledge_point_id=question_only.id, question_id=question.id))
    db_session.commit()
    assert client.get(f"/api/knowledge-points/{question_only.id}").json()["chapter_ids"] == [chapters[0]["id"]]
    monkeypatch.setattr(get_settings(), "default_user_id", "another-user")
    assert client.get("/api/knowledge-points", params={"chapter_id": chapters[0]["id"]}).json() == []


@pytest.mark.parametrize("quality,interval,ease", [(0, 10 / 1440, 2.3), (1, 10 / 1440, 2.3), (3, 1, 2.5), (5, 1, 2.6)])
@pytest.mark.parametrize("correct", [True, False])
def test_review_quality_overrides_automatic_schedule(client, quiz, db_session, quality, interval, ease, correct):
    submit_wrong(client, quiz)
    item = client.get("/api/review/items").json()[0]
    stored = db_session.get(ReviewItem, item["id"])
    stored.interval_days = 10
    db_session.commit()
    response = client.post(f"/api/review/items/{item['id']}/attempt", json={
        "answer": item["correct_answer"] if correct else "错误答案", "quality": quality,
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["correct"] is correct
    assert result["interval_days"] == interval and result["ease"] == ease
    db_session.refresh(stored)
    due = datetime.fromisoformat(result["next_due_at"]).replace(tzinfo=None)
    assert due == stored.last_reviewed_at + timedelta(days=interval)
    assert stored.wrong_count == item["wrong_count"] + int(quality < 3)


@pytest.mark.parametrize("quality", [-1, 2, 4, 6, "5", {}])
def test_review_rejects_unsupported_quality(client, quiz, quality):
    submit_wrong(client, quiz)
    item = client.get("/api/review/items").json()[0]
    response = client.post(f"/api/review/items/{item['id']}/attempt", json={"answer": "", "quality": quality})
    assert response.status_code == 422


@pytest.mark.parametrize("model,failed,mode", [(None, False, "fts5"), (object(), False, "hybrid"), (object(), True, "fts5")])
def test_health_reads_model_state_without_loading(client, monkeypatch, model, failed, mode):
    monkeypatch.setattr(get_settings(), "embeddings", "auto")
    monkeypatch.setattr(embeddings, "_model", model)
    monkeypatch.setattr(embeddings, "_failed", failed)

    def forbidden(*args, **kwargs):
        raise AssertionError("健康检查不得加载模型或创建缓存目录")

    monkeypatch.setattr(embeddings, "is_available", forbidden)
    monkeypatch.setattr(embeddings, "cache_dir", forbidden)
    assert client.get("/api/health").json()["embeddings"]["mode"] == mode
    monkeypatch.setattr(get_settings(), "embeddings", "off")
    assert client.get("/api/health").json()["embeddings"]["mode"] == "fts5"


def test_embedding_model_loads_once_with_concurrent_requests(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "embeddings", "auto")
    monkeypatch.setattr(embeddings, "_model", None)
    monkeypatch.setattr(embeddings, "_failed", False)
    monkeypatch.setattr(embeddings, "cache_dir", lambda: tmp_path)
    started, release = threading.Event(), threading.Event()
    calls = []

    def create_model(**kwargs):
        calls.append(kwargs)
        started.set()
        assert release.wait(5)
        return object()

    monkeypatch.setitem(sys.modules, "fastembed", SimpleNamespace(TextEmbedding=create_model))
    with ThreadPoolExecutor(max_workers=4) as pool:
        first = pool.submit(embeddings.is_available)
        assert started.wait(5)
        others = [pool.submit(embeddings.is_available) for _ in range(3)]
        assert embeddings.is_ready() is False
        release.set()
        assert all(future.result(timeout=5) for future in [first, *others])
    assert len(calls) == 1 and embeddings.is_ready()


@pytest.mark.parametrize("reason", [None, "off", "no_config", "hit_local", "timeout", "error", "no_results"])
def test_message_web_status_is_persisted_and_returned(client, document, db_session, monkeypatch, reason):
    monkeypatch.setattr(get_settings(), "tavily_api_key", "test-key" if reason not in {"off", "no_config"} else "")

    def search(*args, **kwargs):
        if reason in {"timeout", "error"}:
            raise websearch.WebSearchError("模拟联网失败", timed_out=reason == "timeout")
        if reason == "no_results":
            return []
        return [{"title": "来源", "url": "https://example.com", "snippet": "学习资料"}]

    monkeypatch.setattr(websearch, "search_for_chat", search)
    session = client.post("/api/chat/sessions", json={}).json()
    path = f"/api/chat/sessions/{session['id']}/messages"
    response = client.post(path, json={
        "content": "应力集中" if reason == "hit_local" else "查询未收录的知识",
        "web_search": "off" if reason == "off" else "fallback",
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assistant = result["assistant_message"]
    for field in ("web_search_used", "web_search_query", "web_search_skipped_reason", "web_search_local_coverage"):
        assert assistant[field] == result[field]
        assert getattr(db_session.get(ChatMessage, assistant["id"]), field) == result[field]
    assert assistant["web_search_used"] is (reason is None)
    assert assistant["web_search_skipped_reason"] == reason
    assert client.get(path).json() == [result["user_message"], assistant]
