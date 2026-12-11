from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import ChatSession, KnowledgeEvidence, KnowledgePoint, Subject, now
from app.models.wisdom_models import WisdomMicroCheck, WisdomSubskill
from app.services.wisdom import wisdom_diagnosis


@pytest.fixture
def diagnosis(client, db_session):
    db_session.add_all([Subject(id="diag-math", name="高等数学"), ChatSession(id="diag-chat", title="测试")])
    db_session.flush()
    db_session.add_all([
        KnowledgePoint(id="diag-point", subject_id="diag-math", name="幂函数求导"),
        WisdomSubskill(id="diag-skill", subject_id="diag-math", operation="求导", title="求导",
                       canonical_key="diag:diff", grading_contract_json={
                           "kind": "expr_equiv", "target": "2*x", "domain": "real", "frozen": True,
                           "template_key": "power_deriv_step", "public_prompt": "求 x^2 的导数",
                           "error_signatures": [{"code": "forgot_power_coeff", "expr": "x"}],
                       }),
    ])
    db_session.commit()
    return _start(client)


def _start(client):
    response = client.post("/api/wisdom/diagnoses/start", json={"session_id": "diag-chat", "sub_skill_id": "diag-skill"})
    assert response.status_code == 200, response.text
    return response.json()


def _active(client):
    return client.get("/api/wisdom/diagnoses/active", params={"session_id": "diag-chat"}).json()


def _submit(client, check_id, answer):
    return client.post(f"/api/wisdom/micro-checks/{check_id}/submit",
                       json={"idempotency_key": check_id, "raw_answer": answer})


def test_other_card_cannot_advance_and_next_card_is_bound(client, db_session, diagnosis):
    other = client.post("/api/wisdom/micro-checks/issue", json={
        "session_id": "diag-chat", "sub_skill_id": "diag-skill", "family_id": "unbound",
    }).json()
    unrelated = _submit(client, other["check_id"], "x")
    assert unrelated.status_code == 200 and unrelated.json()["diagnosis_phase"] is None
    assert _active(client)["version"] == 1

    first_id = diagnosis["active_check_id"]
    submitted = _submit(client, first_id, "x").json()
    assert submitted["diagnosis_phase"] == "verify"
    active = _active(client)
    assert active["version"] == 2 and active["active_check"] == submitted["next_check"]
    next_id = active["active_check_id"]
    assert next_id != first_id
    check = db_session.get(WisdomMicroCheck, next_id)
    marker = check.private_grading_contract_json["_diagnosis"]
    assert marker == {"id": active["id"], "version": 2, "check_id": next_id, "family_id": check.family_id,
                      "expires_at": check.expires_at.isoformat()}
    assert "target" not in submitted["next_check"]

    assert _submit(client, first_id, "2*x").json()["idempotent_replay"] is True
    assert _active(client)["version"] == 2


def test_replaced_diagnosis_rejects_unanswered_old_card(client, db_session, diagnosis):
    old_id = diagnosis["active_check_id"]
    assert client.post(f"/api/wisdom/diagnoses/{diagnosis['id']}/exit").status_code == 200
    newer = _start(client)
    assert newer["active_check_id"] != old_id
    assert _submit(client, old_id, "2*x").status_code == 409
    assert client.post(f"/api/wisdom/micro-checks/{old_id}/hint").status_code == 409
    assert _active(client)["id"] == newer["id"]
    assert db_session.scalar(select(KnowledgeEvidence)) is None


def test_expired_diagnosis_card_is_replaced_and_cannot_score(client, db_session, diagnosis):
    old_id = diagnosis["active_check_id"]
    db_session.get(WisdomMicroCheck, old_id).expires_at = now() - timedelta(seconds=1)
    db_session.commit()
    newer = _start(client)
    assert newer["id"] == diagnosis["id"]
    assert newer["version"] == 2 and newer["active_check_id"] != old_id
    assert _submit(client, old_id, "2*x").json()["status"] == "expired"
    assert _active(client)["active_check_id"] == newer["active_check_id"]
    assert db_session.scalar(select(KnowledgeEvidence)) is None


def test_next_card_failure_rolls_back_submission_and_evidence(client, db_session, diagnosis, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("issue failed")

    with monkeypatch.context() as patch:
        patch.setattr(wisdom_diagnosis, "_issue_next", fail)
        with pytest.raises(RuntimeError, match="issue failed"):
            _submit(client, diagnosis["active_check_id"], "x")
    assert _active(client)["version"] == 1
    assert db_session.scalar(select(KnowledgeEvidence)) is None
    check = db_session.get(WisdomMicroCheck, diagnosis["active_check_id"])
    assert check.outcome is None and check.status == "issued"
    assert _submit(client, check.check_id, "x").json()["next_check"] is not None
