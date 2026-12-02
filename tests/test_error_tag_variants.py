"""Variant generation uses only the owning learner's structured mistake context."""
from datetime import timedelta
from typing import get_args
from unittest.mock import Mock

import pytest

from app.models import MistakeState, QuizAttempt, now
from app.schemas.review import ErrorTag
from app.services.teaching import variants

GENERIC_INSTRUCTION = "生成一道同知识点变式题，改变条件、数值或情境，禁止复制原题。"


def test_all_error_tags_have_distinct_variant_instructions():
    strategies = variants.ERROR_TAG_VARIANT_INSTRUCTIONS
    assert set(strategies) == set(get_args(ErrorTag))
    assert len(set(strategies.values())) == len(strategies)
    for tag, instruction in strategies.items():
        assert instruction.startswith(GENERIC_INSTRUCTION)
        assert instruction != GENERIC_INSTRUCTION
        assert variants.variant_instruction_for_error_tag(tag) == instruction
    assert variants.variant_instruction_for_error_tag(None) == GENERIC_INSTRUCTION
    assert variants.variant_instruction_for_error_tag("unknown") == GENERIC_INSTRUCTION


@pytest.fixture
def variant_request(client, quiz, db_session, monkeypatch):
    question_id = quiz["questions"][0]["id"]
    db_session.add(QuizAttempt(user_id="local", quiz_id=quiz["id"], results=[
        {"question_id": question_id, "correct": False, "grading_status": "graded"},
    ]))
    db_session.commit()
    generator = Mock(wraps=variants.generate_questions)
    monkeypatch.setattr(variants, "generate_questions", generator)

    def request_payload():
        response = client.post(f"/api/quizzes/{quiz['id']}/questions/{question_id}/variant")
        assert response.status_code == 200, response.text
        generator.assert_called_once()
        return generator.call_args.args[0]

    return question_id, request_payload


@pytest.mark.parametrize("stored_tag, cause, expected_tag", [
    ("method", "公式记错了", "method"),
    (None, "审题时漏看了单位", "reading"),
    (None, None, "other"),
])
def test_mistake_tag_drives_variant_strategy(db_session, variant_request, stored_tag, cause, expected_tag):
    question_id, request_payload = variant_request
    db_session.add(MistakeState(user_id="local", question_id=question_id,
                               item_key=f"question:{question_id}", error_tag=stored_tag, cause=cause))
    db_session.commit()

    payload = request_payload()
    assert payload["error_tag"] == expected_tag
    assert payload["variant_instruction"] == variants.ERROR_TAG_VARIANT_INSTRUCTIONS[expected_tag]


@pytest.mark.parametrize("foreign_state_exists", [False, True], ids=["no-state", "foreign-state-only"])
def test_variant_uses_default_without_an_owned_state(db_session, variant_request, foreign_state_exists):
    question_id, request_payload = variant_request
    if foreign_state_exists:
        db_session.add(MistakeState(user_id="another-user", question_id=question_id,
                                   item_key=f"question:{question_id}", error_tag="formula"))
        db_session.commit()

    payload = request_payload()
    assert "error_tag" not in payload
    assert payload["variant_instruction"] == GENERIC_INSTRUCTION


def test_latest_owned_mistake_state_is_selected_deterministically(db_session, variant_request):
    question_id, request_payload = variant_request
    latest = now()
    for state_id, updated_at, tag in [
        ("stale-z", latest - timedelta(days=1), "concept"),
        ("recent-a", latest, "formula"),
        ("recent-b", latest, "calculation"),
    ]:
        db_session.add(MistakeState(id=state_id, user_id="local", question_id=question_id,
                                   item_key=state_id, updated_at=updated_at, error_tag=tag))
    db_session.commit()

    assert request_payload()["error_tag"] == "calculation"
