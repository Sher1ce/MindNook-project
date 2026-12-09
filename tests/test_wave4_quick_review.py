from datetime import timedelta

from sqlalchemy import func, select

from app.models import KnowledgeEvidence, KnowledgePoint, KnowledgePointQuestion, Question, Quiz, ReviewItem, now
from app.models.memory_models import LearnerMemory


def seed(db, uid="local", due=True):
    quiz = Quiz(user_id=uid, title="复习")
    point = KnowledgePoint(user_id=uid, name="极限")
    db.add_all([quiz, point])
    db.flush()
    q = Question(user_id=uid, quiz_id=quiz.id, ordinal=1, type="single_choice", stem="1+1=?",
                 options=[{"key": "A", "text": "2", "answer": "private"}], answer="A",
                 explanation="SECRET_EXPLANATION", kp_analysis="SECRET_RUBRIC")
    db.add(q)
    db.flush()
    db.add(KnowledgePointQuestion(knowledge_point_id=point.id, question_id=q.id))
    db.add(LearnerMemory(user_id=uid, tier="chapter", knowledge_point_id=point.id,
                         title="极限薄弱", summary="容易混淆", created_at=now()-timedelta(days=8)))
    if due:
        db.add(ReviewItem(user_id=uid, question_id=q.id, due_at=now()-timedelta(days=1)))
    db.commit()
    return q


def test_due_and_memory_deduplicate_and_do_not_write(client, db_session):
    seed(db_session)
    seed(db_session, "other")
    response = client.get("/api/today/quick-review")
    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["id"].startswith("srs:")
    assert "question_id" not in response.json()[0]
    assert "SECRET" not in response.text
    assert db_session.scalar(select(func.count()).select_from(KnowledgeEvidence)) == 0


def test_memory_start_reuses_srs_and_attempt_records_once(client, db_session):
    seed(db_session, due=False)
    item = client.get("/api/today/quick-review").json()[0]
    assert item["id"].startswith("memory:")
    started = client.post("/api/today/quick-review/start", json={"target_id": item["id"]})
    assert started.status_code == 200, started.text
    assert set(started.json()) == {"review_id", "stem", "options"}
    assert "private" not in started.text and "SECRET" not in started.text
    rid = started.json()["review_id"]
    for _ in range(2):
        response = client.post(f"/api/review/items/{rid}/attempt", json={
            "answer": "A", "used_hint": False, "used_answer": False,
            "idempotency_key": "wave4-independent-answer",
        })
        assert response.status_code == 200, response.text
        assert response.json()["correct"]
    assert db_session.scalar(select(func.count()).select_from(KnowledgeEvidence)) == 1


def test_foreign_and_missing_targets_rejected(client, db_session):
    seed(db_session, "other")
    assert client.get("/api/today/quick-review").json() == []
    response = client.post("/api/today/quick-review/start", json={"target_id": "memory:other"})
    assert response.status_code == 404


def test_top_three_limit(client, db_session):
    for _ in range(5):
        seed(db_session)
    assert len(client.get("/api/today/quick-review").json()) == 3
