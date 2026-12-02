from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import func, select

from app import db
from app.routers.review import today as router_today, review as router_review, words as router_words
from app.config import get_settings
from app.models import KnowledgePoint, Question, Quiz, ReviewItem, TodayKnowledgeCompletion, UserWord, WordReview
from app.models import now
from app.services.review import review_queue, srs


@pytest.fixture
def clock(monkeypatch):
    timestamp = datetime(2026, 11, 8, 15, 59)
    for module in (router_today, router_review, router_words, review_queue, srs):
        monkeypatch.setattr(module, "now", lambda: timestamp)
    return timestamp


def test_empty_today_is_read_only(client, clock, db_session):
    response = client.get("/api/today")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["date"] == "2026-11-08"
    assert data["generated_at"].endswith("+00:00")
    assert data["total"] == data["estimated_minutes"] == 0
    assert data["completed"] is False
    for key in ("reviews", "words", "knowledge_points"):
        assert data[key]["count"] == 0
        assert data[key]["items"] == []
        assert data[key]["entry_url"].startswith("/")
    assert db_session.scalar(select(func.count()).select_from(TodayKnowledgeCompletion)) == 0


def seed_review(session, key, due_at, user_id="local", question_owner=None):
    quiz = Quiz(id=f"quiz-{key}", user_id=user_id, title="任务测试")
    session.add(quiz)
    session.flush()
    question = Question(id=f"q-{key}", user_id=question_owner or user_id,
                        quiz_id=quiz.id, ordinal=0, type="short_answer", stem=key, answer="正确")
    session.add(question)
    session.flush()
    item = ReviewItem(id=key, user_id=user_id, question_id=question.id, due_at=due_at)
    session.add(item)
    return item


def test_today_due_rules_weakness_entries_and_isolation(client, clock, db_session, monkeypatch):
    seed_review(db_session, "overdue", clock - timedelta(days=3))
    seed_review(db_session, "boundary", clock)
    seed_review(db_session, "future", clock + timedelta(seconds=1))
    seed_review(db_session, "foreign", clock, "other")
    seed_review(db_session, "foreign-question", clock, question_owner="other")
    db_session.add_all([
        UserWord(word="due", due_at=clock),
        UserWord(word="later", due_at=clock + timedelta(seconds=1)),
        UserWord(word="mastered", status="mastered", due_at=clock),
        UserWord(word="secret", user_id="other", due_at=clock),
        KnowledgePoint(id="low", name="薄弱积分", wrong_count=1, understanding_status="见过"),
        KnowledgePoint(id="many", name="历史错题多", wrong_count=3, review_count=10, review_correct=10, understanding_status="能跟做"),
        KnowledgePoint(id="strong", name="熟悉概念", review_count=5, review_correct=5, understanding_status="熟练稳定"),
        KnowledgePoint(id="secret", name="他人知识", user_id="other"),
    ])
    db_session.commit()
    data = client.get("/api/today").json()
    assert [item["id"] for item in data["reviews"]["items"]] == ["overdue", "boundary"]
    assert [item["id"] for item in data["words"]["items"]] == ["due"]
    assert [item["id"] for item in data["knowledge_points"]["items"]] == ["low", "many"]
    assert data["total"] == 5
    assert data["estimated_minutes"] == 17
    assert data["completed"] is False
    review_entry = urlsplit(data["reviews"]["items"][0]["entry_url"])
    key = parse_qs(review_entry.query)["item"][0]
    assert [item["id"] for item in client.get("/api/review/items", params={"item_id": key}).json()] == [key]
    word_entry = urlsplit(data["words"]["items"][0]["entry_url"])
    word = parse_qs(word_entry.query)["word"][0]
    assert [item["word"] for item in client.get("/api/wordbook", params={"due": True, "word": word}).json()] == [word]
    for item in data["knowledge_points"]["items"]:
        key = parse_qs(urlsplit(item["entry_url"]).query)["kp"][0]
        assert client.get(f"/api/knowledge-points/{key}").status_code == 200
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    other = client.get("/api/today").json()
    assert [item["id"] for item in other["words"]["items"]] == ["secret"]
    assert client.get("/api/review/items?item_id=overdue").json() == []
    assert client.get("/api/wordbook?word=due").json() == []
    assert client.post("/api/today/knowledge/low/complete").status_code == 404


def test_knowledge_dedup_completion_retry_and_next_day(client, clock, db_session, monkeypatch):
    db_session.add_all([
        KnowledgePoint(id="first", name="积分定理", created_at=clock - timedelta(days=2)),
        KnowledgePoint(id="duplicate", name=" 积分定理 ", created_at=clock - timedelta(days=1)),
    ])
    db_session.commit()
    data = client.get("/api/today").json()
    assert data["knowledge_points"]["count"] == 1
    assert data["knowledge_points"]["items"][0]["id"] == "duplicate"
    for _ in range(2):
        assert client.post("/api/today/knowledge/duplicate/complete").json() == {"ok": True}
    db.init_db()
    done = client.get("/api/today").json()
    assert done["total"] == 0 and done["completed"] is True
    assert db_session.scalar(select(func.count()).select_from(TodayKnowledgeCompletion)) == 1
    assert db_session.get(KnowledgePoint, "first").review_count == 0
    monkeypatch.setattr(router_today, "now", lambda: clock + timedelta(minutes=1))
    tomorrow = client.get("/api/today").json()
    assert tomorrow["date"] == "2026-11-09"
    assert tomorrow["knowledge_points"]["count"] == 1
    assert tomorrow["completed"] is False
    assert client.post("/api/today/knowledge/missing/complete").status_code == 404


def test_today_applies_review_quota_and_preserves_large_word_queue(client, clock, db_session):
    for index in range(55):
        seed_review(db_session, f"review-{index:03d}", clock)
    db_session.add_all(UserWord(word=f"word-{index:03d}", due_at=clock) for index in range(510))
    db_session.commit()
    data = client.get("/api/today").json()
    assert data["reviews"]["count"] == len(data["reviews"]["items"]) == 10
    assert client.get("/api/review/stats").json()["due_today"] == data["reviews"]["count"]
    assert client.get("/api/stats").json()["review_due"] == data["reviews"]["count"]
    assert [row["id"] for row in client.get("/api/review/items").json()] == [
        row["id"] for row in data["reviews"]["items"]
    ]
    assert data["words"]["count"] == len(data["words"]["items"]) == 510
    assert data["total"] == 520
    last = data["reviews"]["items"][-1]["id"]
    assert client.get("/api/review/items", params={"due": True, "item_id": last}).json()[0]["id"] == last


def test_normal_review_entries_finish_today_tasks(client, db_session):
    timestamp = now()
    item = seed_review(db_session, "practice", timestamp - timedelta(seconds=1))
    db_session.add(UserWord(word="ability", due_at=timestamp - timedelta(seconds=1)))
    db_session.commit()
    assert client.get("/api/today").json()["total"] == 2
    assert client.post(f"/api/review/items/{item.id}/attempt", json={
        "answer": "正确", "quality": 5,
    }).status_code == 200
    assert client.get("/api/today").json()["reviews"]["count"] == 0
    assert client.post("/api/wordbook/ability/review", json={"result": "known"}).status_code == 200
    data = client.get("/api/today").json()
    assert data["total"] == data["estimated_minutes"] == 0
    assert data["completed"] is True


@pytest.mark.parametrize("kind", ["review", "word"])
def test_completed_state_uses_beijing_day(client, clock, db_session, monkeypatch, kind):
    # UTC 日期已变化、北京时间仍在同一学习日的记录也应计为今日完成。
    reviewed_at = datetime(2026, 11, 7, 16, 0)
    if kind == "review":
        item = seed_review(db_session, "done", clock + timedelta(days=1))
        item.last_reviewed_at = reviewed_at
    else:
        db_session.add(WordReview(word="done", result="known", created_at=reviewed_at))
    db_session.commit()
    assert client.get("/api/today").json()["completed"] is True
    monkeypatch.setattr(router_today, "now", lambda: clock + timedelta(minutes=1))
    assert client.get("/api/today").json()["completed"] is False
