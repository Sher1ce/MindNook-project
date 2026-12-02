"""R7 M2 plan contracts: shared scheduling, real receipts and canonical accounting.

Shared teaching fixtures deliberately avoid model calls. All writes stay in the
per-test database; receipt rows represent facts, never mocked successful grading.
"""
import copy
import sys
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.models import (
    DailyTaskCompletion, Document, LearningEvent, MistakeState, ReviewHistory, ReviewItem,
    Subject, UserSettings, UserWord, WordReview,
)
from app.services.teaching import daily_plan
from app.services.review.srs import review_date
from test_b2_daily_plan import (
    block_question, make_course, make_point, make_question, make_review, set_budget,
)


@pytest.fixture(autouse=True)
def r7_enabled(monkeypatch):
    monkeypatch.setattr(get_settings(), "r7_plan_enabled", True)


@pytest.fixture
def clock(client, monkeypatch):
    current = [datetime(2026, 11, 14, 8)]
    # Freeze imported app clocks, including the completion module and executors.
    for name, module in list(sys.modules.items()):
        if name.startswith("app.") and callable(getattr(module, "now", None)):
            monkeypatch.setattr(module, "now", lambda: current[0])
    monkeypatch.setattr(sys.modules["test_b2_daily_plan"], "now", lambda: current[0])
    return current


@pytest.fixture
def world(db_session, document, clock):
    subject = Subject(user_id="local", name="数学")
    db_session.add(subject)
    db_session.commit()
    point = make_point(db_session, "极限", "能跟做", subject)
    return subject, point, document


def plan(client, **params):
    response = client.get("/api/learning/plan", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def review(db, world, *, mapped=True):
    _, point, document = world
    _, question = make_question(db, point if mapped else None, document["id"])
    return question, make_review(db, question)


def redo(db, world, question, clock, cycle=1):
    subject, point, _ = world
    state = MistakeState(
        user_id="local", item_key=f"question:{question.id}", question_id=question.id,
        subject_id=subject.id, point_ids=[point.id], status="corrected", cycle=cycle,
        version=2, cause="定义混淆", fix="重读定义", origin_snapshot={},
        corrected_at=clock[0] - timedelta(days=2), redo_at=clock[0] - timedelta(days=1),
    )
    db.add(state)
    db.commit()
    return state


def receipt(db, item, clock, *, correct=False, user_id="local", minutes_ago=0):
    row = ReviewHistory(
        user_id=user_id, review_item_id=item.id, answer="false" if not correct else "true",
        correct=correct, quality=None, interval_days=1,
        due_at=clock[0] + timedelta(days=1), status="learning",
        created_at=clock[0] - timedelta(minutes=minutes_ago),
    )
    db.add(row)
    db.commit()
    return {"kind": "review_history", "id": row.id, "question_key": item.question_id}


def complete(client, task, refs=(), *, key=None, alias=False):
    body = {"task_token": task["task_token"], "action_refs": list(refs)}
    if key:
        body["idempotency_key"] = key
    path = f"/api/learning/plan/tasks/{task['id']}/complete"
    if alias:
        path = "/api/learning/plan/complete"
        body["task_id"] = task["id"]
    return client.post(path, json=body)


def pending(body, kind=None):
    return [task for task in body["tasks"] if task["status"] == "pending"
            and (kind is None or task["kind"] == kind)]


def stored_minutes(db):
    return db.scalar(select(func.coalesce(func.sum(DailyTaskCompletion.minutes), 0)))


def lesson(db, world):
    subject, point, document = world
    return make_course(db, subject, blocks=[{
        "questions": [block_question("block-q", point.id)],
        "source_doc_ids": [document["id"]],
    }])


def test_budget_defers_entire_pair_after_six_completed_minutes(
        client, db_session, world, clock):
    set_budget(client, 10)
    items = [review(db_session, world)[1] for _ in range(2)]
    refs = {item.id: receipt(db_session, item, clock) for item in items}
    for task in pending(plan(client), "review"):
        assert complete(client, task, [refs[task["action"]["ref_id"]]]).status_code == 200
    lesson(db_session, world)
    before = db_session.scalar(select(func.count()).select_from(DailyTaskCompletion))
    body = plan(client)
    assert not pending(body, "watch") and not pending(body, "practice")
    assert any(row["reason_code"] == "budget" and row["required_minutes"] == 9
               for row in body["deferred"])
    assert body["completed_minutes"] == body["total_minutes"] == 6
    assert body["remaining_minutes"] == body["unallocated_minutes"] == 4
    assert db_session.scalar(select(func.count()).select_from(DailyTaskCompletion)) == before


def test_quota_eight_used_four_new_one_retry_and_filter_share_global_limit(
        client, db_session, world, clock):
    db_session.add(UserSettings(user_id="local", review_daily_quota=10))
    db_session.commit()
    used = []
    for index in range(8):
        _, item = review(db_session, world)
        item.last_review_date = review_date(clock[0])
        item.reviews_today = 1
        item.due_at = clock[0] + timedelta(days=1)
        used.append(item)
    used[0].due_at = clock[0] - timedelta(minutes=1)
    fresh = [review(db_session, world)[1] for _ in range(4)]
    db_session.commit()
    body = plan(client)
    tasks = pending(body, "review")
    assert len(tasks) == 3
    assert body["review_quota"] == {"limit": 10, "used": 8, "remaining": 2, "retries": 1}
    ids = {task["action"]["ref_id"] for task in tasks}
    assert used[0].id in ids
    assert len(ids & {item.id for item in fresh}) == 2
    assert len([row for row in body["deferred"] if row["reason_code"] == "quota"]) == 2
    filtered = plan(client, subject_id=world[0].id)
    assert filtered["review_quota"] == body["review_quota"]
    assert filtered["total_minutes"] == body["total_minutes"] == 9
    assert {task["id"] for task in pending(filtered, "review")} == {
        task["id"] for task in tasks}
    other = Subject(user_id="local", name="物理")
    db_session.add(other)
    db_session.commit()
    empty_filter = plan(client, subject_id=other.id)
    assert empty_filter["tasks"] == []
    assert empty_filter["review_quota"] == body["review_quota"]
    assert empty_filter["total_minutes"] == 9


def test_same_question_merges_srs_redo_at_four_minutes_retention_stays_separate(
        client, db_session, world, clock):
    question, item = review(db_session, world)
    state = redo(db_session, world, question, clock)
    _, _, blocks = lesson(db_session, world)
    check = LearningEvent(
        user_id="local", subject_id=world[0].id, knowledge_point_id=world[1].id,
        block_id=blocks[0].id, kind="check", created_at=clock[0] - timedelta(days=1),
        detail={"question": "同知识点的延迟复测", "due_at": "2026-11-14T07:00:00Z",
                "block_id": blocks[0].id},
    )
    db_session.add(check)
    db_session.commit()
    body = plan(client)
    task = pending(body, "review")[0]
    assert task["minutes"] == 4
    assert set(task["due_ids"]) == {f"srs:{item.id}", f"redo:{state.id}:1"}
    assert {ref["kind"] for ref in task["question_refs"]} == {"review_item", "mistake"}
    assert pending(body, "retention")[0]["due_ids"] == [f"retention:{check.id}"]
    assert body["due_counts"] == {"srs": 1, "retention": 1, "mistake_redo": 1}


def test_v2_snapshot_contains_slot_cycle_and_canonical_obligations(
        client, db_session, world, clock):
    question, item = review(db_session, world)
    state = redo(db_session, world, question, clock, cycle=3)
    task = pending(plan(client), "review")[0]
    snapshot = daily_plan.read_task_token(task["task_token"])["s"]
    assert snapshot["token_version"] == 2
    assert snapshot["action_refs"] == []
    assert snapshot["slot"] == 1 and snapshot["cycle"] == 3
    assert {tuple((row["due_id"], row["kind"], row["ref_id"], row["question_key"],
                   row["slot"], row["cycle"])) for row in snapshot["obligations"]} == {
        (f"srs:{item.id}", "srs", item.id, question.id, 1, None),
        (f"redo:{state.id}:3", "mistake_redo", state.id, question.id, None, 3),
    }


def test_retry_slot_two_is_distinct_and_each_slot_is_billed_once(
        client, db_session, world, clock):
    _, item = review(db_session, world)
    first = pending(plan(client), "review")[0]
    ref1 = receipt(db_session, item, clock)
    item.last_review_date, item.reviews_today = review_date(clock[0]), 1
    item.due_at = clock[0] + timedelta(minutes=10)
    db_session.commit()
    assert complete(client, first, [ref1], key="first").status_code == 200
    clock[0] += timedelta(minutes=11)
    second = pending(plan(client), "review")[0]
    assert second["slot"] == 2 and first["id"] != second["id"]
    ref2 = receipt(db_session, item, clock)
    item.reviews_today, item.due_at = 2, clock[0] + timedelta(days=1)
    db_session.commit()
    assert complete(client, second, [ref2], key="second").status_code == 200
    assert complete(client, first, [ref1], key="first-again").status_code == 200
    assert complete(client, second, [ref2], alias=True).status_code == 200
    assert stored_minutes(db_session) == 6
    after = plan(client)
    assert not pending(after, "review") and after["completed_minutes"] == 6


def test_normal_cram_and_subject_course_filters_preserve_ids_and_accounting(
        client, db_session, world, clock):
    _, item = review(db_session, world)
    task = pending(plan(client), "review")[0]
    assert pending(plan(client, mode="cram"), "review")[0]["id"] == task["id"]
    ref = receipt(db_session, item, clock)
    assert complete(client, task, [ref]).status_code == 200
    course, _, _ = lesson(db_session, world)
    for params in ({}, {"mode": "cram"}, {"mode": "normal"},
                   {"subject_id": world[0].id}, {"course_id": course.id}):
        body = plan(client, **params)
        assert body["completed_minutes"] == 3 and body["remaining_minutes"] == 27
        assert not any(t["id"] == task["id"] for t in pending(body))
    assert stored_minutes(db_session) == 3


@pytest.mark.parametrize("alias", [False, True])
def test_completion_retries_return_saved_receipts_without_regrading(
        client, db_session, world, clock, alias):
    _, item = review(db_session, world)
    task = pending(plan(client), "review")[0]
    ref = receipt(db_session, item, clock)
    # The real action has already advanced its source; complete must still work.
    item.due_at = clock[0] + timedelta(days=1)
    item.last_review_date, item.reviews_today = review_date(clock[0]), 1
    db_session.commit()
    first = complete(client, task, [ref], key="network-retry", alias=alias)
    second = complete(client, task, [ref], key="network-retry", alias=alias)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert first.json()["verification_state"] == "verified"
    assert first.json()["saved_action_refs"] == [ref]
    assert stored_minutes(db_session) == 3
    assert db_session.scalar(select(func.count()).select_from(ReviewHistory)) == 1


def test_conflicting_idempotency_key_and_over_budget_leave_action_facts_intact(
        client, db_session, world, clock):
    set_budget(client, 6)
    items = [review(db_session, world)[1] for _ in range(2)]
    tasks = pending(plan(client), "review")
    refs = {item.id: receipt(db_session, item, clock) for item in items}
    first, second = tasks
    ref1, ref2 = (refs[t["action"]["ref_id"]] for t in tasks)
    assert complete(client, first, [ref1], key="shared").status_code == 200
    conflict = complete(client, second, [ref2], key="shared")
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "IDEMPOTENCY_CONFLICT"
    set_budget(client, 4)
    exceeded = complete(client, second, [ref2], key="second")
    assert exceeded.status_code == 409
    assert exceeded.json()["detail"]["code"] == "BUDGET_EXCEEDED"
    assert stored_minutes(db_session) == 3
    assert db_session.scalar(select(func.count()).select_from(ReviewHistory)) == 2


def test_defer_without_an_attempt_is_not_a_completion_receipt(
        client, db_session, world):
    _, item = review(db_session, world)
    task = pending(plan(client), "review")[0]
    response = client.post("/api/review/defer", json={"subject_id": world[0].id})
    assert response.status_code == 200
    rejected = complete(client, task)
    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "ACTION_REQUIRED"
    assert stored_minutes(db_session) == 0
    assert db_session.scalar(select(func.count()).select_from(ReviewHistory)) == 0


def test_redo_failure_returns_needs_work_without_advancing_mistake(
        client, db_session, world, clock):
    question, item = review(db_session, world)
    state = redo(db_session, world, question, clock)
    task = pending(plan(client), "review")[0]
    context = {"task_id": task["id"], "task_token": task["task_token"]}
    attempt = client.post(f"/api/review/items/{item.id}/attempt", json={
        "answer": "false", "plan_context": context,
    }, headers={"Idempotency-Key": "merged-redo-wrong"})
    assert attempt.status_code == 200, attempt.text
    assert attempt.json()["correct"] is False
    ref = attempt.json()["attempt_ref"]
    db_session.refresh(state)
    verification = client.post(f"/api/mistakes/{state.id}/redo-verification", json={
        "attempt_ref": ref, "version": state.version, "idempotency_key": "redo-fail",
        "plan_context": context,
    })
    assert verification.status_code == 200, verification.text
    assert verification.json()["verified"] is False
    transition = db_session.scalars(select(LearningEvent).where(
        LearningEvent.kind == "note").order_by(LearningEvent.created_at.desc())).first()
    assert transition.detail["mistake_id"] == state.id
    refs = [ref, {"kind": "mistake_verification", "id": transition.id,
                  "question_key": question.id}]
    result = complete(client, task, refs)
    assert result.status_code == 200, result.text
    assert result.json()["outcome"] == "needs_work"
    db_session.refresh(state)
    assert state.status == "corrected" and state.cycle == 1 and state.redone_at is None
    assert stored_minutes(db_session) == 4
    assert complete(client, task, refs).status_code == 200
    assert stored_minutes(db_session) == 4
    # A server-issued split view cannot charge the already completed SRS again.
    split = daily_plan.read_task_token(task["task_token"])["s"]
    split["obligations"] = [row for row in split["obligations"] if row["kind"] == "srs"]
    split["due_ids"], split["minutes"], split["cycle"] = [f"srs:{item.id}"], 3, None
    split["question_refs"] = [row for row in split["question_refs"] if row["kind"] == "review_item"]
    split_id = "split-after-merged-completion"
    token = daily_plan.sign_task("local", review_date(clock[0]), split_id, 3, split)
    duplicate = complete(client, {"id": split_id, "task_token": token}, [ref])
    assert duplicate.status_code in {200, 409}, duplicate.text
    assert stored_minutes(db_session) == 4
    assert not any(f"redo:{state.id}:1" in task["due_ids"] for task in pending(plan(client)))
    # A new correction cycle is a new obligation despite the same underlying question.
    state.cycle, state.redo_at = 2, clock[0] - timedelta(minutes=1)
    db_session.commit()
    next_cycle = next(task for task in pending(plan(client))
                      if f"redo:{state.id}:2" in task["due_ids"])
    assert next_cycle["id"] != task["id"] and next_cycle["cycle"] == 2


def test_missing_mapping_is_deferred_before_quota_and_catalog_stays_complete(
        client, db_session, world):
    db_session.add(UserSettings(user_id="local", review_daily_quota=1))
    db_session.commit()
    missing = [review(db_session, world, mapped=False)[1] for _ in range(4)]
    _, good = review(db_session, world)
    body = plan(client)
    assert [t["action"]["ref_id"] for t in pending(body, "review")] == [good.id]
    unmapped = [row for row in body["deferred"] if row["reason_code"] == "point_unmapped"]
    assert len(unmapped) == 4
    assert {due for row in unmapped for due in row["due_ids"]} == {
        f"srs:{item.id}" for item in missing}
    catalog = client.get("/api/review/items", params={"due": "false", "ignore_quota": "true"})
    assert catalog.status_code == 200 and len(catalog.json()) == 5


@pytest.mark.parametrize("scope", ["subject_id", "course_id"])
@pytest.mark.parametrize("identifier", ["missing", "foreign"])
def test_unknown_or_foreign_filter_is_404(client, db_session, scope, identifier):
    from app.models import Course
    if identifier == "foreign":
        row = Subject(id="foreign-subject", name="他人", user_id="other")
        db_session.add(row)
        db_session.flush()
        if scope == "course_id":
            db_session.add(Course(id="foreign", user_id="other", subject_id=row.id, title="他课"))
        else:
            row.id = "foreign"
        db_session.commit()
    assert client.get("/api/learning/plan", params={scope: identifier}).status_code == 404


def test_cross_user_receipt_cannot_spend_minutes(client, db_session, world, clock):
    _, item = review(db_session, world)
    task = pending(plan(client), "review")[0]
    ref = receipt(db_session, item, clock, user_id="other")
    result = complete(client, task, [ref])
    assert result.status_code == 404, result.text
    assert stored_minutes(db_session) == 0


def test_word_task_has_no_fake_point_and_uses_word_review_fact(
        client, db_session, clock):
    word = UserWord(user_id="local", word="obligation", due_at=clock[0] - timedelta(days=1))
    db_session.add(word)
    db_session.commit()
    task = pending(plan(client), "word")[0]
    assert task["minutes"] == 1 and task["target_point"] is None
    assert task["action"] == {"kind": "word", "ref_id": word.id}
    row = WordReview(user_id="local", word=word.word, result="correct",
                     interval_days=1, created_at=clock[0])
    db_session.add(row)
    db_session.commit()
    result = complete(client, task, [{"kind": "word_review", "id": row.id,
                                     "question_key": word.word}])
    assert result.status_code == 200, result.text
    assert stored_minutes(db_session) == 1


def test_retention_saved_answer_can_be_accounted_after_it_leaves_due_list(
        client, db_session, world, clock):
    _, _, blocks = lesson(db_session, world)
    check = LearningEvent(
        user_id="local", subject_id=world[0].id, knowledge_point_id=world[1].id,
        block_id=blocks[0].id, kind="check", created_at=clock[0] - timedelta(days=1),
        detail={"question": "请说出定义", "block_id": blocks[0].id,
                "due_at": "2026-11-14T07:00:00Z"},
    )
    db_session.add(check)
    db_session.commit()
    task = pending(plan(client), "retention")[0]
    answer = LearningEvent(
        user_id="local", subject_id=world[0].id, knowledge_point_id=world[1].id,
        block_id=blocks[0].id, kind="retention", correct=False, created_at=clock[0],
        detail={"check_event_id": check.id, "answer": "忘记了", "correct": False},
    )
    db_session.add(answer)
    db_session.commit()
    assert not pending(plan(client), "retention")
    ref = {"kind": "learning_event", "id": answer.id, "question_key": check.id}
    result = complete(client, task, [ref])
    assert result.status_code == 200, result.text
    assert result.json()["completed_minutes"] == 4 and stored_minutes(db_session) == 4
    assert complete(client, task, [ref]).status_code == 200
    assert stored_minutes(db_session) == 4


def test_flag_off_preserves_full_legacy_empty_response_snapshot(client, monkeypatch, clock):
    monkeypatch.setattr(get_settings(), "r7_plan_enabled", False)
    assert plan(client) == {
        "day": "2026-11-14", "timezone": "Asia/Shanghai", "minutes_budget": 30,
        "total_minutes": 0, "completed_minutes": 0, "remaining_minutes": 30,
        "tasks": [], "deferred": [],
    }


def test_flag_off_still_reads_v2_completed_snapshot(client, db_session, world, clock, monkeypatch):
    _, item = review(db_session, world)
    task = pending(plan(client), "review")[0]
    ref = receipt(db_session, item, clock)
    assert complete(client, task, [ref]).status_code == 200
    monkeypatch.setattr(get_settings(), "r7_plan_enabled", False)
    body = plan(client)
    assert body["completed_minutes"] == 3 and body["remaining_minutes"] == 27
    assert body["total_minutes"] >= body["completed_minutes"]
    assert stored_minutes(db_session) == 3
    assert complete(client, task, [ref]).status_code == 200
    assert stored_minutes(db_session) == 3


def test_legacy_v1_completion_restores_full_snapshot_and_blocks_slot_one_double_charge(
        client, db_session, world, clock, monkeypatch):
    monkeypatch.setattr(get_settings(), "r7_plan_enabled", False)
    _, item = review(db_session, world)
    old = pending(plan(client), "review")[0]
    assert complete(client, old).status_code == 200
    row = db_session.get(DailyTaskCompletion, ("local", review_date(clock[0]), old["id"]))
    legacy_snapshot = copy.deepcopy(row.task_snapshot)
    monkeypatch.setattr(get_settings(), "r7_plan_enabled", True)
    body = plan(client)
    assert body["completed_minutes"] == 3
    assert not any(f"srs:{item.id}" in task["due_ids"] and task["slot"] == 1
                   for task in pending(body))
    assert row.task_snapshot == legacy_snapshot
    assert complete(client, old).status_code == 200
    assert stored_minutes(db_session) == 3


@pytest.mark.parametrize("offset", [-1, 1])
def test_non_current_plan_day_is_explicitly_unsupported(client, clock, offset):
    day = review_date(clock[0]) + timedelta(days=offset)
    response = client.get("/api/learning/plan", params={"day": day.isoformat()})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "UNSUPPORTED_PLAN_DAY"


def test_real_review_plan_execution_replays_once_then_completes(
        client, db_session, world, clock):
    _, item = review(db_session, world)
    task = pending(plan(client), "review")[0]
    payload = {"answer": "true", "plan_context": {
        "task_id": task["id"], "task_token": task["task_token"]}}
    path = f"/api/review/items/{item.id}/attempt"
    headers = {"Idempotency-Key": "real-review-attempt"}
    first = client.post(path, json=payload, headers=headers)
    again = client.post(path, json=payload, headers=headers)
    assert first.status_code == again.status_code == 200, (first.text, again.text)
    assert first.json() == again.json() and first.json()["correct"] is True
    ref = first.json()["attempt_ref"]
    assert ref["kind"] == "review_history" and ref["question_key"] == item.question_id
    assert db_session.scalar(select(func.count()).select_from(ReviewHistory)) == 1
    conflict = client.post(path, json={**payload, "answer": "false"}, headers=headers)
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "IDEMPOTENCY_CONFLICT"
    result = complete(client, task, [ref], key="real-review-complete")
    assert result.status_code == 200, result.text
    assert result.json()["saved_action_refs"] == [ref] and stored_minutes(db_session) == 3


def test_task_content_hides_answers_and_refuses_changed_source(client, db_session, world):
    question, _ = review(db_session, world)
    question.explanation = "不得在执行详情中泄露的解释"
    db_session.commit()
    task = pending(plan(client), "review")[0]
    path = f"/api/learning/plan/tasks/{task['id']}/content"
    headers = {"X-Plan-Task-Token": task["task_token"]}
    response = client.get(path, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["prompt"] == question.stem
    def keys(value):
        if isinstance(value, dict):
            return set(value).union(*(keys(item) for item in value.values()))
        if isinstance(value, list):
            return set().union(*(keys(item) for item in value))
        return set()
    assert not keys(response.json()) & {"answer", "correct_answer", "explanation"}
    source = db_session.get(Document, world[2]["id"])
    source.status = "archived"
    db_session.commit()
    changed = client.get(path, headers=headers)
    assert changed.status_code == 409
    assert changed.json()["detail"]["code"] == "SOURCE_CHANGED"


def test_generic_event_writer_cannot_forge_mistake_verification(client, db_session, world):
    response = client.post("/api/learning/events", json={
        "kind": "note", "subject_id": world[0].id,
        "detail": {"event_type": "mistake_transition", "mistake_id": "forged",
                   "cycle": 1, "from": "corrected", "to": "redo_passed"},
    })
    assert response.status_code == 422, response.text
    assert db_session.scalar(select(func.count()).select_from(LearningEvent)) == 0


def test_cram_future_wrong_word_can_read_execute_and_complete(client, db_session, clock):
    word = UserWord(user_id="local", word="converge", wrong_count=2,
                    due_at=clock[0] + timedelta(days=3))
    db_session.add(word)
    db_session.commit()
    assert not pending(plan(client), "word")
    task = pending(plan(client, mode="cram"), "word")[0]
    assert task["due_at"] is None and task["due_ids"] == []
    content = client.get(f"/api/learning/plan/tasks/{task['id']}/content",
                         headers={"X-Plan-Task-Token": task["task_token"]})
    assert content.status_code == 200 and content.json()["prompt"] == word.word
    response = client.post(f"/api/wordbook/{word.word}/review", json={
        "result": "known", "plan_context": {
            "task_id": task["id"], "task_token": task["task_token"]},
    }, headers={"Idempotency-Key": "cram-future-word"})
    assert response.status_code == 200, response.text
    ref = response.json()["attempt_ref"]
    result = complete(client, task, [ref])
    assert result.status_code == 200, result.text
    assert stored_minutes(db_session) == 1
