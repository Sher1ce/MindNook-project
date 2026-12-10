from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import sessionmaker

from app import db
from app.config import get_settings
from app.models import Base, KnowledgeEvidence, KnowledgePoint, KnowledgePointQuestion, Question, Quiz, ReviewItem, now
from app.services.knowledge.knowledge import link_question
from app.services.knowledge.knowledge_evidence import calculate_understanding, record_question_evidence, recompute_understanding


def evidence(count, **changes):
    return [SimpleNamespace(id=str(i).zfill(4), created_at=datetime(2026, 1, 1) + timedelta(seconds=i),
                            source="quiz", correct=True, independent=True, used_hint=False, used_answer=False,
                            **changes) for i in range(count)]


@pytest.mark.parametrize("count,status", [
    (0, "没接触过"), (1, "能独立做"), (2, "能独立做"), (3, "能独立做"), (5, "能独立做"),
    (6, "能独立做"), (9, "能独立做"), (10, "能独立做"), (11, "能独立做"),
])
def test_status_thresholds_and_first_correct_gate(count, status):
    result = calculate_understanding(evidence(count))
    assert result == dict(understanding_status=status, score=count,
                          independent_correct_count=count, evidence_count=count, calibrated=True)


@pytest.mark.parametrize("hint,answer", [(True, False), (False, True), (True, True)])
def test_assistance_deducts_once_even_when_correct(hint, answer):
    rows = evidence(4)
    rows[-1].used_hint, rows[-1].used_answer = hint, answer
    result = calculate_understanding(rows)
    assert result["score"] == 3
    assert result["independent_correct_count"] == 3
    assert result["understanding_status"] == "能独立做"


def test_low_scores_and_recent_three_must_all_be_independent():
    rows = evidence(5)
    for row in rows[2:]:
        row.used_answer = True
    assert calculate_understanding(rows)["score"] == 2
    assert calculate_understanding(rows)["understanding_status"] == "能独立做"
    rows = evidence(11)
    rows[-1].correct = False
    assert calculate_understanding(rows)["score"] == 10
    assert calculate_understanding(rows)["understanding_status"] == "能独立做"
    rows += [SimpleNamespace(**{**rows[-1].__dict__, "id": str(11 + i), "correct": True,
                               "created_at": rows[-1].created_at + timedelta(seconds=i + 1)}) for i in range(3)]
    assert calculate_understanding(reversed(rows))["understanding_status"] == "能独立做"


@pytest.mark.parametrize("hours,source,score", [(23.99, "review", 1), (24, "review", 1),
                                               (48, "quiz", 2), (48, "variant", 1)])
def test_spaced_review_bonus_is_replayable(hours, source, score):
    rows = evidence(2)
    rows[-1].source = source
    rows[-1].created_at = rows[0].created_at + timedelta(hours=hours)
    assert calculate_understanding(rows)["score"] == score
    rows[0].correct = False
    assert calculate_understanding(rows)["understanding_status"] == {
        "quiz": "能独立做", "review": "见过", "variant": "能跟做"}[source]


@pytest.fixture
def linked(client, db_session):
    point = KnowledgePoint(name="证据计算")
    quiz = Quiz(title="证据测验", document_ids=[])
    db_session.add_all([point, quiz])
    db_session.flush()
    question = Question(quiz_id=quiz.id, ordinal=1, type="true_false", stem="判断命题", answer="true")
    db_session.add(question)
    db_session.flush()
    link_question(point, question.id)
    item = ReviewItem(question_id=question.id, due_at=now() - timedelta(days=1))
    db_session.add(item)
    db_session.commit()
    return point, quiz, question, item


def test_quiz_writes_evidence_and_metadata(client, linked):
    point, quiz, question, _ = linked
    path = f"/api/quizzes/{quiz.id}/submit"
    answer = dict(question_id=question.id, answer="true", duration_ms=1234, difficulty="hard")
    assert client.post(path, json={"answers": [answer]}).status_code == 200
    assert client.get(f"/api/knowledge-points/{point.id}").json()["understanding_status"] == "能独立做"
    assert client.post(path, json={"answers": [answer]}).status_code == 200
    assert client.get(f"/api/knowledge-points/{point.id}").json()["understanding_status"] == "能独立做"
    answer["used_answer"] = True
    assert client.post(path, json={"answers": [answer]}).status_code == 200
    rows = client.get(f"/api/knowledge-points/{point.id}/evidence").json()
    assert len(rows) == 3
    assert all(row["user_id"] == "local" and row["question_id"] == question.id
               and row["duration_ms"] == 1234 and row["difficulty"] == "hard" and row["source"] == "quiz" for row in rows)
    assert rows[0]["used_answer"] is True
    result = client.post(f"/api/knowledge-points/{point.id}/recompute").json()
    assert result["score"] == 2 and result["independent_correct_count"] == 2
    filtered = client.get("/api/knowledge-points", params={"understanding_status": "能独立做"}).json()
    assert [row["id"] for row in filtered] == [point.id]
    assert client.get("/api/knowledge-points", params={"understanding_status": "熟练稳定"}).json() == []


def test_review_independent_grade_and_assistance_not_self_rating(client, db_session, linked):
    point, _, _, item = linked
    path = f"/api/review/items/{item.id}/attempt"
    assert client.post(path, json={"answer": "false", "quality": 5}).status_code == 200
    assert client.post(path, json={"answer": "true", "quality": 5, "used_hint": True}).status_code == 200
    rows = client.get(f"/api/knowledge-points/{point.id}/evidence").json()
    assert len(rows) == 2 and all(row["source"] == "review" for row in rows)
    assert rows[1]["correct"] is False and rows[0]["used_hint"] is True
    result = client.post(f"/api/knowledge-points/{point.id}/recompute").json()
    assert result["score"] == 0 and result["independent_correct_count"] == 0
    db_session.refresh(item)
    # The unassisted self-rating can schedule a review, while a hint restarts the streak.
    assert item.consecutive_correct == 0 and item.interval_days == 1


def test_recompute_idempotent_and_never_changes_srs(client, db_session, linked):
    point, _, question, item = linked
    for row in evidence(2):
        db_session.add(KnowledgeEvidence(user_id="local", knowledge_point_id=point.id,
                                        question_id=question.id, correct=True, independent=True, source="quiz", created_at=row.created_at))
    db_session.commit()
    before_srs = {column.key: getattr(item, column.key) for column in ReviewItem.__table__.columns}
    path = f"/api/knowledge-points/{point.id}/recompute"
    first = client.post(path)
    assert first.status_code == 200 and first.json()["understanding_status"] == "能独立做"
    db_session.refresh(point)
    snapshot = point.version, point.updated_at
    assert client.post(path).json() == first.json()
    db_session.refresh(point)
    db_session.refresh(item)
    assert (point.version, point.updated_at) == snapshot
    assert {column.key: getattr(item, column.key) for column in ReviewItem.__table__.columns} == before_srs
    assert len(client.get(f"/api/knowledge-points/{point.id}/evidence").json()) == 2


def test_evidence_user_isolation(client, db_session, linked, monkeypatch):
    point, _, question, _ = linked
    # Even malformed historical evidence with a different owner is ignored.
    db_session.add(KnowledgeEvidence(user_id="other", knowledge_point_id=point.id,
                                    question_id=question.id, correct=True, source="quiz"))
    db_session.commit()
    assert client.get(f"/api/knowledge-points/{point.id}/evidence").json() == []
    assert client.post(f"/api/knowledge-points/{point.id}/recompute").json()["score"] == 0
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get(f"/api/knowledge-points/{point.id}/evidence").status_code == 404
    assert client.post(f"/api/knowledge-points/{point.id}/recompute").status_code == 404
    assert client.get("/api/knowledge-points").json() == []


def test_foreign_link_does_not_receive_evidence(client, db_session, linked):
    point, _, question, _ = linked
    foreign = KnowledgePoint(user_id="other", name="其他用户的知识点")
    db_session.add(foreign)
    db_session.flush()
    db_session.add(KnowledgePointQuestion(knowledge_point_id=foreign.id, question_id=question.id))
    db_session.commit()
    record_question_evidence(db_session, question, source="variant", correct=True)
    db_session.commit()
    rows = list(db_session.scalars(select(KnowledgeEvidence)))
    assert len(rows) == 1 and rows[0].knowledge_point_id == point.id and rows[0].source == "variant"


def test_reference_correction_is_not_independent_success(client, db_session, linked):
    point, quiz, question, _ = linked
    question.type = "short_answer"
    db_session.commit()
    response = client.post(f"/api/quizzes/{quiz.id}/questions/{question.id}/answer-correction",
                           json={"answer": "用户纠正的参考答案"})
    assert response.status_code == 200
    rows = client.get(f"/api/knowledge-points/{point.id}/evidence").json()
    assert len(rows) == 1 and rows[0]["source"] == "correction" and rows[0]["used_answer"] is True
    result = client.post(f"/api/knowledge-points/{point.id}/recompute").json()
    assert result["score"] == 0 and result["understanding_status"] == "见过"


def test_review_bonus_check_is_read_only_and_question_difficulty(client, db_session, linked):
    point, _, question, item = linked
    question.difficulty = "hard"
    db_session.add(KnowledgeEvidence(user_id="local", knowledge_point_id=point.id,
                                    question_id=question.id, correct=True, independent=True, source="quiz",
                                    created_at=now() - timedelta(hours=25)))
    db_session.commit()
    assert client.post(f"/api/review/items/{item.id}/check", json={"answer": "true"}).status_code == 200
    assert len(client.get(f"/api/knowledge-points/{point.id}/evidence").json()) == 1
    response = client.post(f"/api/review/items/{item.id}/attempt",
                           json={"answer": "true", "duration_ms": 100, "difficulty": "easy"})
    assert response.status_code == 200
    result = client.post(f"/api/knowledge-points/{point.id}/recompute").json()
    assert result["score"] == 1 and result["understanding_status"] == "能独立做"
    rows = client.get(f"/api/knowledge-points/{point.id}/evidence").json()
    assert rows[0]["duration_ms"] == 100 and rows[0]["difficulty"] == "hard"


def test_pending_grades_do_not_become_evidence(client, db_session, linked):
    point, quiz, question, _ = linked
    question.type = "short_answer"
    db_session.commit()
    response = client.post(f"/api/quizzes/{quiz.id}/submit", json={
        "answers": [{"question_id": question.id, "answer": "待核对答案"}], "allow_ai": False,
    })
    assert response.status_code == 200 and response.json()["pending_count"] == 1
    assert client.get(f"/api/knowledge-points/{point.id}/evidence").json() == []


def test_merge_and_question_deletion_preserve_evidence(client, db_session, linked):
    point, quiz, question, _ = linked
    target = KnowledgePoint(name="合并目标")
    db_session.add(target)
    db_session.commit()
    for _ in range(2):
        record_question_evidence(db_session, question, source="quiz", correct=True)
    db_session.commit()
    response = client.patch(f"/api/knowledge-points/{point.id}", json={"name": target.name})
    assert response.status_code == 200 and response.json()["id"] == target.id
    assert response.json()["understanding_status"] == "能独立做"
    assert client.delete(f"/api/quizzes/{quiz.id}").status_code == 200
    rows = client.get(f"/api/knowledge-points/{target.id}/evidence").json()
    assert len(rows) == 2 and all(row["question_id"] is None for row in rows)
    assert client.post(f"/api/knowledge-points/{target.id}/recompute").json()["score"] == 2


def test_mistake_records_correction_evidence(client):
    response = client.post("/api/mistakes", json={"question_text": "求 x²-1 的零点", "my_answer": "x=1"})
    assert response.status_code == 200
    for point in response.json()["knowledge_points"]:
        rows = client.get(f"/api/knowledge-points/{point['id']}/evidence").json()
        assert len(rows) == 1 and rows[0]["source"] == "correction" and not rows[0]["correct"]


def test_legacy_migration_is_idempotent(tmp_path, monkeypatch):
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as session:
        session.add(KnowledgePoint(id="old", name="旧知识点"))
        session.commit()
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE knowledge_evidence"))
        connection.execute(text("ALTER TABLE knowledge_points DROP COLUMN understanding_status"))
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", sessions)
    try:
        db.init_db()
        db.init_db()
        assert "knowledge_evidence" in inspect(engine).get_table_names()
        with sessions() as session:
            point = session.get(KnowledgePoint, "old")
            assert point.name == "旧知识点" and point.understanding_status == "没接触过"
            assert recompute_understanding(session, point)["score"] == 0
    finally:
        engine.dispose()
