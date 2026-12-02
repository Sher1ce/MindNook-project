"""Shared 域: bounded question review, least-privilege prompts and safe fallback."""

from copy import deepcopy
import json
import threading
import time

import pytest

from app.llm import FakeLLM
from app.services.teaching import orchestrator


QUESTION = {
    "type": "single_choice", "stem": "Which statement follows the source?",
    "options": [{"key": "A", "text": "First"}, {"key": "B", "text": "Second"}],
    "answer": "A", "explanation": "The source supports A.",
    "source_document_id": "doc-one", "source_quote": "A source sentence.",
}
APPROVE = {"conclusion": "approve", "basis": "The source supports the question.", "issues": []}
REJECT = {
    "conclusion": "reject", "basis": "Answer is inconsistent with the source.",
    "issues": [{"severity": "major", "category": "factual", "question_index": 0,
                "fields": ["answer"], "requirement": "Use B as the supported answer."}],
}
PATCH = {"patches": [{"question_index": 0, "field": "answer", "value": "B"}]}


class ScriptedLLM(FakeLLM):
    """Exercise the public chat boundary without making network requests."""

    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append({"messages": deepcopy(messages), "kwargs": dict(kwargs)})
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response if isinstance(response, str) else json.dumps(response)


@pytest.fixture(autouse=True)
def clean_pipeline_stats():
    orchestrator.reset_stats()
    yield
    orchestrator.reset_stats()


def messages(**extra):
    return [
        {"role": "system", "content": "Generate questions using only the supplied source."},
        {"role": "user", "content": json.dumps({
            "count": 1, "types": ["single_choice"],
            "sources": [{"document_id": "doc-one", "text": "A source sentence."}],
            **extra,
        })},
    ]


def valid_questions(candidate):
    if not isinstance(candidate, list) or not candidate:
        raise ValueError("A question list is required")
    for question in candidate:
        if (question.get("source_document_id") != "doc-one"
                or question.get("source_quote") != "A source sentence."):
            raise ValueError("The source cannot be verified")
        if question.get("answer") not in {"A", "B"}:
            raise ValueError("The answer must match an option")
    return candidate


def run(fake, **kwargs):
    return orchestrator.run_question_pipeline(messages(), fake, valid_questions, **kwargs)


def test_approved_candidate_completes_without_revision():
    fake = ScriptedLLM([QUESTION], APPROVE)
    result = run(fake)
    assert result.value == [QUESTION]
    assert result.degraded is False
    assert len(fake.calls) == 2
    assert all(call["kwargs"]["max_tokens"] > 0 for call in fake.calls)


def test_single_rejection_revises_then_independently_reviews_again():
    fake = ScriptedLLM([QUESTION], REJECT, PATCH, APPROVE)
    result = run(fake)
    assert result.degraded is False
    assert result.value[0]["answer"] == "B"
    assert result.value[0]["stem"] == QUESTION["stem"]
    assert len(fake.calls) == 4
    second_review = json.dumps(fake.calls[-1]["messages"])
    assert '"B"' in second_review or '\\"B\\"' in second_review


def test_second_rejection_returns_rule_checked_degraded_candidate_without_looping():
    fake = ScriptedLLM([QUESTION], REJECT, PATCH, REJECT)
    validations = []

    def validate(candidate):
        validations.append(deepcopy(candidate))
        return valid_questions(candidate)

    result = orchestrator.run_question_pipeline(messages(), fake, validate)
    assert result.degraded is True
    assert result.value[0]["answer"] == "B"
    assert len(fake.calls) == 4
    assert result.value in validations
    assert orchestrator.get_stats()["counts"]["rejected_reviews"] == 2


@pytest.mark.parametrize("failure", [TimeoutError("provider timeout"), "invalid reviewer JSON"])
def test_review_failure_falls_back_to_rule_checked_candidate(failure, caplog):
    fake = ScriptedLLM([QUESTION], failure)
    result = run(fake)
    assert result.degraded is True
    assert result.value == [QUESTION]
    assert len(fake.calls) == 2
    assert "orchestrator_degraded" in caplog.text
    assert "orchestrator_role_failed" in caplog.text or "orchestrator_review_protocol_invalid" in caplog.text
    assert "provider timeout" not in caplog.text and "invalid reviewer JSON" not in caplog.text


def test_generation_timeout_without_candidate_fails_closed(caplog):
    fake = ScriptedLLM(TimeoutError("provider timeout"))
    with pytest.raises(orchestrator.PipelineError):
        run(fake)
    assert len(fake.calls) == 1
    counts = orchestrator.get_stats()["counts"]
    assert counts["failed"] == 1 and counts["completed"] == 0
    assert "orchestrator_role_failed" in caplog.text and "orchestrator_failed" in caplog.text
    assert "provider timeout" not in caplog.text


def test_blocked_reviewer_exceeds_deadline_and_returns_without_waiting():
    release = threading.Event()
    entered = threading.Event()

    class BlockingReview(ScriptedLLM):
        def chat(self, messages, **kwargs):
            if not self.calls:
                return super().chat(messages, **kwargs)
            entered.set()
            release.wait(5)
            return json.dumps(APPROVE)

    fake = BlockingReview([QUESTION])
    config = orchestrator.PipelineConfig(step_timeout_seconds=0.04, total_timeout_seconds=0.2)
    started = time.monotonic()
    try:
        result = run(fake, config=config)
        assert entered.is_set()
        assert time.monotonic() - started < 1
        assert result.degraded is True
        assert result.value == [QUESTION]
    finally:
        release.set()


def test_generator_cannot_see_nested_private_rubric_or_student_history():
    private = {
        "student_answer": "PRIVATE_STUDENT_MARKER",
        "previous_answers": [{"answer": "PRIVATE_HISTORY_MARKER"}],
        "rubric": {"questions": {"q1": {"anchors": ["PRIVATE_ANCHOR_MARKER"]}}},
    }
    original = messages(context={"nested": [private]}, **private)
    fake = ScriptedLLM([QUESTION], APPROVE)
    orchestrator.run_question_pipeline(original, fake, valid_questions, rubric=private["rubric"])
    generator = json.dumps(fake.calls[0]["messages"])
    assert "PRIVATE_STUDENT_MARKER" not in generator
    assert "PRIVATE_HISTORY_MARKER" not in generator
    assert "PRIVATE_ANCHOR_MARKER" not in generator
    assert "A source sentence." in generator
    # Redaction must not modify caller-owned contexts or persisted rubrics.
    assert "PRIVATE_ANCHOR_MARKER" in json.dumps(original)


def test_reviewer_cannot_see_nested_student_answers_or_history_in_candidates():
    poisoned = deepcopy(QUESTION)
    poisoned.update({
        "student_answer": "PRIVATE_STUDENT_MARKER",
        "metadata": {"attempts": [{"previous_answers": ["PRIVATE_HISTORY_MARKER"]}]},
        "attempt": {"answer": "UNKNOWN_ATTEMPT_MARKER"},
    })
    source_messages = messages(history={"deep": {"student_answer": "INPUT_HISTORY_MARKER"}})
    source_messages.append({"role": "assistant", "content": "OLD_ASSISTANT_MARKER"})
    fake = ScriptedLLM([poisoned], APPROVE)
    orchestrator.run_question_pipeline(source_messages, fake, valid_questions)
    reviewer = json.dumps(fake.calls[1]["messages"])
    for secret in ("PRIVATE_STUDENT_MARKER", "PRIVATE_HISTORY_MARKER", "INPUT_HISTORY_MARKER",
                   "OLD_ASSISTANT_MARKER", "UNKNOWN_ATTEMPT_MARKER"):
        assert secret not in reviewer
    assert QUESTION["stem"] in reviewer
    assert "A source sentence." in reviewer


def test_reviser_cannot_see_private_anchors_even_if_generator_returns_them():
    poisoned = deepcopy(QUESTION)
    poisoned["anchors"] = ["CANDIDATE_ANCHOR_MARKER"]
    poisoned["rubric"] = {"anchors": ["NESTED_ANCHOR_MARKER"]}
    fake = ScriptedLLM([poisoned], REJECT, PATCH, APPROVE)
    result = orchestrator.run_question_pipeline(
        messages(), fake, valid_questions,
        rubric={"questions": {"0": {"anchors": ["REFERENCE_ANCHOR_MARKER"]}}},
    )
    assert result.value[0]["answer"] == "B"
    reviser = json.dumps(fake.calls[2]["messages"])
    for secret in ("CANDIDATE_ANCHOR_MARKER", "NESTED_ANCHOR_MARKER", "REFERENCE_ANCHOR_MARKER"):
        assert secret not in reviser


def test_revision_cannot_change_an_unauthorized_field_or_other_question():
    second = {**QUESTION, "stem": "An unrelated question"}
    patch = {"patches": [
        *PATCH["patches"],
        {"question_index": 0, "field": "stem", "value": "UNAUTHORIZED_STEM"},
        {"question_index": 1, "field": "answer", "value": "B"},
        {"question_index": 0, "field": "source_document_id", "value": "foreign-document"},
    ]}
    fake = ScriptedLLM([QUESTION, second], REJECT, patch, APPROVE)
    result = run(fake)
    assert result.value[0]["stem"] == QUESTION["stem"]
    assert result.value[0]["source_document_id"] == "doc-one"
    assert result.value[1] == second


def test_invalid_revision_cannot_replace_last_rule_checked_candidate():
    invalid_patch = {"patches": [{"question_index": 0, "field": "answer", "value": "Z"}]}
    fake = ScriptedLLM([QUESTION], REJECT, invalid_patch, APPROVE)
    result = run(fake)
    assert result.degraded is True
    assert result.value == [QUESTION]


def test_exhausted_token_budget_does_not_start_unaffordable_generation():
    fake = ScriptedLLM([QUESTION], APPROVE)
    config = orchestrator.PipelineConfig(token_budget=1)
    with pytest.raises(orchestrator.PipelineError):
        run(fake, config=config)
    assert fake.calls == []


def test_budget_exhaustion_after_generation_returns_valid_degraded_candidate():
    fake = ScriptedLLM([QUESTION], APPROVE)
    # One small completion is affordable; the next stage cannot reserve its budget.
    config = orchestrator.PipelineConfig(token_budget=1100, max_tokens_per_step=1000)
    result = run(fake, config=config)
    assert result.degraded is True
    assert result.value == [QUESTION]
    assert len(fake.calls) == 1


def test_invalid_rule_candidate_never_reaches_a_success_result():
    invalid = {**QUESTION, "source_quote": "Fabricated citation"}
    fake = ScriptedLLM([invalid], [invalid])
    with pytest.raises(orchestrator.PipelineError):
        run(fake)
    assert len(fake.calls) == 2
    assert orchestrator.get_stats()["counts"]["completed"] == 0


@pytest.mark.parametrize("first", ["invalid generator JSON", [{**QUESTION, "answer": "Z"}]])
def test_generation_format_retry_still_requires_independent_review(first):
    fake = ScriptedLLM(first, [QUESTION], APPROVE)
    result = run(fake)
    assert result.degraded is False
    assert result.value == [QUESTION]
    assert len(fake.calls) == 3
    assert QUESTION["stem"] in json.dumps(fake.calls[-1]["messages"])


def test_provider_usage_is_recorded_per_role_and_mock_usage_is_explicitly_unknown():
    class MeasuredLLM(ScriptedLLM):
        def chat_with_usage(self, messages, **kwargs):
            return self.chat(messages, **kwargs), {"prompt_tokens": 41, "completion_tokens": 17}

    measured = run(MeasuredLLM([QUESTION], APPROVE))
    assert len(measured.steps) == 2
    assert {step.role.value for step in measured.steps} == {"generator", "reviewer"}
    for step in measured.steps:
        assert step.tokens == 58
        assert step.prompt_tokens == 41 and step.completion_tokens == 17
        assert step.token_source == "provider"
        assert step.elapsed_ms >= 0
    assert orchestrator.get_stats()["counts"]["tokens"] == 116
    unmeasured = run(ScriptedLLM([QUESTION], APPROVE))
    assert all(step.tokens is None and step.token_source == "unavailable" for step in unmeasured.steps)
    assert orchestrator.get_stats()["counts"]["tokens"] == 116


def test_stats_count_rejections_per_review_and_degraded_per_pipeline(client):
    run(ScriptedLLM([QUESTION], APPROVE), name="quiz")
    run(ScriptedLLM([QUESTION], REJECT, PATCH, APPROVE), name="quiz")
    run(ScriptedLLM([QUESTION], REJECT, PATCH, REJECT), name="teaching")
    run(ScriptedLLM([QUESTION], TimeoutError("review unavailable")), name="variants")
    response = client.get("/api/system/orchestrator/stats")
    assert response.status_code == 200, response.text
    stats = response.json()
    counts = stats["counts"]
    assert counts["pipelines"] == counts["completed"] == 4
    assert counts["degraded"] == 2 and counts["failed"] == 0
    assert counts["rejected_reviews"] == 3
    assert counts["review_steps"] == 6
    assert stats["reject_rate"] == pytest.approx(3 / 6)
    assert stats["degraded_rate"] == pytest.approx(2 / 4)
    assert counts["unknown_usage_calls"] == counts["llm_calls"]
