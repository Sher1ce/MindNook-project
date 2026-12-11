import json
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app import db
from app.config import get_settings
from app.llm import FakeLLM, LLMError
from app.models import (
    Chunk, Document, KnowledgePoint, KnowledgePointDocument, KnowledgePointQuestion,
    Question, Quiz, QuizAttempt, ReviewItem, now,
)
from app.services.teaching import answer_key
from app.services.knowledge import knowledge
from app.services.knowledge.knowledge import link_document, link_question, mastery_of, touch


def post(client, path, payload=None):
    response = client.post(f"/api{path}", json=payload) if payload is not None else client.post(f"/api{path}")
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def summarized(client, document):
    return post(client, f"/documents/{document['id']}/summarize")


@pytest.fixture
def mistake(client):
    return post(client, "/mistakes", {"question_text": "求 x²-1 的零点", "my_answer": "x=1",
                                      "correct_answer": "x=±1"})


def test_document_summary_roundtrip(client, document, summarized):
    assert document["summary_status"] == "none"
    assert summarized["document_id"] == document["id"]
    assert summarized["summary"] and summarized["elapsed_ms"] >= 0
    assert 5 <= len(summarized["knowledge_points"]) <= 15
    assert all(kp["document_ids"] == [document["id"]] for kp in summarized["knowledge_points"])
    current = client.get(f"/api/documents/{document['id']}/summary").json()
    assert current == {"summary": summarized["summary"], "status": "ready",
                       "knowledge_points": summarized["knowledge_points"]}
    assert client.get(f"/api/documents/{document['id']}").json()["summary_status"] == "ready"


def test_initial_summary(client, document):
    assert client.get(f"/api/documents/{document['id']}/summary").json() == {
        "summary": None, "status": "none", "knowledge_points": [],
    }


def test_repeated_summary_merges_names_and_preserves_old_links(client, document, summarized, mistake, monkeypatch):
    before = client.get("/api/knowledge-points").json()
    original = FakeLLM.chat

    def renamed(self, messages, **kwargs):
        data = json.loads(original(self, messages, **kwargs))
        for kp in data["knowledge_points"]:
            kp.update(name="  " + kp["name"] + "！  ", summary="更加完整且较长的知识点概述。", importance=5)
        return json.dumps(data)

    monkeypatch.setattr(FakeLLM, "chat", renamed)
    again = post(client, f"/documents/{document['id']}/summarize")
    assert {kp["id"] for kp in again["knowledge_points"]} == {kp["id"] for kp in summarized["knowledge_points"]}
    assert len(client.get("/api/knowledge-points").json()) == len(before)
    kp = client.get(f"/api/knowledge-points/{mistake['knowledge_points'][0]['id']}").json()
    assert kp["questions"][0]["id"] == mistake["question"]["id"]
    assert kp["wrong_count"] == 1 and kp["importance"] == 5
    assert kp["summary"] == "更加完整且较长的知识点概述。"


def test_summary_does_not_delete_points_absent_from_regeneration(client, document, summarized, monkeypatch):
    original = FakeLLM.chat

    def changed(self, messages, **kwargs):
        data = json.loads(original(self, messages, **kwargs))
        data["knowledge_points"][0]["name"] = "新知识点"
        return json.dumps(data)

    monkeypatch.setattr(FakeLLM, "chat", changed)
    post(client, f"/documents/{document['id']}/summarize")
    points = client.get(f"/api/documents/{document['id']}/summary").json()["knowledge_points"]
    assert len(points) == 6
    assert summarized["knowledge_points"][0]["id"] in {kp["id"] for kp in points}


@pytest.mark.parametrize("shape", ["array", "wrapped", "singleton"])
def test_summary_accepts_json_shapes_and_uses_first_eight_chunks(client, document, db_session, monkeypatch, shape):
    db_session.query(Chunk).filter(Chunk.document_id == document["id"]).delete()
    # 倒序插入，验证按 ordinal 而非插入顺序截取。
    for ordinal in range(12, 0, -1):
        db_session.add(Chunk(document_id=document["id"], ordinal=ordinal, text=f"片段{ordinal}"))
    db_session.commit()
    original = FakeLLM.chat

    def wrapped(self, messages, **kwargs):
        assert kwargs["json_mode"] is True
        payload = json.loads(messages[1]["content"])
        assert [source["text"] for source in payload["sources"]] == [f"片段{i}" for i in range(1, 9)]
        data = json.loads(original(self, messages, **kwargs))
        value = {"array": data["knowledge_points"], "wrapped": {"data": data}, "singleton": [data]}[shape]
        return json.dumps(value)

    monkeypatch.setattr(FakeLLM, "chat", wrapped)
    assert len(post(client, f"/documents/{document['id']}/summarize")["knowledge_points"]) == 5


@pytest.mark.parametrize("failure", ["json", "schema", "llm"])
def test_summary_failure_retries_once_and_persists_failed(client, document, summarized, monkeypatch, failure):
    calls = []

    def broken(*args, **kwargs):
        calls.append(1)
        if failure == "llm":
            raise LLMError("模拟模型失败")
        return "无效 JSON" if failure == "json" else '{"summary": "摘要", "knowledge_points": []}'

    monkeypatch.setattr(FakeLLM, "chat", broken)
    assert client.post(f"/api/documents/{document['id']}/summarize").status_code == 502
    assert len(calls) == 2
    current = client.get(f"/api/documents/{document['id']}/summary").json()
    assert current["status"] == "failed" and current["summary"] == summarized["summary"]
    assert len(current["knowledge_points"]) == 5
    assert client.get(f"/api/documents/{document['id']}").json()["summary_status"] == "failed"


def test_summary_retry_then_success(client, document, monkeypatch):
    original = FakeLLM.chat
    calls = []

    def flaky(self, messages, **kwargs):
        calls.append(1)
        return "坏 JSON" if len(calls) == 1 else original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", flaky)
    post(client, f"/documents/{document['id']}/summarize")
    assert len(calls) == 2


def test_summary_missing_key_and_no_chunks(client, document, monkeypatch, db_session):
    monkeypatch.delenv("TESTING")
    assert client.post(f"/api/documents/{document['id']}/summarize").status_code == 503
    assert client.get(f"/api/documents/{document['id']}/summary").json()["status"] == "failed"
    db_session.query(Chunk).filter(Chunk.document_id == document["id"]).delete()
    db_session.commit()
    assert client.post(f"/api/documents/{document['id']}/summarize").status_code == 502


def test_manual_mistake_and_response_links(client, mistake, db_session):
    question, item = mistake["question"], mistake["review_item"]
    UUID(question["id"])
    assert question["stem"] == "求 x²-1 的零点" and question["type"] == "short_answer"
    assert question["answer"] == "x=±1" and question["explanation"]
    assert "kp_analysis" not in question
    # 列仍保留在库内，供内部判分/核验使用；只是不再下发。
    assert db_session.get(Question, question["id"]).kp_analysis
    assert item["interval_days"] == 0 and datetime.fromisoformat(item["due_at"]) < datetime.now(timezone.utc)
    assert all(kp["wrong_count"] == 1 and kp["mastery"] == 35 for kp in mistake["knowledge_points"])
    review = client.get("/api/review/items?due=true").json()[0]
    assert review["id"] == item["id"] and review["document_id"] is None
    assert "kp_analysis" not in review
    refs = [{"id": kp["id"], "name": kp["name"]} for kp in mistake["knowledge_points"]]
    assert review["knowledge_points"] == refs
    quizzes = client.get("/api/quizzes").json()
    assert len(quizzes) == 1 and quizzes[0]["title"] == "手动录入"
    fetched = client.get(f"/api/quizzes/{quizzes[0]['id']}").json()["questions"][0]
    assert fetched["knowledge_points"] == refs and "kp_analysis" not in fetched
    assert "answer" not in fetched
    assert db_session.scalar(select(func.count()).select_from(Question)) == 1


def test_mistake_image_ocr_and_document_context(client, document, db_session, monkeypatch):
    subject = post(client, "/subjects", {"name": "数学"})
    image = Document(title="题目截图", source_type="image", status="ready")
    db_session.add(image)
    db_session.flush()
    db_session.add(Chunk(document_id=image.id, ordinal=1, text="OCR：求方程的解"))
    db_session.commit()
    original = FakeLLM.chat

    def capture(self, messages, **kwargs):
        if "任务：错题解析" not in messages[0]["content"]:
            return original(self, messages, **kwargs)
        payload = json.loads(messages[1]["content"])
        assert "OCR：求方程的解" in payload["image_context"]
        assert payload["sources"][0]["document_id"] == document["id"]
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", capture)
    result = post(client, "/mistakes", {"question_text": "请解题", "subject_id": subject["id"],
                                       "document_id": document["id"], "image_document_id": image.id})
    assert result["question"]["answer"] == "测试参考答案"
    assert all(kp["subject_name"] == "数学" and kp["document_ids"] == [document["id"]]
               for kp in result["knowledge_points"])
    assert client.get("/api/review/items").json()[0]["document_id"] == document["id"]


def test_mistake_failure_is_atomic(client, monkeypatch, db_session):
    monkeypatch.setattr(FakeLLM, "chat", lambda *args, **kwargs: "{}")
    assert client.post("/api/mistakes", json={"question_text": "题目"}).status_code == 502
    for model in (Quiz, Question, ReviewItem, KnowledgePoint, KnowledgePointQuestion):
        assert db_session.scalar(select(func.count()).select_from(model)) == 0


@pytest.mark.parametrize("payload,status", [
    ({"question_text": "  "}, 422), ({"question_text": "题目", "subject_id": "missing"}, 400),
    ({"question_text": "题目", "document_id": "missing"}, 404),
    ({"question_text": "题目", "image_document_id": "missing"}, 404),
])
def test_mistake_invalid_input(client, payload, status):
    assert client.post("/api/mistakes", json=payload).status_code == status
    assert client.get("/api/quizzes").json() == []


def test_nonimage_context_rejected(client, document):
    assert client.post("/api/mistakes", json={"question_text": "题目", "image_document_id": document["id"]}).status_code == 400


def test_quiz_wrong_and_review_update_mastery(client, mistake, db_session):
    quiz = next(q for q in client.get("/api/quizzes").json() if q["title"] == "手动录入")
    kp_id = mistake["knowledge_points"][0]["id"]
    result = post(client, f"/quizzes/{quiz['id']}/submit", {"answers": []})
    assert result["score"] == 0
    kp = client.get(f"/api/knowledge-points/{kp_id}").json()
    assert kp["wrong_count"] == 2 and kp["mastery"] == 20
    assert kp["questions"][0]["wrong_count"] == 2
    item_id = mistake["review_item"]["id"]
    result = post(client, f"/review/items/{item_id}/attempt", {"answer": mistake["question"]["answer"]})
    assert result["correct"]
    kp = client.get(f"/api/knowledge-points/{kp_id}").json()
    assert kp["review_count"] == kp["review_correct"] == 1 and kp["mastery"] == 30
    assert kp["wrong_count"] == 2
    post(client, f"/review/items/{item_id}/attempt", {"answer": "错"})
    kp = client.get(f"/api/knowledge-points/{kp_id}").json()
    assert kp["review_count"] == 2 and kp["review_correct"] == 1
    assert kp["mastery"] == 20 and kp["wrong_count"] == 2
    assert kp["questions"][0]["wrong_count"] == 3
    assert db_session.get(KnowledgePoint, kp_id).mastery == 20


def test_correct_quiz_does_not_count_as_review(client, mistake):
    quiz = next(q for q in client.get("/api/quizzes").json() if q["title"] == "手动录入")
    post(client, f"/quizzes/{quiz['id']}/submit", {"answers": [
        {"question_id": mistake["question"]["id"], "answer": mistake["question"]["answer"]},
    ]})
    kp = client.get(f"/api/knowledge-points/{mistake['knowledge_points'][0]['id']}").json()
    assert kp["wrong_count"] == 1 and kp["review_count"] == 0 and kp["mastery"] == 35


def test_grading_failure_rolls_back_counts_and_attempts(client, mistake, monkeypatch, db_session):
    quiz = next(q for q in client.get("/api/quizzes").json() if q["title"] == "手动录入")
    monkeypatch.setattr(FakeLLM, "chat", lambda *args, **kwargs: "{}")
    assert client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": [
        {"question_id": mistake["question"]["id"], "answer": "有内容"},
    ]}).status_code == 502
    assert client.post(f"/api/review/items/{mistake['review_item']['id']}/attempt", json={"answer": "有内容"}).status_code == 502
    kp = db_session.get(KnowledgePoint, mistake["knowledge_points"][0]["id"])
    assert kp.wrong_count == 1 and kp.review_count == 0
    assert db_session.scalar(select(func.count()).select_from(QuizAttempt)) == 0


@pytest.mark.parametrize("wrong,reviews,correct,expected", [
    (0, 0, 0, 50), (1, 0, 0, 35), (4, 0, 0, 0), (100, 0, 0, 0),
    (0, 5, 5, 100), (0, 100, 100, 100), (0, 5, 0, 0),
    (0, 100, 95, 50), (100, 100, 100, 40), (2, 3, 2, 30),
])
def test_mastery_formula_and_caps(wrong, reviews, correct, expected):
    kp = SimpleNamespace(wrong_count=wrong, review_count=reviews, review_correct=correct, last_activity_at=now())
    assert mastery_of(kp) == expected


@pytest.mark.parametrize("days,expected", [(0, 50), (7, 50), (7.01, 45), (14, 40.5), (21, 36.5), (28, 35), (3650, 35), (-2, 50)])
def test_mastery_decay_boundaries(monkeypatch, days, expected):
    fixed = datetime(2026, 11, 3)
    monkeypatch.setattr(knowledge, "now", lambda: fixed)
    kp = SimpleNamespace(wrong_count=0, review_count=0, review_correct=0,
                         last_activity_at=fixed - timedelta(days=days))
    assert mastery_of(kp) == expected
    kp.last_activity_at = kp.last_activity_at.replace(tzinfo=timezone.utc)
    assert mastery_of(kp) == expected


def test_touch_refreshes_decayed_mastery(monkeypatch):
    fixed = datetime(2026, 11, 3)
    monkeypatch.setattr(knowledge, "now", lambda: fixed)
    kp = SimpleNamespace(wrong_count=0, review_count=0, review_correct=0,
                         mastery=35, last_activity_at=fixed - timedelta(days=50))
    touch(kp, correct=True)
    assert kp.mastery == 60 and kp.last_activity_at == fixed
    assert kp.review_count == kp.review_correct == 1
    touch(kp, wrong=True)
    assert kp.mastery == 45 and kp.wrong_count == 1 and kp.review_count == 1


def test_knowledge_crud_filters_and_name_merge(client):
    subject = post(client, "/subjects", {"name": "数学"})
    kp = post(client, "/knowledge-points", {"name": "  极限！ ", "summary": "原概述", "importance": 2,
                                            "subject_id": subject["id"]})
    UUID(kp["id"])
    assert kp["mastery"] == 50 and kp["subject_name"] == "数学"
    merged = post(client, "/knowledge-points", {"name": "极限", "summary": "更长的概述内容", "detail": "定义与要点",
                                                "importance": 5, "subject_id": subject["id"]})
    assert merged["id"] == kp["id"] and merged["summary"] == "更长的概述内容"
    lower = post(client, "/knowledge-points", {"name": "极限。", "summary": "短", "importance": 1,
                                               "subject_id": subject["id"]})
    assert lower["summary"] == merged["summary"] and lower["importance"] == 5
    other = post(client, "/knowledge-points", {"name": "极限", "importance": 1})
    assert other["id"] != kp["id"]
    assert client.get("/api/knowledge-points", params={"subject_id": subject["id"], "q": "极限"}).json() == [
        {**merged, "grouped_records": []},
    ]
    assert client.get("/api/knowledge-points?subject_id=none").json() == [{**other, "grouped_records": []}]
    assert client.get("/api/knowledge-points?q=不存在").json() == []
    assert client.get("/api/knowledge-points?sort=importance").json()[0]["id"] == kp["id"]
    changed = client.patch(f"/api/knowledge-points/{kp['id']}", json={"name": "导数", "summary": "短概述",
                           "importance": 1, "subject_id": None}).json()
    assert changed["name"] == "导数" and changed["summary"] == "短概述" and changed["subject_name"] is None
    assert client.patch(f"/api/knowledge-points/{kp['id']}", json={}).json() == changed
    assert client.delete(f"/api/knowledge-points/{kp['id']}").json() == {"ok": True}
    assert client.get(f"/api/knowledge-points/{kp['id']}").status_code == 404


def test_link_deduplication_details_and_delete_cascade(client, document, mistake, db_session):
    kp = db_session.get(KnowledgePoint, mistake["knowledge_points"][0]["id"])
    for _ in range(2):
        link_document(kp, document["id"])
        link_question(kp, mistake["question"]["id"])
    db_session.commit()
    detail = client.get(f"/api/knowledge-points/{kp.id}").json()
    assert detail["documents"] == [{"id": document["id"], "title": document["title"]}]
    assert detail["questions"] == [{"id": mistake["question"]["id"], "stem": mistake["question"]["stem"],
                                     "type": "short_answer", "wrong_count": 1}]
    assert client.delete(f"/api/knowledge-points/{kp.id}").status_code == 200
    assert db_session.scalar(select(func.count()).select_from(KnowledgePointDocument)) == 0
    assert db_session.scalar(select(func.count()).select_from(KnowledgePointQuestion).where(
        KnowledgePointQuestion.knowledge_point_id == kp.id)) == 0
    assert len(client.get("/api/review/items").json()) == 1


def test_patch_collision_preserves_history_and_links(client, document, mistake, db_session):
    source = mistake["knowledge_points"][0]
    target = post(client, "/knowledge-points", {"name": "合并目标", "importance": 5, "summary": "很长的目标概述"})
    kp = db_session.get(KnowledgePoint, source["id"])
    link_document(kp, document["id"])
    db_session.commit()
    response = client.patch(f"/api/knowledge-points/{source['id']}", json={"name": "合并目标！"})
    assert response.status_code == 200, response.text
    merged = response.json()
    assert merged["id"] == target["id"] and merged["wrong_count"] == 1
    assert merged["importance"] == 5 and merged["document_ids"] == [document["id"]]
    detail = client.get(f"/api/knowledge-points/{target['id']}").json()
    assert detail["questions"][0]["id"] == mistake["question"]["id"]
    assert client.get(f"/api/knowledge-points/{source['id']}").status_code == 404


def test_patch_collision_keeps_longer_original_text_and_larger_importance(client):
    source = post(client, "/knowledge-points", {"name": "源知识点", "summary": "原知识点较长的概述",
                                               "detail": "原知识点较长的详细解释", "importance": 5})
    target = post(client, "/knowledge-points", {"name": "目标知识点", "summary": "概述", "detail": "解释", "importance": 2})
    response = client.patch(f"/api/knowledge-points/{source['id']}", json={
        "name": target["name"], "summary": "短", "detail": "短", "importance": 1,
    })
    assert response.status_code == 200, response.text
    merged = response.json()
    assert merged["id"] == target["id"]
    assert merged["summary"] == source["summary"] and merged["detail"] == source["detail"]
    assert merged["importance"] == 5


def test_quiz_later_grading_failure_rolls_back_earlier_mastery_updates(client, quiz, db_session, monkeypatch):
    # 首题写入错题/掌握度后，第二题判分失败，整次提交必须回滚。
    kp = KnowledgePoint(name="共同考点")
    db_session.add(kp)
    db_session.flush()
    for question in quiz["questions"]:
        link_question(kp, question["id"])
    second = db_session.get(Question, quiz["questions"][1]["id"])
    second.type = "short_answer"
    db_session.commit()
    monkeypatch.setattr(FakeLLM, "chat", lambda *args, **kwargs: "{}")
    # T36 resolves references before grading. Keep that stage successful so the
    # malformed grading response still tests rollback of the entire submission.
    monkeypatch.setattr(answer_key, "generate_answer", lambda *args: dict(
        answer="可靠的独立参考答案", steps=["推导", "验算"], confidence="high", warnings=[],
    ))
    response = client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": [
        {"question_id": question["id"], "answer": "错误"} for question in quiz["questions"]
    ]})
    assert response.status_code == 502
    db_session.expire_all()
    assert db_session.get(KnowledgePoint, kp.id).wrong_count == 0
    assert db_session.get(KnowledgePoint, kp.id).mastery == 50
    assert db_session.scalar(select(func.count()).select_from(ReviewItem)) == 0
    assert db_session.scalar(select(func.count()).select_from(QuizAttempt)) == 0


@pytest.mark.parametrize("payload", [{"name": "  "}, {"name": "！!。"}, {"name": "点", "importance": 0},
                                     {"name": "点", "importance": 6}, {"name": "点", "subject_id": "missing"}])
def test_invalid_knowledge_input(client, payload):
    assert client.post("/api/knowledge-points", json=payload).status_code in {400, 422}
    kp = post(client, "/knowledge-points", {"name": "有效名称"})
    assert client.patch(f"/api/knowledge-points/{kp['id']}", json=payload).status_code in {400, 422}


@pytest.mark.parametrize("field", ["name", "summary", "detail", "importance"])
def test_patch_null_fields_rejected(client, field):
    kp = post(client, "/knowledge-points", {"name": "知识点"})
    assert client.patch(f"/api/knowledge-points/{kp['id']}", json={field: None}).status_code == 422


def test_cram_priority_filters_decay_and_global_stats(client, db_session):
    values = [
        {"name": "薄弱重要", "understanding_status": "见过", "importance": 5, "wrong_count": 3},
        {"name": "普通", "understanding_status": "能跟做", "importance": 2},
        {"name": "掌握", "understanding_status": "熟练稳定", "review_count": 5, "review_correct": 5},
        {"name": "高分但做错过", "understanding_status": "能讲明白", "wrong_count": 1, "review_count": 5, "review_correct": 5},
        {"name": "遗忘", "understanding_status": "能独立做", "review_count": 5, "review_correct": 5, "last_activity_at": now() - timedelta(days=35)},
    ]
    for data in values:
        db_session.add(KnowledgePoint(**data))
    db_session.add(KnowledgePoint(user_id="other", name="不应显示"))
    db_session.commit()
    data = client.get("/api/cram/today").json()
    assert data["summary"] == {"total": 5, "weak": 2, "critical": 1}
    assert data["generated_at"].endswith("+00:00")
    priorities = [item["priority"] for item in data["items"]]
    assert priorities == sorted(priorities, reverse=True)
    assert {item["knowledge_point"]["name"] for item in data["items"]} == {"薄弱重要", "普通", "高分但做错过", "遗忘"}
    for item in data["items"]:
        assert item["mastery"] < 85 or item["wrong_count"] > 0
        assert "建议优先复习" in item["reason"]
        expected = .4 * (100 - item["mastery"]) + 6 * item["importance"] + 6 * min(item["wrong_count"], 5)
        assert item["priority"] == round(expected, 1)
    limited = client.get("/api/cram/today?limit=1").json()
    assert len(limited["items"]) == 1 and limited["summary"] == data["summary"]
    assert limited["items"][0] == data["items"][0]
    listing = client.get("/api/knowledge-points?sort=mastery").json()
    from app.services.knowledge.mastery_policy import level_index
    ranks = [level_index(kp["understanding_status"]) for kp in listing]
    assert ranks == sorted(ranks)
    assert client.get("/api/knowledge-points?sort=recent").json()[-1]["name"] == "遗忘"


def test_empty_cram_and_invalid_queries(client):
    assert client.get("/api/cram/today").json()["summary"] == {"total": 0, "weak": 0, "critical": 0}
    assert client.get("/api/cram/today?limit=0").status_code == 422
    assert client.get("/api/knowledge-points?sort=unknown").status_code == 422


def test_knowledge_user_isolation(client, document, summarized, mistake, monkeypatch, db_session):
    # 知识点返回顺序不保证稳定，取「有关联错题」的那个，断言才有意义
    kp_id = next(
        kp["id"] for kp in summarized["knowledge_points"]
        if client.get(f"/api/knowledge-points/{kp['id']}").json()["questions"]
    )
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get("/api/knowledge-points").json() == []
    assert client.get("/api/cram/today").json()["summary"]["total"] == 0
    assert client.get(f"/api/knowledge-points/{kp_id}").status_code == 404
    assert client.patch(f"/api/knowledge-points/{kp_id}", json={"summary": "篡改"}).status_code == 404
    assert client.delete(f"/api/knowledge-points/{kp_id}").status_code == 404
    for suffix in ("summary", "summarize"):
        method = client.get if suffix == "summary" else client.post
        assert method(f"/api/documents/{document['id']}/{suffix}").status_code == 404
    for field in ("document_id", "image_document_id"):
        assert client.post("/api/mistakes", json={"question_text": "题目", field: document["id"]}).status_code == 404
    own = post(client, "/knowledge-points", {"name": summarized["knowledge_points"][0]["name"]})
    assert own["id"] != kp_id
    kp = db_session.get(KnowledgePoint, own["id"])
    with pytest.raises(HTTPException) as exc:
        link_question(kp, mistake["question"]["id"])
    assert exc.value.status_code == 404


def test_document_subject_and_quiz_deletion_preserve_knowledge(client, document, summarized, mistake):
    # 知识点返回顺序不保证稳定，取「有关联错题」的那个，断言才有意义
    kp_id = next(
        kp["id"] for kp in summarized["knowledge_points"]
        if client.get(f"/api/knowledge-points/{kp['id']}").json()["questions"]
    )
    subject = post(client, "/subjects", {"name": "数学"})
    client.patch(f"/api/knowledge-points/{kp_id}", json={"subject_id": subject["id"]})
    assert client.delete(f"/api/subjects/{subject['id']}").status_code == 200
    assert client.get(f"/api/knowledge-points/{kp_id}").json()["subject_id"] is None
    assert client.delete(f"/api/documents/{document['id']}").status_code == 200
    detail = client.get(f"/api/knowledge-points/{kp_id}").json()
    assert detail["document_ids"] == [] and detail["documents"] == [] and detail["questions"]
    quiz = next(q for q in client.get("/api/quizzes").json() if q["title"] == "手动录入")
    assert client.delete(f"/api/quizzes/{quiz['id']}").status_code == 200
    assert client.get(f"/api/knowledge-points/{kp_id}").json()["questions"] == []


def test_legacy_knowledge_migration_preserves_rows(tmp_path, monkeypatch):
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    # 构造升级前的完整 schema：移除三个新增列及新增知识点表。
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE documents (id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(100), "
                                "created_at DATETIME, title TEXT, filename TEXT, source_type VARCHAR(20), "
                                "source_url TEXT, file_path TEXT, tags JSON, status VARCHAR(20), "
                                "char_count INTEGER, error TEXT, updated_at DATETIME)"))
        connection.execute(text("CREATE TABLE questions (id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(100), "
                                "quiz_id VARCHAR(36), ordinal INTEGER, type VARCHAR(30), stem TEXT, "
                                "options JSON, answer TEXT, explanation TEXT, source_document_id VARCHAR(36), source_quote TEXT)"))
        connection.execute(text("INSERT INTO documents (id, user_id, title) VALUES ('old-doc', 'local', '旧资料')"))
        connection.execute(text("INSERT INTO questions (id, user_id, stem) VALUES ('old-question', 'local', '旧题目')"))
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
    try:
        db.init_db()
        db.init_db()
        inspector = inspect(engine)
        assert {"knowledge_points", "kp_documents", "kp_questions"}.issubset(inspector.get_table_names())
        assert {"summary", "summary_status", "subject_id"}.issubset(
            {column["name"] for column in inspector.get_columns("documents")})
        assert "kp_analysis" in {column["name"] for column in inspector.get_columns("questions")}
        with engine.connect() as connection:
            assert connection.execute(text("SELECT title, summary, summary_status FROM documents")).one() == ("旧资料", "", "none")
            assert connection.execute(text("SELECT stem, kp_analysis FROM questions")).one() == ("旧题目", "")
            assert connection.scalar(text("PRAGMA integrity_check")) == "ok"
    finally:
        engine.dispose()


def test_knowledge_migration_failure_only_warns(client, monkeypatch, caplog):
    from sqlalchemy.engine import Connection

    original = Connection.execute
    failed_once = False

    def fail_summary(self, statement, *args, **kwargs):
        nonlocal failed_once
        if str(statement) == "PRAGMA table_info(documents)" and not failed_once:
            failed_once = True
            raise OperationalError(str(statement), {}, sqlite3.OperationalError("模拟迁移失败"))
        return original(self, statement, *args, **kwargs)

    monkeypatch.setattr(Connection, "execute", fail_summary)
    db.init_db()
    assert "知识点迁移失败" in caplog.text
    assert client.get("/api/health").status_code == 200
