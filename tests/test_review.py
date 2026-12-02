from datetime import datetime, timedelta

from app.routers.review import review as router_review
from app.models import ReviewItem, now
from app.services.review import review_queue, srs


def submit_wrong(client, quiz):
    return client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": [
        {"question_id": question["id"], "answer": "错误答案"} for question in quiz["questions"]
    ]})


def test_wrong_upsert_due_filter_and_schedule(client, quiz, db_session):
    assert submit_wrong(client, quiz).json()["score"] == 0
    items_response = client.get("/api/review/items")
    assert "kp_analysis" not in items_response.text
    items = items_response.json()
    assert len(items) == 2 and items[0]["wrong_count"] == 1
    # 刚做错的题立刻进入今日待复习
    assert len(client.get("/api/review/items?due=true").json()) == 2
    stats = client.get("/api/review/stats").json()
    assert stats == {
        "due_today": 2, "total": 2, "mastered": 0,
        "by_subject": [{"id": None, "name": "未分类", "due_today": 2}],
        "reviewed_today": 0, "quota": 10,
    }
    assert submit_wrong(client, quiz).status_code == 200
    items = client.get("/api/review/items").json()
    assert len(items) == 2 and all(item["wrong_count"] == 2 for item in items)
    item = items[0]
    attempt = client.post(f"/api/review/items/{item['id']}/attempt", json={"answer": item["correct_answer"]}).json()
    assert attempt["correct"]
    assert attempt["interval_days"] == 1
    assert attempt["ease"] == 2.6
    assert datetime.fromisoformat(attempt["next_due_at"]) > datetime.fromisoformat(item["due_at"])
    # 答对后推进到明天，今日待复习只剩另一道
    assert len(client.get("/api/review/items?due=true").json()) == 1
    stored = db_session.get(ReviewItem, item["id"])
    stored.due_at = now() - timedelta(minutes=1)
    db_session.commit()
    assert len(client.get("/api/review/items?due=true").json()) == 2
    assert client.get("/api/review/stats").json() == {
        **stats, "reviewed_today": 1,
    }
    assert client.get("/api/stats").json()["review_due"] == 2
    result = client.post(f"/api/review/items/{item['id']}/attempt", json={"answer": "错"}).json()
    assert not result["correct"] and result["interval_days"] == 1 and result["ease"] == 2.4
    assert client.delete(f"/api/review/items/{item['id']}").json() == {"ok": True}
    assert len(client.get("/api/review/items").json()) == 1


def test_mastery_and_quiz_cascade(client, quiz, db_session, monkeypatch):
    submit_wrong(client, quiz)
    item = client.get("/api/review/items").json()[0]
    timestamp = now()
    for module in (srs, router_review, review_queue):
        monkeypatch.setattr(module, "now", lambda: timestamp)
    for index, interval in enumerate((1, 3, 7, 14, 30, 30), start=1):
        response = client.post(f"/api/review/items/{item['id']}/attempt", json={"answer": item["correct_answer"]})
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["consecutive_correct"] == index
        assert result["interval_days"] == interval
        assert result["status"] == ("mastered" if index >= 3 and interval >= 14 else "learning")
        assert datetime.fromisoformat(result["next_due_at"]).replace(tzinfo=None) == timestamp + timedelta(days=interval)
        timestamp += timedelta(days=interval)
    result = response.json()
    assert result["status"] == "mastered" and result["interval_days"] == 30
    assert result["ease"] == 2.8
    assert client.get("/api/review/stats").json()["mastered"] == 1
    assert client.delete(f"/api/quizzes/{quiz['id']}").status_code == 200
    assert client.get("/api/review/items").json() == []


def test_card_crud_and_document_set_null(client, document):
    response = client.post("/api/cards/generate", json={"document_ids": [document["id"]], "count": 3})
    assert response.status_code == 200, response.text
    cards = response.json()
    assert len(cards) == 3
    assert all(card["front"] and card["back"] and card["source_quote"] for card in cards)
    assert len(client.get("/api/cards", params={"document_id": document["id"]}).json()) == 3
    assert client.get("/api/stats").json()["cards"] == 3
    assert client.delete(f"/api/cards/{cards[0]['id']}").json() == {"ok": True}
    assert client.delete(f"/api/documents/{document['id']}").status_code == 200
    assert all(card["source_document_id"] is None for card in client.get("/api/cards").json())


def test_document_delete_preserves_wrong_question(client, document, quiz):
    submit_wrong(client, quiz)
    assert client.delete(f"/api/documents/{document['id']}").status_code == 200
    items = client.get("/api/review/items").json()
    assert len(items) == 2 and all(item["document_id"] is None for item in items)
    assert all(question["source_document_id"] is None
               for question in client.get(f"/api/quizzes/{quiz['id']}").json()["questions"])
