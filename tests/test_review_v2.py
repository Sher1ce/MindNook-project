"""Regression coverage for v2 scheduling, quotas, subjects and old databases."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text

from app import db
from app.routers.review import review as router_review, today as router_today
from app.config import get_settings
from app.models import Chapter, Document, Question, Quiz, ReviewItem, Subject, UserSettings
from app.services.teaching import quiz as quiz_service
from app.services.review import review_queue, srs


@pytest.fixture
def clock(monkeypatch):
    current = [datetime(2026, 11, 8, 2)]
    for module in (srs, review_queue, router_review, router_today, quiz_service):
        monkeypatch.setattr(module, "now", lambda: current[0])
    return current


@pytest.fixture
def reviews(client, db_session, clock):
    db_session.add_all([Subject(id="math", name="高数"), Subject(id="net", name="网络")])
    db_session.flush()
    db_session.add(Chapter(id="math-chapter", subject_id="math", name="微积分"))
    db_session.add(Document(id="net-doc", subject_id="net", title="TCP", source_type="text"))
    db_session.add(Quiz(id="srs-quiz", title="复习测试"))
    db_session.flush()
    for index in range(24):
        question = Question(id=f"q{index}", quiz_id="srs-quiz", ordinal=index,
                            type="short_answer", stem=f"题目 {index}", answer="答案",
                            chapter_id="math-chapter" if index < 18 else None,
                            source_document_id="net-doc" if index >= 18 else None)
        db_session.add(question)
        db_session.flush()
        db_session.add(ReviewItem(id=f"r{index}", question_id=question.id,
                                  due_at=clock[0] - timedelta(minutes=30 - index)))
    db_session.commit()
    return db_session


def attempt(client, key="r0", answer="答案", quality=None):
    body = {"answer": answer}
    if quality is not None:
        body["quality"] = quality
    return client.post(f"/api/review/items/{key}/attempt", json=body)


def assert_daily_queue(client, expected_count, reviewed, quota):
    items = client.get("/api/review/items").json()
    today = client.get("/api/today").json()["reviews"]
    stats = client.get("/api/review/stats").json()
    assert len(items) == today["count"] == stats["due_today"] == expected_count
    assert client.get("/api/stats").json()["review_due"] == expected_count
    assert [row["id"] for row in today["items"]] == [row["id"] for row in items]
    assert today["estimated_minutes"] == expected_count * 3
    assert stats["reviewed_today"] == reviewed
    assert stats["quota"] == quota
    return items


def test_quota_rotation_filter_overrides_and_today(client, reviews):
    stats = client.get("/api/review/stats").json()
    assert stats["due_today"] == stats["quota"] == 10
    assert stats["reviewed_today"] == 0
    assert {row["id"]: row["due_today"] for row in stats["by_subject"]} == {"math": 18, "net": 6}
    items = client.get("/api/review/items").json()
    assert [row["subject_id"] for row in items] == ["math", "net"] * 5
    assert len(client.get("/api/review/items?quota=5").json()) == 5
    assert len(client.get("/api/review/items?ignore_quota=true").json()) == 24
    assert len(client.get("/api/today").json()["reviews"]["items"]) == 10
    assert client.get("/api/stats").json()["review_due"] == 10
    for subject, count in (("math", 10), ("net", 6)):
        rows = client.get("/api/review/items", params={"subject_id": subject}).json()
        assert len(rows) == count
        assert all(row["subject_id"] == subject for row in rows)
    assert client.get("/api/review/items?subject_id=missing").json() == []
    assert client.put("/api/review/settings", json={"review_daily_quota": 5}).status_code == 200
    assert client.get("/api/review/settings").json() == {"review_daily_quota": 5}
    assert client.get("/api/review/stats").json()["due_today"] == 5
    assert len(client.get("/api/review/items?quota=20").json()) == 20


@pytest.mark.parametrize("quota", [0, 1, 15, 30, "5", True, None])
def test_invalid_quota(client, quota):
    assert client.put("/api/review/settings", json={"review_daily_quota": quota}).status_code == 422


def test_wrong_ten_minutes_two_attempts_and_rollover(client, reviews, clock):
    response = attempt(client, answer="错误").json()
    assert response["correct"] is False
    assert datetime.fromisoformat(response["next_due_at"]).replace(tzinfo=None) == clock[0] + timedelta(minutes=10)
    assert all(row["id"] != "r0" for row in client.get("/api/review/items?ignore_quota=true").json())
    clock[0] += timedelta(minutes=10)
    assert any(row["id"] == "r0" for row in client.get("/api/review/items?ignore_quota=true").json())
    response = attempt(client, answer="错误").json()
    assert datetime.fromisoformat(response["next_due_at"]).replace(tzinfo=None) == clock[0] + timedelta(days=1)
    assert attempt(client).status_code == 409
    assert client.get("/api/review/stats").json()["reviewed_today"] == 1
    clock[0] += timedelta(days=1)
    assert attempt(client, answer="错误").status_code == 200
    reviews.expire_all()
    item = reviews.get(ReviewItem, "r0")
    assert item.reviews_today == 1 and item.consecutive_correct == 0
    assert item.due_at == clock[0] + timedelta(minutes=10)


def test_quota_consumption_allows_one_retry(client, reviews, clock):
    assert client.put("/api/review/settings", json={"review_daily_quota": 5}).status_code == 200
    assert_daily_queue(client, 5, reviewed=0, quota=5)
    for index in range(5):
        assert attempt(client, f"r{index}", "错误" if index == 0 else "答案").status_code == 200
        assert_daily_queue(client, 4 - index, reviewed=index + 1, quota=5)
    assert client.get("/api/review/items").json() == []
    clock[0] += timedelta(minutes=10) - timedelta(seconds=1)
    assert_daily_queue(client, 0, reviewed=5, quota=5)
    clock[0] += timedelta(seconds=1)
    items = assert_daily_queue(client, 1, reviewed=5, quota=5)
    assert [row["id"] for row in items] == ["r0"]
    assert client.get("/api/review/stats").json()["due_today"] == 1
    assert attempt(client, answer="错误").status_code == 200
    assert client.get("/api/review/items").json() == []
    assert_daily_queue(client, 0, reviewed=5, quota=5)
    assert attempt(client).status_code == 409
    clock[0] += timedelta(days=1)
    assert_daily_queue(client, 5, reviewed=0, quota=5)


def test_quiz_wrong_resets_streak_and_preserves_retry_delay(client, reviews, clock):
    attempt(client)
    quiz_service.record_wrongs(reviews, [reviews.get(Question, "q0")])
    reviews.commit()
    reviews.expire_all()
    item = reviews.get(ReviewItem, "r0")
    assert item.consecutive_correct == 0 and item.status == "learning"
    assert item.due_at == clock[0] + timedelta(minutes=10)
    assert item.reviews_today == 1
    clock[0] += timedelta(minutes=10)
    attempt(client, answer="错误")
    reviews.expire_all()
    quiz_service.record_wrongs(reviews, [reviews.get(Question, "q0")])
    reviews.commit()
    reviews.expire_all()
    assert reviews.get(ReviewItem, "r0").due_at == clock[0] + timedelta(days=1)
    assert client.get("/api/review/items?item_id=r0&ignore_quota=true").json() == []


def test_ladder_mastery_reset_and_history(client, reviews, clock):
    reviewed_at = []
    for index, interval in enumerate([1, 3, 7, 14, 30, 30]):
        reviewed_at.append(clock[0])
        response = attempt(client).json()
        assert response["interval_days"] == interval
        assert response["consecutive_correct"] == index + 1
        assert response["status"] == ("mastered" if interval >= 14 else "learning")
        clock[0] += timedelta(days=interval)
    history = client.get("/api/review/items/r0/history").json()
    assert len(history) == 6
    assert history[0]["status"] == "mastered" and history[-1]["interval_days"] == 1
    assert [row["interval_days"] for row in history] == [30, 30, 14, 7, 3, 1]
    assert [datetime.fromisoformat(row["created_at"]).replace(tzinfo=None) for row in history] == reviewed_at[::-1]
    response = attempt(client, quality=1).json()
    assert response["correct"] is True
    assert response["consecutive_correct"] == 0 and response["status"] == "learning"
    reviews.expire_all()
    assert reviews.get(ReviewItem, "r0").wrong_count == 2


def test_check_is_readonly_and_defer_is_subject_scoped(client, reviews, clock):
    reveal = client.post("/api/review/items/r0/check", json={"answer": "答案"})
    revealed = reveal.json()
    # 答案揭示语义不变（correct/correct_answer/explanation 仍在），内部笔记不下发。
    assert revealed["correct"] and "correct_answer" in revealed and "explanation" in revealed
    assert "kp_analysis" not in reveal.text
    assert client.get("/api/review/items/r0/history").json() == []
    assert client.get("/api/review/stats").json()["reviewed_today"] == 0
    assert client.post("/api/review/defer", json={"subject_id": "math"}).status_code == 200
    assert all(row["subject_id"] == "net" for row in client.get("/api/review/items").json())
    reviews.expire_all()
    assert reviews.get(ReviewItem, "r0").due_at == clock[0] + timedelta(days=1)
    assert client.post("/api/review/defer", json={}).status_code == 200
    assert client.get("/api/review/stats").json()["due_today"] == 0


def test_isolation(client, reviews, monkeypatch):
    client.put("/api/review/settings", json={"review_daily_quota": 20})
    attempt(client)
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get("/api/review/subjects").json() == []
    assert client.get("/api/review/items?ignore_quota=true&due=false").json() == []
    assert client.get("/api/review/stats").json()["quota"] == 10
    assert client.get("/api/review/items/r0/history").status_code == 404
    assert attempt(client).status_code == 404
    client.post("/api/review/defer", json={})
    monkeypatch.setattr(get_settings(), "default_user_id", "local")
    assert client.get("/api/review/settings").json()["review_daily_quota"] == 20
    assert client.get("/api/review/stats").json()["due_today"] == 19


def test_beijing_midnight_resets_daily_count(client, reviews, clock):
    clock[0] = datetime(2026, 11, 8, 15, 59)
    assert_daily_queue(client, 10, reviewed=0, quota=10)
    attempt(client, answer="错误")
    assert client.get("/api/review/stats").json()["reviewed_today"] == 1
    assert_daily_queue(client, 9, reviewed=1, quota=10)
    clock[0] += timedelta(minutes=2)
    assert client.get("/api/review/stats").json()["reviewed_today"] == 0
    assert_daily_queue(client, 10, reviewed=0, quota=10)
    assert attempt(client, answer="错误").status_code == 200
    assert_daily_queue(client, 9, reviewed=1, quota=10)
    reviews.expire_all()
    assert reviews.get(ReviewItem, "r0").reviews_today == 1


def test_old_database_migration_is_idempotent(client, reviews):
    reviews.close()
    with db.engine.begin() as connection:
        connection.execute(text("UPDATE review_items SET status='mastered'"))
        for column in ("consecutive_correct", "last_review_date", "reviews_today"):
            connection.execute(text(f"ALTER TABLE review_items DROP COLUMN {column}"))
    db.init_db()
    db.init_db()
    with db.SessionLocal() as session:
        item = session.get(ReviewItem, "r0")
        assert item.consecutive_correct == item.reviews_today == 0
        assert item.last_review_date is None
        assert item.status == "learning"
    assert client.get("/api/review/stats").json()["due_today"] == 10
