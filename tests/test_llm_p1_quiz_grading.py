import json
from datetime import timedelta
from threading import Barrier, Event, Lock, get_ident
from time import perf_counter, sleep
from types import SimpleNamespace

import pytest
from sqlalchemy import event, select

from app.config import get_settings
from app.llm import FakeLLM
from app.models import KnowledgeEvidence, KnowledgePoint, KnowledgePointQuestion, Question, Quiz, QuizAttempt, now
from app.services.teaching import exam_grading, exam_mode, quiz
from app.services.knowledge import knowledge_evidence
from app.services.platform import prompts
from app.services.teaching.answer_key import save_correction
from app.services.materials.retrieval import Hit


@pytest.fixture
def paper(client, db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "exam_mode_enabled", True)
    paper = Quiz(title="主观题考试", document_ids=[], activity_kind="summative")
    point = KnowledgePoint(name="概念")
    db_session.add_all([paper, point])
    db_session.flush()
    questions = [
        Question(quiz_id=paper.id, ordinal=index, type="short_answer" if index % 2 else "calculation",
                 stem=f"题 {index}", answer="参考答案", kp_analysis="内部笔记")
        for index in range(1, 6)
    ]
    db_session.add_all(questions)
    db_session.flush()
    for question in questions:
        db_session.add(KnowledgePointQuestion(knowledge_point_id=point.id, question_id=question.id))
        save_correction(db_session, question, question.answer)
    db_session.commit()

    start = client.post(f"/api/quizzes/{paper.id}/attempts/start", json={"mode": "normal"})
    assert start.status_code == 200, start.text
    attempt_id = start.json()["attempt_id"]
    url = f"/api/quizzes/{paper.id}/attempts/{attempt_id}"
    question_ids = [q.id for q in questions]
    draft = client.patch(url, json={"answers": [
        {"question_id": qid, "answer": f"回答 {index}"} for index, qid in enumerate(question_ids, 1)
    ], "draft_revision": 0})
    assert draft.status_code == 200, draft.text
    return url, attempt_id, question_ids


def _seal(db_session, attempt_id):
    attempt = db_session.get(QuizAttempt, attempt_id, populate_existing=True)
    exam_mode.seal(attempt, now(), "manual")
    db_session.commit()
    return attempt


def test_parallel_grading_is_bounded_and_writes_in_question_order(db_session, paper, monkeypatch):
    _, attempt_id, question_ids = paper
    attempt = _seal(db_session, attempt_id)
    caller = get_ident()
    active = peak = 0
    gate = Lock()
    first_wave = Barrier(4, timeout=3)
    completed, recorded = [], []
    delays = dict(zip(question_ids, [0.45, 0.23, 0.23, 0.23, 0.23]))

    def slow(question, answer, reference):
        nonlocal active, peak
        assert get_ident() != caller
        assert not hasattr(question, "kp_analysis")
        assert answer.startswith("回答 ") and reference == "参考答案"
        with gate:
            active += 1
            peak = max(peak, active)
        if question.id != question_ids[-1]:
            first_wave.wait()
        sleep(delays[question.id])
        with gate:
            active -= 1
            completed.append(question.id)
        return quiz.Grade(True, 1.0, "模型反馈")

    def only_caller(*args):
        assert get_ident() == caller

    add_evidence = knowledge_evidence.add_evidence

    def record(*args, **kwargs):
        only_caller()
        recorded.append(kwargs["question_id"])
        return add_evidence(*args, **kwargs)

    monkeypatch.setattr(quiz, "grade_question", slow)
    monkeypatch.setattr(knowledge_evidence, "add_evidence", record)
    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", only_caller)
    try:
        started = perf_counter()
        saved = exam_grading.grade_attempt(db_session, attempt)
        elapsed = perf_counter() - started
    finally:
        event.remove(engine, "before_cursor_execute", only_caller)

    assert elapsed < sum(delays.values()) * 0.8, elapsed
    assert peak == 4 and completed[0] != question_ids[0]
    assert recorded == question_ids
    assert [result["question_id"] for result in saved.results] == question_ids
    assert saved.grading_state == "complete" and saved.score == 100
    assert exam_grading.grade_attempt(db_session, saved).score == 100
    assert recorded == question_ids


def test_expired_lease_discards_concurrent_grades(db_session, paper, monkeypatch):
    _, attempt_id, _ = paper
    attempt = _seal(db_session, attempt_id)
    stamp = now()
    expired = Event()

    def grade(*args):
        expired.set()
        return quiz.Grade(True, 1.0, "未落库")

    monkeypatch.setattr(exam_grading, "now",
                        lambda: stamp + timedelta(seconds=exam_grading.LEASE_SECONDS) if expired.is_set() else stamp)
    monkeypatch.setattr(quiz, "grade_question", grade)
    saved = exam_grading.grade_attempt(db_session, attempt)
    assert expired.is_set()
    assert saved.score is None and saved.judging_token
    assert all(result["grading_status"] == "pending" for result in saved.results)
    assert db_session.scalars(select(KnowledgeEvidence)).all() == []


def test_submit_isolates_provider_error_and_invalid_verdict(client, db_session, paper, monkeypatch):
    url, attempt_id, question_ids = paper
    calls = []

    class MixedLLM:
        def chat(self, messages, **kwargs):
            payload = json.loads(messages[1]["content"])
            calls.append(payload["answer"])
            if payload["answer"] == "回答 2":
                raise TimeoutError("服务超时")
            if payload["answer"] == "回答 4":
                return '{"verdict":"大概对","feedback":"无效"}'
            return '```json\n{"verdict":" 对 ","feedback":" 有效反馈 "}\n```'

    monkeypatch.setattr(quiz, "get_llm", MixedLLM)
    response = client.post(url + "/submit", json={})
    assert response.status_code == 202, response.text
    assert response.json()["pending_count"] == 2
    assert sorted(calls) == [f"回答 {index}" for index in range(1, 6)]
    assert "有效反馈" not in response.text and "参考答案" not in response.text
    saved = db_session.get(QuizAttempt, attempt_id, populate_existing=True)
    assert saved.grading_state == "partial"
    assert [row["grading_status"] for row in saved.results] == ["graded", "pending", "graded", "pending", "graded"]
    assert {row.question_id for row in db_session.scalars(select(KnowledgeEvidence))} == set(question_ids[::2])

    monkeypatch.setattr(quiz, "get_llm", FakeLLM)
    recovered = client.post(url + "/reconcile", json={})
    assert recovered.status_code == 200, recovered.text
    assert len(db_session.scalars(select(KnowledgeEvidence)).all()) == 5


@pytest.mark.parametrize("first", ["局部格式修复", "不可解析的上次响应"])
def test_generation_repairs_fields_locally_or_retries_without_echo(first):
    source = Hit(SimpleNamespace(document_id="doc", text="可核实的原文。", locator="p1"), "资料")
    payload = {"count": 1, "types": ["true_false"]}
    item = {
        "type": " true_false ", "stem": "此判断成立。", "answer": True, "explanation": "依据原文",
        "source_document_id": " doc ", "source_quote": "可核实的原文。",
    }
    calls = []

    def chat(messages, **kwargs):
        calls.append(messages)
        if first == "局部格式修复" or len(calls) > 1:
            return json.dumps({"items": [item]}, ensure_ascii=False)
        return first

    items = quiz.generate_json(SimpleNamespace(chat=chat), prompts.QUIZ, payload, [source], quiz.GeneratedQuestion)
    assert items[0].answer == "true" and items[0].source_document_id == "doc"
    assert len(calls) == (1 if first == "局部格式修复" else 2)
    assert all(message["role"] != "assistant" and first not in message["content"] for message in calls[-1])
