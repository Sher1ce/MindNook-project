from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.models import ChatSession, KnowledgeEvidence, KnowledgePoint, Subject
from app.models.wisdom_models import WisdomPolicyLog, WisdomSubskill
from app.services.wisdom import wisdom_micro_checks as checks


@pytest.fixture
def check_db(db_session):
    db_session.add_all([Subject(id="race-sub", name="高等数学"), ChatSession(id="race-chat", title="并发")])
    db_session.flush()
    db_session.add_all([
        KnowledgePoint(id="race-point", subject_id="race-sub", name="幂函数"),
        WisdomSubskill(id="race-skill", subject_id="race-sub", operation="求导", title="求导",
                       canonical_key="race:diff", grading_contract_json={
                           "kind": "expr_equiv", "target": "2*x", "domain": "real", "frozen": True,
                           "public_prompt": "求 x^2 的导数", "hint": "使用幂法则。",
                       }),
    ])
    db_session.flush()
    card = checks.issue_micro_check(db_session, "local", session_id="race-chat", sub_skill_id="race-skill",
                                   knowledge_point_id="race-point")
    db_session.commit()
    return sessionmaker(db_session.get_bind()), card.check_id


def _submit(factory, check_id):
    with factory.begin() as db:
        return checks.submit_micro_check(db, "local", check_id, raw_answer="2*x", idempotency_key="race")


def _hint(factory, check_id):
    with factory.begin() as db:
        return checks.request_micro_check_hint(db, "local", check_id)


def _evidence(factory, *, assisted):
    with factory() as db:
        evidence = db.scalars(select(KnowledgeEvidence)).one()
        assert evidence.used_hint is assisted
        assert evidence.independent is not assisted
        logs = db.scalars(select(WisdomPolicyLog)).all()
        assert [item.action for item in logs].count("SCAFFOLD_HINT") == int(assisted)


def test_hint_committed_during_grading_wins_even_with_stale_client_flag(check_db, monkeypatch):
    factory, check_id = check_db
    grading, resume = Event(), Event()
    grade = checks.grade_micro_check

    def pause_grade(*args):
        grading.set()
        assert resume.wait(5)
        return grade(*args)

    monkeypatch.setattr(checks, "grade_micro_check", pause_grade)
    with ThreadPoolExecutor(max_workers=2) as workers:
        submitted = workers.submit(_submit, factory, check_id)
        try:
            assert grading.wait(5)
            assert workers.submit(_hint, factory, check_id).result(3)["assisted"]
        finally:
            resume.set()
        result = submitted.result(5)
    assert result["status"] == "assisted" and result["was_assisted"]
    assert _submit(factory, check_id)["idempotent_replay"] is True
    _evidence(factory, assisted=True)


def test_hint_waiting_on_submit_sees_finished_card(check_db, monkeypatch):
    factory, check_id = check_db
    submitting, hint_at_lock, resume = Event(), Event(), Event()
    record = checks.record_observation
    lock = checks.lock_check_write

    def pause_submit(*args, **kwargs):
        submitting.set()
        assert resume.wait(5)
        return record(*args, **kwargs)

    def notify_lock(db):
        if submitting.is_set():
            hint_at_lock.set()
        return lock(db)

    monkeypatch.setattr(checks, "record_observation", pause_submit)
    monkeypatch.setattr(checks, "lock_check_write", notify_lock)
    with ThreadPoolExecutor(max_workers=2) as workers:
        submitted = workers.submit(_submit, factory, check_id)
        try:
            assert submitting.wait(5)
            hint = workers.submit(_hint, factory, check_id)
            assert hint_at_lock.wait(5)
        finally:
            resume.set()
        assert submitted.result(5)["was_assisted"] is False
        with pytest.raises(HTTPException, match="已结束") as error:
            hint.result(5)
        assert error.value.status_code == 409
    _evidence(factory, assisted=False)
