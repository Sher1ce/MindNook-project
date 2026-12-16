from datetime import timedelta
from types import SimpleNamespace

import numpy as np
from sqlalchemy import text

from app.models import Chunk, Document, KnowledgePoint, Question, now
from app.services.agent import assistant_ask
from app.services.knowledge.knowledge import link_question
from app.services.knowledge.knowledge_evidence import record_question_evidence
from app.services.materials import retrieval
from app.services.materials.chunking import chunk_pages
from app.services.materials.parsing import ParsedPage
from app.services.review import srs


def test_rag_recall_at_two_and_abstention(db_session, monkeypatch):
    monkeypatch.setattr(retrieval.embeddings, "is_available", lambda: False)
    corpus = {
        "book": ["微积分中，拉格朗日中值定理描述区间斜率。", "公式 (2.3) E = mc²。共同关键词"],
        "paper": ["Sparse attention reduces quadratic complexity. 共同关键词", "公式 (12.30) unrelated"],
    }
    for doc_id, parts in corpus.items():
        db_session.add(Document(id=doc_id, title=doc_id, status="ready", source_type="text"))
        db_session.flush()
        for i, content in enumerate(parts):
            key = f"{doc_id}-{i}"
            db_session.add(Chunk(id=key, document_id=doc_id, ordinal=i, text=content))
            db_session.execute(text("INSERT INTO chunk_fts(text,heading,locator,chunk_id,document_id) "
                                    "VALUES (:value, '', '', :key, :doc)"),
                               {"value": content, "key": key, "doc": doc_id})
    db_session.commit()
    gold = {"拉格朗日中值定理": {"book-0"}, "sparse attention": {"paper-0"},
            "公式 2.3": {"book-1"}, "共同关键词": {"book-1", "paper-0"}, "火星土壤矿物": set()}
    results = retrieval.retrieve_many(db_session, list(gold), k=2, cloud_allowed=False)
    for (query, expected), hits in zip(gold.items(), results, strict=True):
        found = {hit.chunk.id for hit in hits}
        if expected:
            assert len(found & expected) / len(expected) == 1, query
        else:
            assert not hits
    assert results[2][0].chunk.id == "book-1"
    assert not retrieval.retrieve(db_session, "attention", ["book"], cloud_allowed=False)


def test_grounded_assistant_abstains_without_sources(db_session, monkeypatch):
    meta = {"tool_calls": 1, "used_tools": [], "budget_exceeded": False, "unavailable": False, "sources": []}
    monkeypatch.setattr(assistant_ask, "build_context", lambda *_: {"facts": {}, "context_meta": meta})
    calls = []
    monkeypatch.setattr(assistant_ask, "get_llm", lambda: calls.append(True))
    body = SimpleNamespace(surface="review", anchors={}, question="火星土壤矿物是什么？")
    answer = assistant_ask.ask(db_session, "local", body)
    assert answer.degraded and not answer.citations and not calls
    assert "没有足够的可验证依据" in answer.answer_md


def test_old_semantic_hit_beyond_1024(db_session, monkeypatch):
    def vector(x, y):
        return np.array([x, y], dtype=np.float32).tobytes()

    monkeypatch.setattr(retrieval.embeddings, "is_available", lambda: True)
    monkeypatch.setattr(retrieval.embeddings, "embed", lambda _: [vector(1, 0), vector(-1, 0)])
    for name, age in [("old", 90), ("new", 0)]:
        db_session.add(Document(id=name, title=name, source_type="text", status="ready",
                                created_at=now() - timedelta(days=age)))
    db_session.flush()
    db_session.add_all([Chunk(document_id="new", ordinal=i, text="noise", embedding=vector(0, 1))
                        for i in range(1050)])
    db_session.add(Chunk(document_id="old", ordinal=1, text="important", embedding=vector(1, 0)))
    db_session.commit()
    hit, empty = retrieval.retrieve_many(db_session, ["关键内容", "无关资料"], k=1, cloud_allowed=False)
    assert hit[0].chunk.document_id == "old" and not empty


def test_page_and_quote_context(client, db_session):
    doc = Document(title="book", status="ready", source_type="pdf")
    db_session.add(doc)
    db_session.flush()
    pieces = chunk_pages([ParsedPage("前文", "p.1"), ParsedPage("证明：中值定理", "p.2"), ParsedPage("后文", "p.3")])
    for piece in pieces:
        db_session.add(Chunk(id=f"c{piece.ordinal}", document_id=doc.id, ordinal=piece.ordinal,
                             text=piece.text, locator=piece.locator))
    db_session.commit()
    path = f"/api/documents/{doc.id}/context"
    for params in [{"page": 2}, {"chunk_id": "c2"}]:
        rows = client.get(path, params={**params, "quote": "中值定理"}).json()["chunks"]
        assert [r["page"] for r in rows] == [1, 2, 3]
        assert [r["highlight"] for r in rows] == [None, {"start": 3, "end": 7}, None]
    assert client.get(path, params={"page": 1, "chunk_id": "c2"}).status_code == 404
    assert client.get(path).status_code == 422


def test_cross_day_review_and_memory_correction(client, quiz, db_session, monkeypatch):
    point = KnowledgePoint(name="跨天验证")
    db_session.add(point)
    db_session.flush()
    qid = quiz["questions"][0]["id"]
    link_question(point, qid)
    db_session.commit()
    client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": [
        {"question_id": q["id"], "answer": "错误答案"} for q in quiz["questions"]]})
    item = next(i for i in client.get("/api/review/items").json() if i["question_id"] == qid)
    path = f"/api/review/items/{item['id']}/attempt"
    stamp = now()
    monkeypatch.setattr(srs, "now", lambda: stamp)
    result = client.post(path, json={"answer": item["correct_answer"]}).json()
    assert result["next_action"] == "independent_retest", result
    change = next(c for c in result["mastery_changes"] if c["knowledge_point_id"] == point.id)
    assert change["after"] == "见过"
    memory = client.post("/api/memories", json={"summary": "复习", "knowledge_point_id": point.id,
                                               "source_ref": "manual"}).json()
    url = f"/api/memories/{memory['id']}"
    db_session.refresh(point)
    for hour in (1, 25):
        record_question_evidence(db_session, db_session.get(Question, qid), source="quiz",
                                 correct=True, created_at=stamp + timedelta(hours=hour))
        db_session.commit()
        evidence = client.get(url + "/evidence").json()
        summary = evidence["point_evidence"]
        assert summary["understanding_status"] == ("能独立做" if hour == 1 else "熟练稳定")
        assert summary["next_action"] == ("independent_retest" if hour == 1 else "explain")
        assert bool(summary["retest_not_before"]) == (hour == 1)
    stamp += timedelta(hours=26)
    assert evidence["memory"]["source_ref"] == "manual"
    assert evidence["point_evidence"]["independent_correct_count"] == 2
    assert evidence["recent_evidence"][0]["source"] == "quiz"
    updated = client.patch(url, json={"summary": "已核实", "status": "resolved"}).json()
    assert updated["summary"] == "已核实" and updated["status"] == "resolved"
    assert client.delete(url).status_code == 200
    assert client.get(url + "/evidence").status_code == 404
    assert client.post(path, json={"answer": "错误答案"}).json()["next_action"] == "relearn"
