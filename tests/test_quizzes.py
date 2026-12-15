import json
from types import SimpleNamespace

from orchestrator_test_helpers import approve_review

from app.llm import FakeLLM
from app.services.teaching.quiz import grade_question


def test_boolean_keys_and_literal_answers():
    for expected, submitted, correct in [
        ("true", "T", True), ("F", "false", True), ("false", "错误", True),
        ("true", "F", False), ("false", "T", False), ("true", "true or false", False),
    ]:
        question = SimpleNamespace(type="true_false", answer=expected, explanation="")
        assert grade_question(question, submitted).correct is correct
    question = SimpleNamespace(type="single_choice", answer="true", explanation="")
    assert not grade_question(question, "T").correct


def test_generate_hidden_answers_and_full_score(client, quiz):
    assert len(quiz["questions"]) == 2
    for question in quiz["questions"]:
        assert "answer" not in question and "explanation" not in question
        assert "kp_analysis" not in question
        assert question["source_quote"]
    detail_response = client.get(f"/api/quizzes/{quiz['id']}")
    detail = detail_response.json()
    assert detail == quiz
    # 内部笔记不下发：题目接口（含详情与列表）字符串级不得出现 kp_analysis。
    assert "kp_analysis" not in detail_response.text
    assert "kp_analysis" not in client.get("/api/quizzes").text
    answers = [{"question_id": question["id"], "answer": " a " if question["type"] == "single_choice" else " T "}
               for question in quiz["questions"]]
    result = client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": answers}).json()
    assert result["score"] == 100 and result["correct_count"] == result["total"] == 2
    assert client.get("/api/quizzes").json()[0]["last_score"] == 100
    assert client.get("/api/review/items").json() == []
    assert client.delete(f"/api/quizzes/{quiz['id']}").json() == {"ok": True}
    assert client.get("/api/quizzes").json() == []


def test_short_answer_partial_credit_preserves_reference(client, document):
    quiz = client.post("/api/quizzes/generate", json={"count": 2, "types": ["short_answer"]}).json()
    answers = [{"question_id": question["id"], "answer": "测试参考答案" if index == 0 else "测试"}
               for index, question in enumerate(quiz["questions"])]
    result = client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": answers}).json()
    assert result["score"] == 75 and result["correct_count"] == 1
    assert result["results"][1]["correct_answer"] == "测试参考答案"
    assert "测试模式" in result["results"][1]["explanation"]
    review = client.get("/api/review/items").json()
    assert len(review) == 1 and review[0]["correct_answer"] == "测试参考答案"


def test_generation_retries_and_invalid_json_502(client, document, monkeypatch, caplog):
    calls = []
    original = FakeLLM.chat

    @approve_review
    def once(self, messages, **kwargs):
        calls.append(messages)
        return "坏 JSON" if len(calls) == 1 else original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", once)
    assert client.post("/api/quizzes/generate", json={"count": 2}).status_code == 200
    assert len(calls) == 2
    monkeypatch.setattr(FakeLLM, "chat", lambda *args, **kwargs: "{}")
    response = client.post("/api/quizzes/generate", json={})
    assert response.status_code == 502 and isinstance(response.json()["detail"], str)
    assert "quiz_generation_failed" in caplog.text
    assert "坏 JSON" not in caplog.text


def test_fabricated_source_rejected(client, document, monkeypatch):
    original = FakeLLM.chat

    @approve_review
    def forged(self, *args, **kwargs):
        items = json.loads(original(self, *args, **kwargs))
        items[0]["source_quote"] = "不在原文中的假引用"
        return json.dumps(items)

    monkeypatch.setattr(FakeLLM, "chat", forged)
    assert client.post("/api/quizzes/generate", json={}).status_code == 502
    assert client.get("/api/quizzes").json() == []


def test_invalid_answers(client, quiz):
    path = f"/api/quizzes/{quiz['id']}/submit"
    answer = {"question_id": quiz["questions"][0]["id"], "answer": "A"}
    assert client.post(path, json={"answers": [answer, answer]}).status_code == 422
    assert client.post(path, json={"answers": [{"question_id": "其他题", "answer": "A"}]}).status_code == 422
    assert client.get("/api/review/items").json() == []


def test_no_documents(client):
    assert client.post("/api/quizzes/generate", json={}).status_code == 422
    assert client.post("/api/cards/generate", json={}).status_code == 422


def test_public_schemas_exclude_internal_notes():
    """公开响应模型白名单：答案/解析语义保留，内部笔记列不再出现在响应模型。"""
    from app.schemas import MistakeQuestion, QuestionOut, ReviewOut

    for model in (QuestionOut, ReviewOut, MistakeQuestion):
        assert "kp_analysis" not in model.model_fields
    assert "answer" in MistakeQuestion.model_fields and "explanation" in ReviewOut.model_fields
