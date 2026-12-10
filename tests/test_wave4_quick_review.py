from datetime import timedelta

import pytest
from sqlalchemy import event, func, select

from app.models import (
    Chunk, Document, KnowledgeEvidence, KnowledgePoint, KnowledgePointQuestion, Question, Quiz,
    ReviewHistory, ReviewItem, now,
)
from app.models.memory_models import LearnerMemory
from app.services.platform import idempotency


def seed(db, uid="local", due=True):
    quiz = Quiz(user_id=uid, title="复习")
    point = KnowledgePoint(user_id=uid, name="极限")
    doc = Document(user_id=uid, title="教材", source_type="text")
    db.add_all([quiz, point, doc])
    db.flush()
    q = Question(user_id=uid, quiz_id=quiz.id, ordinal=1, type="single_choice", stem="1+1=?",
                 options=[{"key": "A", "text": "2", "answer": "private"}], answer="A",
                 explanation="SECRET_EXPLANATION", kp_analysis="SECRET_RUBRIC",
                 source_document_id=doc.id, source_quote="SECRET_SOURCE_QUOTE")
    db.add_all([q, Chunk(user_id=uid, document_id=doc.id, ordinal=1, locator="p.7#1",
                         text="教材正文 SECRET_SOURCE_QUOTE")])
    db.flush()
    db.add(KnowledgePointQuestion(knowledge_point_id=point.id, question_id=q.id))
    db.add(LearnerMemory(user_id=uid, tier="chapter", knowledge_point_id=point.id,
                         title="极限薄弱", summary="容易混淆", created_at=now()-timedelta(days=8)))
    if due:
        db.add(ReviewItem(user_id=uid, question_id=q.id, due_at=now()-timedelta(days=1)))
    db.commit()
    return q


def test_due_and_memory_deduplicate_and_do_not_write(client, db_session):
    question = seed(db_session)
    seed(db_session, "other")
    response = client.get("/api/today/quick-review")
    assert response.status_code == 200
    assert len(response.json()) == 1
    item = response.json()[0]
    assert item["id"].startswith("srs:")
    assert item["source_document_id"] == question.source_document_id
    assert item["source_locator"] == "p.7#1"
    assert item["knowledge_point_name"] == "极限" and item["knowledge_point_id"]
    assert item["independent_count"] == 0
    assert set(item) == {"id", "title", "reason", "available", "knowledge_point_id",
                         "knowledge_point_name", "source_document_id", "source_locator", "independent_count"}
    assert "SECRET" not in response.text
    assert db_session.scalar(select(func.count()).select_from(KnowledgeEvidence)) == 0


def test_memory_start_reuses_srs_and_attempt_records_once(client, db_session):
    question = seed(db_session, due=False)
    other_point = KnowledgePoint(user_id="local", name="连续")
    db_session.add(other_point)
    db_session.flush()
    db_session.add(KnowledgePointQuestion(knowledge_point_id=other_point.id, question_id=question.id))
    db_session.commit()
    item = client.get("/api/today/quick-review").json()[0]
    assert item["id"].startswith("memory:")
    started = client.post("/api/today/quick-review/start", json={"target_id": item["id"]})
    assert started.status_code == 200, started.text
    body = started.json()
    assert body["review_token"]
    assert client.post("/api/today/quick-review/start", json={"target_id": item["id"]}).json() == body
    assert body == {
        "review_id": body["review_id"], "stem": "1+1=?", "options": [{"key": "A", "text": "2"}],
        "review_token": body["review_token"],
        "knowledge_point_id": item["knowledge_point_id"], "knowledge_point_name": "极限",
        "source_document_id": question.source_document_id, "source_locator": "p.7#1", "independent_count": 0,
    }
    assert "private" not in started.text and "SECRET" not in started.text
    rid = body["review_id"]
    for _ in range(2):
        response = client.post(f"/api/review/items/{rid}/attempt", json={
            "answer": "A", "used_hint": False, "used_answer": False,
            "idempotency_key": "wave4-independent-answer",
        })
        assert response.status_code == 200, response.text
        assert response.json()["correct"] and response.json()["evidence_recorded"]
        assert response.json()["independent_count"] == 1
        assert response.json()["source_locator"] == "p.7#1" and "SECRET" not in response.text
    assert db_session.scalar(select(func.count()).select_from(KnowledgeEvidence)) == 2
    assert db_session.scalar(select(func.count()).select_from(ReviewHistory)) == 1
    assert client.get("/api/today/quick-review").json()[0]["independent_count"] == 1


@pytest.mark.parametrize("assistance", [
    {"used_hint": True}, {"self_reported_guess": "guess", "confidence_level": "solid"},
    {"self_reported_guess": True}, {"confidence_level": "guessed"},
])
def test_assisted_correct_keeps_independent_count_and_receipt(client, db_session, assistance):
    question = seed(db_session)
    rid = db_session.scalar(select(ReviewItem.id))
    path = f"/api/review/items/{rid}/attempt"
    assert client.post(path, json={"answer": "A"}).json()["independent_count"] == 1
    payload = {"answer": "A", "idempotency_key": "quick-review-assisted", **assistance}
    first = client.post(path, json=payload)
    assert first.status_code == 200, first.text
    assert client.post(path, json=payload).json() == first.json()
    body = first.json()
    assert body["correct"] and body["evidence_recorded"] and body["independent_count"] == 1
    assert body["consecutive_correct"] == 0 and body["interval_days"] == 1 and body["status"] == "learning"
    history = db_session.get(ReviewHistory, body["attempt_ref"]["id"])
    assert body["attempt_ref"] == {"kind": "review_history", "id": history.id, "question_key": question.id}
    evidence = db_session.scalar(select(KnowledgeEvidence).where(KnowledgeEvidence.dedupe_key == f"review:{history.id}"))
    assert history.answer == "A" and evidence.correct and evidence.independent is False
    assert evidence.detail["origin_table"] == "review_history" and evidence.detail["origin_id"] == history.id
    assert evidence.detail.get("self_reported_guess") == assistance.get("self_reported_guess")
    assert db_session.scalar(select(func.count()).select_from(ReviewHistory)) == 2
    assert db_session.scalar(select(func.count()).select_from(KnowledgeEvidence)) == 2


def test_review_retry_rolls_back_when_idempotent_receipt_fails(client, db_session, monkeypatch):
    seed(db_session)
    rid = db_session.scalar(select(ReviewItem.id))
    path = f"/api/review/items/{rid}/attempt"
    payload = {"answer": "A", "idempotency_key": "quick-review-retry"}

    def fail(_result):
        raise RuntimeError("receipt unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(idempotency, "jsonable_encoder", fail)
        with pytest.raises(RuntimeError, match="receipt unavailable"):
            client.post(path, json=payload)

    assert db_session.scalar(select(func.count()).select_from(ReviewHistory)) == 0
    assert db_session.scalar(select(func.count()).select_from(KnowledgeEvidence)) == 0
    response = client.post(path, json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["independent_count"] == 1


def test_foreign_and_missing_targets_rejected(client, db_session):
    seed(db_session, "other")
    assert client.get("/api/today/quick-review").json() == []
    response = client.post("/api/today/quick-review/start", json={"target_id": "memory:other"})
    assert response.status_code == 404


def test_top_three_skips_learner_memory_query(client, db_session):
    for _ in range(5):
        seed(db_session)

    def no_learner_memory(_conn, _cursor, statement, *_args):
        assert LearnerMemory.__tablename__ not in statement.lower(), statement

    event.listen(db_session.bind, "before_cursor_execute", no_learner_memory)
    try:
        response = client.get("/api/today/quick-review")
        assert response.status_code == 200, response.text
        assert len(response.json()) == 3
    finally:
        event.remove(db_session.bind, "before_cursor_execute", no_learner_memory)
