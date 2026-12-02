"""复/shared 域：受控 quiz 编排接线、真实 HTTP 入口及角色隔离。"""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app import db
from app.config import Settings, get_settings
from app.llm import FakeLLM
from app.models import Question, QuizAttempt
from app.services.teaching import orchestrator, quiz
from app.services.platform import prompts
from app.services.materials.retrieval import Hit


APPROVE = {"conclusion": "approve", "basis": "Source supports this question.", "issues": []}
REJECT = {
    "conclusion": "reject", "basis": "Explanation requires a source reference.",
    "issues": [{"severity": "major", "category": "citation", "question_index": 0,
                "fields": ["explanation"], "requirement": "Clarify the source reference."}],
}
PATCH = {"patches": [{"question_index": 0, "field": "explanation", "value": "修订解析依据资料 [1]。"}]}


class ReviewLLM(FakeLLM):
    def __init__(self, *reviews):
        self.reviews = iter(reviews)
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append(deepcopy(messages))
        task = messages[0]["content"]
        if "ORCHESTRATOR_REVIEW" in task:
            response = next(self.reviews)
            if isinstance(response, Exception):
                raise response
            return json.dumps(response)
        if "ORCHESTRATOR_REVISE" in task:
            return json.dumps(PATCH, ensure_ascii=False)
        return super().chat(messages, **kwargs)


@pytest.fixture(autouse=True)
def clean_stats():
    orchestrator.reset_stats()
    yield
    orchestrator.reset_stats()


@pytest.mark.parametrize("env, expected", [(None, False), ("true", True), ("false", False)])
def test_configuration_default_and_environment_override(monkeypatch, env, expected):
    monkeypatch.delenv("ORCHESTRATOR_ENABLED", raising=False)
    if env is not None:
        monkeypatch.setenv("ORCHESTRATOR_ENABLED", env)
    assert Settings(_env_file=None).orchestrator_enabled is expected


def source_input(**extra):
    payload = {"count": 1, "types": ["single_choice"], "difficulty": "medium", **extra}
    hit = Hit(SimpleNamespace(document_id="doc-one", text="A verified source sentence.", locator="p1"), "Source")
    return payload, [hit]


def test_disabled_switch_preserves_legacy_result_messages_and_call_count(monkeypatch):
    monkeypatch.setattr(get_settings(), "orchestrator_enabled", False)
    payload, hits = source_input()
    expected_llm = ReviewLLM()
    expected = quiz.generate_json(expected_llm, prompts.QUIZ, payload, hits, quiz.GeneratedQuestion)
    actual_llm = ReviewLLM()
    monkeypatch.setattr(quiz, "get_llm", lambda: actual_llm)

    def forbidden_pipeline(*args, **kwargs):
        pytest.fail("Disabled switch must never enter the pipeline")

    monkeypatch.setattr(orchestrator, "run_question_pipeline", forbidden_pipeline)
    actual = quiz.generate_questions(payload, hits)
    assert actual == expected
    assert actual_llm.calls == expected_llm.calls
    assert len(actual_llm.calls) == 1
    assert orchestrator.get_stats()["runs"] == 0


@pytest.mark.parametrize("entry", ["quiz", "variants"])
@pytest.mark.parametrize("reviews, degraded, review_count, revised", [
    ([APPROVE], False, 1, False),
    ([REJECT, APPROVE], False, 2, True),
    ([REJECT, REJECT], True, 2, True),
    ([TimeoutError("review provider timeout")], True, 1, False),
])
def test_enabled_real_quiz_and_variant_entries(
        client, document, monkeypatch, entry, reviews, degraded, review_count, revised):
    # Prepare the original wrong answer on the established path before enabling.
    monkeypatch.setattr(get_settings(), "orchestrator_enabled", False)
    if entry == "variants":
        base = client.post("/api/quizzes/generate", json={
            "document_ids": [document["id"]], "count": 1, "types": ["single_choice"],
        })
        assert base.status_code == 200, base.text
        original = base.json()
        question_id = original["questions"][0]["id"]
        submitted = client.post(f"/api/quizzes/{original['id']}/submit", json={
            "answers": [{"question_id": question_id, "answer": "B"}],
        })
        assert submitted.status_code == 200, submitted.text
        assert submitted.json()["results"][0]["correct"] is False
        with db.SessionLocal() as session:
            attempt = session.scalar(select(QuizAttempt).where(QuizAttempt.quiz_id == original["id"]))
            poisoned = deepcopy(attempt.results)
            poisoned[0]["explanation"] = "Feedback quotes PRIVATE_FEEDBACK_STUDENT_SENTINEL"
            poisoned[0]["student_answer"] = "PRIVATE_FIELD_STUDENT_SENTINEL"
            attempt.results = poisoned
            session.commit()

    fake = ReviewLLM(*reviews)
    monkeypatch.setattr(quiz, "get_llm", lambda: fake)
    monkeypatch.setattr(get_settings(), "orchestrator_enabled", True)
    if entry == "variants":
        response = client.post(f"/api/quizzes/{original['id']}/questions/{question_id}/variant")
        assert response.status_code == 200, response.text
        public = response.json()["question"]
        assert public["stem"] != original["questions"][0]["stem"]
    else:
        response = client.post("/api/quizzes/generate", json={
            "document_ids": [document["id"]], "count": 1, "types": ["single_choice"],
        })
        assert response.status_code == 200, response.text
        public = response.json()["questions"][0]
    assert "answer" not in public and "explanation" not in public
    with db.SessionLocal() as session:
        saved = session.get(Question, public["id"])
        assert saved.source_document_id == document["id"]
        assert saved.explanation == (PATCH["patches"][0]["value"] if revised else "依据资料 [1]。")
    stats_response = client.get("/api/system/orchestrator/stats")
    assert stats_response.status_code == 200, stats_response.text
    stats = stats_response.json()
    assert {"runs", "approved", "rejected", "degraded", "avg_rounds", "reject_reasons"} <= stats.keys()
    assert stats["runs"] == 1
    assert stats["approved"] == int(not degraded)
    assert stats["degraded"] == int(degraded)
    assert stats["rejected"] == int(reviews[0] == REJECT)
    assert stats["avg_rounds"] == review_count
    assert stats["reject_reasons"] == ({"citation": sum(r == REJECT for r in reviews)} if revised else {})
    assert stats["degraded_rate"] == int(degraded)
    assert stats["by_pipeline"][entry]["pipelines"] == 1
    assert len(fake.calls) == (4 if revised else 2)
    if entry == "variants":
        all_messages = json.dumps(fake.calls)
        assert "PRIVATE_FEEDBACK_STUDENT_SENTINEL" not in all_messages
        assert "PRIVATE_FIELD_STUDENT_SENTINEL" not in all_messages
    assert stats_response.json() == orchestrator.get_stats()


def test_enabled_generation_timeout_cannot_persist_without_rule_approved_candidate(
        client, document, monkeypatch):
    class GenerationTimeout(FakeLLM):
        def chat(self, messages, **kwargs):
            raise TimeoutError("generator timeout")

    monkeypatch.setattr(get_settings(), "orchestrator_enabled", True)
    monkeypatch.setattr(quiz, "get_llm", lambda: GenerationTimeout())
    response = client.post("/api/quizzes/generate", json={
        "document_ids": [document["id"]], "count": 1, "types": ["single_choice"],
    })
    assert response.status_code == 502, response.text
    with db.SessionLocal() as session:
        assert session.scalar(select(Question.id)) is None
    stats = orchestrator.get_stats()
    assert stats["runs"] == 1 and stats["approved"] == 0
    assert stats["counts"]["failed"] == 1


def test_wired_role_messages_exclude_student_fields_and_generator_anchors(monkeypatch):
    monkeypatch.setattr(get_settings(), "orchestrator_enabled", True)
    payload, hits = source_input(
        student_answer="PRIVATE_STUDENT_SENTINEL",
        previous_answers=[{"answer": "PRIVATE_HISTORY_SENTINEL"}],
        anchors=["PRIVATE_ANCHOR_SENTINEL"],
        rubric={"anchors": ["PRIVATE_NESTED_ANCHOR_SENTINEL"]},
        original_question={"stem": "Original", "answer": "A", "explanation": "PRIVATE_FEEDBACK_SENTINEL", "student_response": "PRIVATE_NESTED_STUDENT_SENTINEL"},
    )
    original = deepcopy(payload)
    fake = ReviewLLM(APPROVE)
    monkeypatch.setattr(quiz, "get_llm", lambda: fake)
    assert quiz.generate_questions(payload, hits)
    assert len(fake.calls) == 2
    for messages in fake.calls:
        serialized = json.dumps(messages)
        for secret in ("PRIVATE_STUDENT_SENTINEL", "PRIVATE_HISTORY_SENTINEL", "PRIVATE_ANCHOR_SENTINEL",
                       "PRIVATE_NESTED_ANCHOR_SENTINEL", "PRIVATE_NESTED_STUDENT_SENTINEL", "PRIVATE_FEEDBACK_SENTINEL"):
            assert secret not in serialized
        assert "student_answer" not in serialized
        assert "student_response" not in serialized
        assert "previous_answers" not in serialized
    assert "anchors" not in json.dumps(fake.calls[0])
    reviewer = json.loads(fake.calls[1][1]["content"])
    assert reviewer["candidate"][0]["answer"] == "A"  # Reference answer remains available.
    assert payload == original


def test_empty_stats_endpoint_has_zero_counters_and_complete_fields(client):
    response = client.get("/api/system/orchestrator/stats")
    assert response.status_code == 200, response.text
    stats = response.json()
    assert {key: stats[key] for key in ("runs", "approved", "rejected", "degraded", "avg_rounds", "reject_reasons")} == {
        "runs": 0, "approved": 0, "rejected": 0, "degraded": 0, "avg_rounds": 0, "reject_reasons": {},
    }
