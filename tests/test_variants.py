import copy
import json
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.llm import FakeLLM
from app.models import KnowledgeEvidence, KnowledgePoint, KnowledgePointQuestion, Question, QuestionVariant, Quiz, QuizAttempt, ReviewItem, now
from app.services.teaching import variants
from app.services.knowledge.knowledge import link_question
from app.services.knowledge.knowledge_evidence import record_question_evidence


@pytest.fixture
def wrong_question(client, quiz, db_session):
    question = quiz["questions"][0]
    point = KnowledgePoint(name="应力集中")
    db_session.add(point)
    db_session.flush()
    link_question(point, question["id"])
    db_session.commit()
    path = f"/api/quizzes/{quiz['id']}/submit"
    # Independent correct attempts certify 能独立做 before the mistake.
    answers = [{"question_id": q["id"], "answer": "A" if q["type"] == "single_choice" else "true"}
               for q in quiz["questions"]]
    for _ in range(2):
        assert client.post(path, json={"answers": answers}).status_code == 200
    answers[0]["answer"] = "B"
    response = client.post(path, json={"answers": answers})
    assert response.status_code == 200 and not response.json()["results"][0]["correct"]
    return quiz, question, point


def generate(client, wrong_question):
    quiz, question, _ = wrong_question
    return client.post(f"/api/quizzes/{quiz['id']}/questions/{question['id']}/variant")


def snapshot(db):
    tables = (Quiz, Question, QuestionVariant, QuizAttempt, KnowledgePointQuestion, KnowledgeEvidence, ReviewItem)
    counts = [db.scalar(select(func.count()).select_from(table)) for table in tables]
    points = list(db.execute(select(KnowledgePoint.id, KnowledgePoint.understanding_status,
                                   KnowledgePoint.wrong_count, KnowledgePoint.version, KnowledgePoint.updated_at)))
    return counts, points


@pytest.mark.parametrize("failure", ["empty_answer", "blank_answer", "missing_options", "blank_option", "duplicate_keys",
                                   "invalid_answer", "same_stem", "wrong_type", "bad_quote", "foreign_document", "extra_question"])
def test_invalid_variant_never_writes_or_changes_state(client, db_session, wrong_question, monkeypatch, failure):
    quiz, question, _ = wrong_question
    original = variants.generate_questions

    def corrupt(payload, hits):
        items = [item.model_dump() for item in original(payload, hits)]
        item = items[0]
        if failure == "empty_answer":
            item["answer"] = ""
        elif failure == "blank_answer":
            item["answer"] = " \n "
        elif failure == "missing_options":
            item["options"] = []
        elif failure == "blank_option":
            item["options"][0]["text"] = " "
        elif failure == "duplicate_keys":
            item["options"][1]["key"] = " a "
        elif failure == "invalid_answer":
            item["answer"] = "Z"
        elif failure == "same_stem":
            item["stem"] = question["stem"]
        elif failure == "wrong_type":
            item["type"], item["answer"], item["options"] = "true_false", "true", []
        elif failure == "bad_quote":
            item["source_quote"] = "不存在的出处"
        elif failure == "foreign_document":
            item["source_document_id"] = "foreign"
        elif failure == "extra_question":
            items.append(copy.deepcopy(item))
        return items

    monkeypatch.setattr(variants, "generate_questions", corrupt)
    before = snapshot(db_session)
    response = generate(client, wrong_question)
    assert response.status_code == 502, response.text
    assert snapshot(db_session) == before


@pytest.mark.parametrize("check", [dict(matches=False), dict(matches=True, knowledge_point_ids=["foreign"]),
                                   dict(matches=True, knowledge_point_ids=[]), dict(matches="true")])
def test_concept_check_failure_never_writes(client, db_session, wrong_question, monkeypatch, check):
    original = FakeLLM.chat

    def chat(self, messages, **kwargs):
        if "任务：变式考点核验" in messages[0]["content"]:
            return json.dumps(check)
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", chat)
    before = snapshot(db_session)
    assert generate(client, wrong_question).status_code == 502
    assert snapshot(db_session) == before


@pytest.mark.parametrize("correct", [True, False])
def test_four_step_loop_evidence_state_and_review(client, db_session, wrong_question, correct):
    quiz, original_question, point = wrong_question
    before = snapshot(db_session)
    response = generate(client, wrong_question)
    assert response.status_code == 200, response.text
    variant = response.json()
    question = variant["question"]
    assert variant["original_question_id"] == original_question["id"]
    assert variant["last_attempt"] is None
    assert "answer" not in question and "explanation" not in question
    assert question["knowledge_points"] == [{"id": point.id, "name": point.name}]
    assert question["stem"] != original_question["stem"]
    assert client.get(f"/api/variants/{variant['id']}").json() == variant
    assert generate(client, wrong_question).json() == variant  # Reuse one validated variation.
    assert client.get(f"/api/knowledge-points/{point.id}").json()["understanding_status"] == "能独立做"
    assert len(client.get(f"/api/knowledge-points/{point.id}/evidence").json()) == 3
    assert [row["id"] for row in client.get("/api/quizzes").json()] == [quiz["id"]]
    answers = [{"question_id": question["id"], "answer": "A" if correct else "B", "duration_ms": 4321}]
    path = f"/api/quizzes/{variant['quiz_id']}/submit"
    response = client.post(path, json={"answers": answers, "source": "variant"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["results"][0]["correct"] is correct
    assert result["results"][0]["correct_answer"] == "A"
    rows = client.get(f"/api/knowledge-points/{point.id}/evidence").json()
    assert len(rows) == 4
    assert rows[0]["source"] == "variant" and rows[0]["question_id"] == question["id"]
    assert rows[0]["correct"] is correct and rows[0]["duration_ms"] == 4321
    assert rows[0]["difficulty"] == "medium"
    status = client.get(f"/api/knowledge-points/{point.id}").json()["understanding_status"]
    assert status == "能独立做"
    reviews = client.get("/api/review/items", params={"due": False}).json()
    assert any(row["question_id"] == question["id"] for row in reviews) is (not correct)
    if not correct:
        row = next(row for row in reviews if row["question_id"] == question["id"])
        assert row["status"] == "learning" and row["interval_days"] == 0
    # Retrying a response lost in transit does not add evidence or another attempt.
    assert client.post(path, json={"answers": answers, "source": "variant"}).json() == result
    assert len(client.get(f"/api/knowledge-points/{point.id}/evidence").json()) == 4
    answers[0]["answer"] = "B" if correct else "A"
    assert client.post(path, json={"answers": answers, "source": "variant"}).status_code == 409
    saved = client.get(f"/api/variants/{variant['id']}").json()["last_attempt"]
    assert saved["id"] == result["attempt_id"]
    assert saved["results"] == result["results"]


def test_variant_user_isolation_and_question_scope(client, db_session, wrong_question, monkeypatch):
    quiz, question, point = wrong_question
    variant = generate(client, wrong_question).json()
    other_quiz = Quiz(title="其他测验", document_ids=[])
    db_session.add(other_quiz)
    db_session.commit()
    assert client.post(f"/api/quizzes/{other_quiz.id}/questions/{question['id']}/variant").status_code == 404
    before = snapshot(db_session)
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert generate(client, wrong_question).status_code == 404
    assert client.get(f"/api/variants/{variant['id']}").status_code == 404
    assert client.get(f"/api/quizzes/{variant['quiz_id']}").status_code == 404
    assert client.post(f"/api/quizzes/{variant['quiz_id']}/submit", json={"answers": [], "source": "variant"}).status_code == 404
    assert snapshot(db_session) == before


def test_ungraded_and_correct_questions_cannot_generate(client, quiz):
    question = quiz["questions"][0]
    path = f"/api/quizzes/{quiz['id']}/questions/{question['id']}/variant"
    assert client.post(path).status_code == 422
    assert client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": [{"question_id": question['id'], "answer": "A"}]}).status_code == 200
    assert client.post(path).status_code == 422


def test_source_cannot_be_forged_or_omitted_to_bypass_variant_evidence(client, wrong_question):
    quiz, question, point = wrong_question
    assert client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": [], "source": "variant"}).status_code == 422
    variant = generate(client, wrong_question).json()
    path = f"/api/quizzes/{variant['quiz_id']}/submit"
    assert client.post(path, json={"answers": []}).status_code == 422
    answers = [{"question_id": variant["question"]["id"], "answer": "A"}]
    assert client.post(path, json={"answers": answers}).status_code == 200
    rows = client.get(f"/api/knowledge-points/{point.id}/evidence").json()
    assert rows[0]["source"] == "variant"


def test_history_without_links_gets_validated_concept_only_after_success(client, db_session, quiz):
    question = quiz["questions"][0]
    assert client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": [{"question_id": question["id"], "answer": "B"}]}).status_code == 200
    response = client.post(f"/api/quizzes/{quiz['id']}/questions/{question['id']}/variant")
    assert response.status_code == 200, response.text
    variant = response.json()
    assert variant["question"]["knowledge_points"]
    point_id = variant["question"]["knowledge_points"][0]["id"]
    original = client.get(f"/api/quizzes/{quiz['id']}").json()["questions"][0]
    assert original["knowledge_points"][0]["id"] == point_id
    assert client.get(f"/api/knowledge-points/{point_id}/evidence").json() == []
    assert client.post(f"/api/quizzes/{variant['quiz_id']}/submit", json={"source": "variant", "answers": [
        {"question_id": variant['question']['id'], "answer": "A"}]}).status_code == 200
    assert client.get(f"/api/knowledge-points/{point_id}/evidence").json()[0]["source"] == "variant"


def test_failed_variant_preserves_proficient_level(client, db_session, wrong_question):
    quiz, question, point = wrong_question
    db_session.expire_all()
    original = db_session.get(Question, question["id"])
    for _ in range(8):
        record_question_evidence(db_session, original, source="quiz", correct=True,
                                 created_at=now() - timedelta(hours=25))
    db_session.commit()
    assert client.get(f"/api/knowledge-points/{point.id}").json()["understanding_status"] == "熟练稳定"
    variant = generate(client, wrong_question).json()
    assert client.post(f"/api/quizzes/{variant['quiz_id']}/submit", json={"source": "variant", "answers": [
        {"question_id": variant['question']['id'], "answer": "B"}]}).status_code == 200
    assert client.get(f"/api/knowledge-points/{point.id}").json()["understanding_status"] == "熟练稳定"
    result = client.post(f"/api/knowledge-points/{point.id}/recompute").json()
    assert result["understanding_status"] == "熟练稳定" and result["score"] == 10


@pytest.mark.parametrize("kind", ["true_false", "short_answer", "calculation"])
def test_variant_uses_validated_answer_for_each_question_type(client, document, kind):
    quiz = client.post("/api/quizzes/generate", json={"document_ids": [document["id"]], "count": 1, "types": [kind]}).json()
    question = quiz["questions"][0]
    path = f"/api/quizzes/{quiz['id']}/submit"
    assert client.post(path, json={"answers": [{"question_id": question["id"], "answer": ""}]}).status_code == 200
    response = client.post(f"/api/quizzes/{quiz['id']}/questions/{question['id']}/variant")
    assert response.status_code == 200, response.text
    variant = response.json()
    answer = "true" if kind == "true_false" else "测试参考答案"
    response = client.post(f"/api/quizzes/{variant['quiz_id']}/submit", json={"source": "variant", "answers": [
        {"question_id": variant["question"]["id"], "answer": answer}]})
    assert response.status_code == 200, response.text
    result = response.json()["results"][0]
    assert result["correct"] and result["correct_answer"] == answer


def test_pending_question_cannot_generate(client, document):
    quiz = client.post("/api/quizzes/generate", json={"document_ids": [document["id"]], "count": 1, "types": ["short_answer"]}).json()
    question = quiz["questions"][0]
    response = client.post(f"/api/quizzes/{quiz['id']}/submit", json={"allow_ai": False,
        "answers": [{"question_id": question["id"], "answer": "待核对答案"}]})
    assert response.json()["results"][0]["grading_status"] == "pending"
    assert client.post(f"/api/quizzes/{quiz['id']}/questions/{question['id']}/variant").status_code == 422
