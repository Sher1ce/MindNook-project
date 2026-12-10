from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from sqlalchemy import func, select

from app.config import get_settings
from app.models import KnowledgeEvidence, ReviewHistory
from test_r7_plan import clock as clock, complete, pending, plan, redo, review, r7_enabled as r7_enabled, world as world


def open_quick(client, item):
    response = client.post("/api/today/quick-review/start", json={"target_id": f"srs:{item.id}"})
    assert response.status_code == 200, response.text
    return response.json()


def test_concurrent_home_and_plan_share_receipt_and_complete_once(client, db_session, world, monkeypatch):
    monkeypatch.setattr(get_settings(), "r7_compat_projection", True)
    question, item = review(db_session, world)
    summary = client.get("/api/today").json()
    assert summary["reviews"]["items"][0]["id"] == item.id
    quick = open_quick(client, item)
    task = pending(plan(client), "review")[0]
    result = client.get(f"/api/learning/plan/tasks/{task['id']}/content",
                        headers={"X-Plan-Task-Token": task["task_token"]})
    assert result.status_code == 200, result.text
    assert result.json()["review_token"] == quick["review_token"]
    bar = Barrier(2)
    path = f"/api/review/items/{item.id}/attempt"

    def post(payload, key):
        bar.wait(timeout=10)
        return client.post(path, json={"answer": question.answer, **payload}, headers={"Idempotency-Key": key})

    context = {"task_id": task["id"], "task_token": task["task_token"]}
    with ThreadPoolExecutor(2) as pool:
        home = pool.submit(post, {"review_token": quick["review_token"]}, "home-receipt")
        planned = pool.submit(post, {"plan_context": context}, "plan-receipt")
        first, second = home.result(timeout=15), planned.result(timeout=15)
    assert first.status_code == second.status_code == 200, (first.text, second.text)
    assert first.json() == second.json() and first.json()["independent_count"] == 1
    receipt = first.json()["attempt_ref"]
    done = complete(client, task, [receipt], key="done-one")
    assert done.status_code == 200, done.text
    replay = complete(client, task, [receipt], key="done-two")
    assert replay.status_code == 200 and replay.json()["completed_minutes"] == done.json()["completed_minutes"] == 3
    assert db_session.scalar(select(func.count()).select_from(ReviewHistory)) == 1
    assert not client.get("/api/today").json()["reviews"]["items"]


def test_review_slot_retry_only_after_due_and_retains_authoritative_wrong_cause(client, db_session, world, clock):
    question, item = review(db_session, world)
    state = redo(db_session, world, question, clock)
    state.error_tag = "calculation"
    db_session.commit()
    first_token = open_quick(client, item)["review_token"]
    path = f"/api/review/items/{item.id}/attempt"
    wrong = {"answer": "false", "review_token": first_token}
    result = client.post(path, json=wrong)
    assert result.status_code == 200, result.text
    assert result.json()["correct"] is False and result.json()["error_cause"] == "calculation"
    assert "重读定义" not in result.text
    assert client.post(path, json=wrong).json() == result.json()
    assert client.post(path, json={"answer": question.answer}).status_code == 409
    assert client.post("/api/today/quick-review/start", json={"target_id": f"srs:{item.id}"}).status_code == 404
    clock[0] += timedelta(minutes=10)
    second_token = open_quick(client, item)["review_token"]
    assert second_token != first_token
    retry = client.post(path, json={"answer": question.answer, "review_token": second_token,
                                    "self_reported_guess": True})
    assert retry.status_code == 200, retry.text
    assert retry.json()["correct"] and retry.json()["evidence_recorded"]
    assert retry.json()["independent_count"] == retry.json()["consecutive_correct"] == 0
    assert retry.json()["error_cause"] is None
    assert client.post(path, json=wrong).json() == result.json()
    assert db_session.scalar(select(func.count()).select_from(ReviewHistory)) == 2
    evidence = db_session.scalars(select(KnowledgeEvidence).where(KnowledgeEvidence.correct.is_(True))).one()
    assert evidence.independent is False


def test_answer_reveal_and_stale_token_cannot_credit_independence(client, db_session, world):
    question, item = review(db_session, world)
    answer = {"answer": question.answer}
    token = open_quick(client, item)["review_token"]
    # Defer and then make the item due at a different time within the same slot.
    item.due_at -= timedelta(seconds=10)
    db_session.commit()
    path = f"/api/review/items/{item.id}"
    stale = client.post(path + "/attempt", json={**answer, "review_token": token})
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "SOURCE_CHANGED"
    opened = open_quick(client, item)
    assert opened["source_document_id"] is opened["source_locator"] is None
    assert client.post(path + "/check", json=answer).status_code == 200
    attempt = client.post(path + "/attempt", json={**answer, "review_token": opened["review_token"]})
    assert attempt.status_code == 200, attempt.text
    assert attempt.json()["correct"] and attempt.json()["independent_count"] == 0
    assert attempt.json()["consecutive_correct"] == 0
