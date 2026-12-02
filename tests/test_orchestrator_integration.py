"""教域: orchestrator failures cannot persist unusable questions."""

import json

import pytest

from sqlalchemy import func, select

from app import db
from app.config import get_settings
from app.llm import FakeLLM
from app.models import Question, Quiz
from app.services.teaching import orchestrator, quiz


@pytest.fixture(autouse=True)
def clean_pipeline_stats(monkeypatch):
    monkeypatch.setattr(get_settings(), "orchestrator_enabled", True)
    orchestrator.reset_stats()
    yield
    orchestrator.reset_stats()


def stored_counts():
    with db.SessionLocal() as session:
        return tuple(session.scalar(select(func.count()).select_from(model))
                     for model in (Quiz, Question))


def test_invalid_citations_cannot_create_quiz_or_question(client, document, monkeypatch):
    class ForgedCitation(FakeLLM):
        calls = 0

        def chat(self, messages, **kwargs):
            self.calls += 1
            assert self.calls <= 2, "Invalid generated questions must not reach a reviewer"
            generated = json.loads(super().chat(messages, **kwargs))
            for question in generated:
                question["source_quote"] = "Fabricated citation absent from every document"
            return json.dumps(generated)

    fake = ForgedCitation()
    monkeypatch.setattr(quiz, "get_llm", lambda: fake)
    before = stored_counts()
    response = client.post("/api/quizzes/generate", json={
        "document_ids": [document["id"]], "count": 1, "types": ["single_choice"],
    })
    assert response.status_code == 502, response.text
    assert fake.calls == 2
    assert stored_counts() == before
    assert client.get("/api/quizzes").json() == []
    stats = orchestrator.get_stats()
    assert stats["counts"]["failed"] == 1
    assert stats["counts"]["completed"] == 0


def test_two_review_rejections_persist_only_rule_checked_question_and_hide_answer(
        client, document, monkeypatch):
    reject = {
        "conclusion": "reject", "basis": "The explanation needs a clearer reference.",
        "issues": [{"severity": "major", "category": "citation", "question_index": 0,
                    "fields": ["explanation"], "requirement": "Explain the source basis."}],
    }

    class ReviewedQuestion(FakeLLM):
        def __init__(self):
            self.calls = 0
            self.question = None

        def chat(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 1:
                generated = super().chat(messages, **kwargs)
                self.question = json.loads(generated)[0]
                return generated
            if self.calls in (2, 4):
                return json.dumps(reject)
            assert self.calls == 3, "Review must stop after its second rejection"
            return json.dumps({"patches": [{
                "question_index": 0, "field": "explanation", "value": "依据资料原文 [1]。",
            }]})

    fake = ReviewedQuestion()
    monkeypatch.setattr(quiz, "get_llm", lambda: fake)
    response = client.post("/api/quizzes/generate", json={
        "document_ids": [document["id"]], "count": 1, "types": ["single_choice"],
    })
    assert response.status_code == 200, response.text
    public = response.json()["questions"][0]
    assert "answer" not in public and "explanation" not in public
    assert public["source_quote"] == fake.question["source_quote"]
    assert fake.calls == 4
    assert stored_counts() == (1, 1)
    with db.SessionLocal() as session:
        saved = session.get(Question, public["id"])
        assert saved.answer == fake.question["answer"]
        assert saved.source_document_id == document["id"]
        assert saved.source_quote == fake.question["source_quote"]
    stats = orchestrator.get_stats()
    assert stats["counts"]["degraded"] == stats["counts"]["completed"] == 1
    assert stats["degraded_rate"] == 1
    assert stats["reject_rate"] == 1
