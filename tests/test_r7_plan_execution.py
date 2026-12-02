"""R7 M2 real executor contracts and concurrent completion accounting (teaching)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app import db
from app.config import get_settings
from app.models import (
    BlockAttempt, DailyTaskCompletion, LearningEvent, LessonPoint, MistakeState,
    ReviewHistory, UserWord,
)
from app.services.teaching import plan_completion
from app.services.review import retention
from test_b2_daily_plan import block_question, make_course, make_question, set_budget
from test_r7_plan import (
    clock as clock, complete, lesson, pending, plan, r7_enabled as r7_enabled,
    review, stored_minutes, world as world,
)
from test_retention import FakeRetentionLLM


def context(task):
    return {"task_id": task["id"], "task_token": task["task_token"]}


def course_tasks(client, session, world, count=1):
    subject, point, document = world
    _, lesson_row, blocks = make_course(session, subject, blocks=[{
        "questions": [block_question(f"block-q-{index}", point.id) for index in range(count)],
        "source_doc_ids": [document["id"]],
    }])
    body = plan(client)
    return lesson_row, blocks[0], pending(body, "watch")[0], pending(body, "practice")[0]


def read_lecture(client, task, world, *, key="lecture-read"):
    response = client.post("/api/learning/events", json={
        "kind": "lecture", "subject_id": world[0].id,
        "block_id": task["block_id"], "knowledge_point_id": world[1].id,
        "detail": {"reading_completed": True}, "plan_context": context(task),
    }, headers={"Idempotency-Key": key})
    assert response.status_code == 200, response.text
    return response.json()["attempt_ref"]


def submit_block(client, block, task, question_key, *, answer="true", key="block-submit"):
    response = client.post(f"/api/learning/blocks/{block.id}/submit", json={
        "question_id": question_key, "answer": answer, "used_hint": False,
        "used_answer": False, "plan_context": context(task),
    }, headers={"Idempotency-Key": key})
    assert response.status_code == 200, response.text
    return response.json()


def test_watch_completion_keeps_only_practice_half_of_the_atomic_group(
        client, db_session, world):
    set_budget(client, 9)
    _, block, watch, practice = course_tasks(client, db_session, world)
    ref = read_lecture(client, watch, world)
    event = db_session.get(LearningEvent, ref["id"])
    assert event.kind == "lecture" and event.block_id == block.id
    done = complete(client, watch, [ref])
    assert done.status_code == 200, done.text
    assert done.json()["completed_minutes"] == 5
    after = plan(client)
    assert [(task["kind"], task["id"]) for task in pending(after)] == [("practice", practice["id"])]
    assert pending(after)[0]["pair_id"] == watch["pair_id"]
    assert after["completed_minutes"] == 5 and after["total_minutes"] == 9
    assert after["remaining_minutes"] == 4 and after["unallocated_minutes"] == 0
    assert db_session.scalar(select(func.count()).select_from(BlockAttempt)) == 0


def test_multi_question_block_practice_needs_a_receipt_for_every_question(
        client, db_session, world):
    set_budget(client, 11)
    _, block, watch, practice = course_tasks(client, db_session, world, count=2)
    assert complete(client, watch, [read_lecture(client, watch, world)]).status_code == 200
    first = submit_block(client, block, practice, "block-q-0", key="practice-first")
    incomplete = complete(client, practice, [first["attempt_ref"]], key="partial-practice")
    assert incomplete.status_code == 422, incomplete.text
    assert incomplete.json()["detail"]["code"] == "ACTION_MISMATCH"
    assert stored_minutes(db_session) == 5
    second = submit_block(client, block, practice, "block-q-1", key="practice-second")
    refs = [first["attempt_ref"], second["attempt_ref"]]
    done = complete(client, practice, refs, key="full-practice")
    assert done.status_code == 200, done.text
    assert done.json()["completed_minutes"] == 6 and stored_minutes(db_session) == 11
    assert complete(client, practice, refs, key="full-practice").json() == done.json()
    assert db_session.scalar(select(func.count()).select_from(BlockAttempt)) == 2
    assert db_session.scalar(select(func.count()).select_from(LearningEvent).where(
        LearningEvent.kind == "practice")) == 2
    assert pending(plan(client)) == []


@pytest.mark.parametrize("verification_key_style", ["bare", "composite"])
def test_block_redo_correct_answer_verification_and_accounting_share_identity(
        client, db_session, world, clock, verification_key_style):
    set_budget(client, 4)
    _, _, blocks = lesson(db_session, world)
    block, question_key = blocks[0], "block-q"
    state = MistakeState(
        user_id="local", item_key=f"block:{block.id}:{question_key}", block_id=block.id,
        question_key=question_key, subject_id=world[0].id, point_ids=[world[1].id],
        status="corrected", cycle=2, version=2, cause="误读定义", fix="按定义重做",
        corrected_at=clock[0] - timedelta(days=2), redo_at=clock[0] - timedelta(days=1),
        origin_snapshot={},
    )
    db_session.add(state)
    db_session.commit()
    task = pending(plan(client), "redo")[0]
    canonical = f"block:{block.id}:{question_key}"
    assert task["obligations"][0]["question_key"] == canonical
    attempted = submit_block(client, block, task, question_key, key="block-redo-answer")
    assert attempted["correct"] is True and attempted["attempt_ref"]["question_key"] == question_key
    event = db_session.get(LearningEvent, attempted["attempt_ref"]["id"])
    # ORM default clocks may predate freezing; follow the real persisted fact's time.
    clock[0] = max(clock[0], event.created_at)
    verified = client.post(f"/api/mistakes/{state.id}/redo-verification", json={
        "attempt_ref": attempted["attempt_ref"], "version": state.version,
        "plan_context": context(task),
    }, headers={"Idempotency-Key": "block-redo-verification"})
    assert verified.status_code == 200, verified.text
    assert verified.json()["verified"] is True
    verification_ref = verified.json()["attempt_ref"]
    if verification_key_style == "composite":
        verification_ref = {**verification_ref, "question_key": canonical}
    result = complete(client, task, [attempted["attempt_ref"], verification_ref])
    assert result.status_code == 200, result.text
    assert result.json()["outcome"] == "completed" and stored_minutes(db_session) == 4
    db_session.refresh(state)
    assert state.status == "redo_passed" and state.cycle == 2 and state.redo_evidence_id
    assert complete(client, task, [attempted["attempt_ref"], verification_ref]).status_code == 200
    assert stored_minutes(db_session) == 4


@pytest.mark.parametrize("kind,minutes", [("word", 1), ("retention", 4)])
def test_policy_rollback_reads_word_and_retention_completions_with_same_budget(
        client, db_session, world, clock, monkeypatch, kind, minutes):
    set_budget(client, 5)
    if kind == "word":
        word = UserWord(user_id="local", word="rollback", due_at=clock[0] - timedelta(days=1))
        db_session.add(word)
        db_session.commit()
        task = pending(plan(client), "word")[0]
        response = client.post(f"/api/wordbook/{word.word}/review", json={
            "result": "known", "plan_context": context(task),
        }, headers={"Idempotency-Key": "rollback-word"})
    else:
        _, lesson_row, blocks = lesson(db_session, world)
        db_session.add(LessonPoint(lesson_id=lesson_row.id, point_id=world[1].id))
        db_session.commit()
        monkeypatch.setattr(retention, "get_llm", lambda: FakeRetentionLLM())
        scheduled = client.post("/api/retention/check", json={
            "block_id": blocks[0].id, "question": "变量是什么？", "due_in_days": 0,
        })
        assert scheduled.status_code == 200, scheduled.text
        task = pending(plan(client), "retention")[0]
        response = client.post(f"/api/retention/{scheduled.json()['event_id']}/answer", json={
            "answer": "变量是对象的标签", "plan_context": context(task),
        }, headers={"Idempotency-Key": "rollback-retention"})
    assert response.status_code == 200, response.text
    ref = response.json()["attempt_ref"]
    assert complete(client, task, [ref]).status_code == 200
    monkeypatch.setattr(get_settings(), "r7_plan_enabled", False)
    legacy_view = plan(client)
    assert legacy_view["minutes_budget"] == 5
    assert legacy_view["completed_minutes"] == minutes
    assert legacy_view["remaining_minutes"] == 5 - minutes
    restored = next(row for row in legacy_view["tasks"] if row["id"] == task["id"])
    assert restored["kind"] == kind and restored["status"] == "completed"
    assert restored["completed_minutes"] == minutes and restored["task_token"] is None
    assert complete(client, task, [ref]).status_code == 200
    assert stored_minutes(db_session) == minutes
    monkeypatch.setattr(get_settings(), "r7_plan_enabled", True)
    assert plan(client)["completed_minutes"] == minutes


def test_two_independent_clients_racing_complete_cannot_overspend_budget(
        client, db_session, world):
    set_budget(client, 6)
    for _ in range(2):
        review(db_session, world)
    tasks = pending(plan(client), "review")
    refs = []
    for index, task in enumerate(tasks):
        response = client.post(f"/api/review/items/{task['action']['ref_id']}/attempt", json={
            "answer": "true", "plan_context": context(task),
        }, headers={"Idempotency-Key": f"racing-answer-{index}"})
        assert response.status_code == 200, response.text
        refs.append(response.json()["attempt_ref"])
    set_budget(client, 3)
    db_session.commit()
    barrier = Barrier(2)

    def finish(index):
        with db.SessionLocal() as session:
            barrier.wait(timeout=10)
            try:
                result = plan_completion.complete_task(
                    session, user_id="local", task_id=tasks[index]["id"],
                    task_token=tasks[index]["task_token"], action_refs=[refs[index]],
                    idempotency_key=f"racing-completion-{index}")
                return 200, result
            except HTTPException as exc:
                return exc.status_code, exc.detail

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(finish, range(2)))
    assert sorted(status for status, _ in results) == [200, 409], results
    assert next(body for status, body in results if status == 409)["code"] == "BUDGET_EXCEEDED"
    with db.SessionLocal() as session:
        assert stored_minutes(session) == 3
        assert session.scalar(select(func.count()).select_from(DailyTaskCompletion)) == 1
        assert session.scalar(select(func.count()).select_from(ReviewHistory)) == 2
    winner = next(index for index, (status, _) in enumerate(results) if status == 200)
    assert complete(client, tasks[winner], [refs[winner]]).status_code == 200
    assert plan(client)["completed_minutes"] == 3


def test_unpaired_practice_uses_nullable_action_and_signed_question_reference(
        client, db_session, world):
    quiz, question = make_question(db_session, world[1], world[2]["id"])
    task = pending(plan(client), "practice")[0]
    assert task["action"] is None
    assert task["question_refs"] == [{"kind": "question", "id": question.id,
                                      "question_key": question.id}]
    content = client.get(f"/api/learning/plan/tasks/{task['id']}/content",
                         headers={"X-Plan-Task-Token": task["task_token"]})
    assert content.status_code == 200, content.text
    assert content.json()["action"] is None and content.json()["prompt"] == question.stem
    response = client.post(f"/api/quizzes/{quiz.id}/submit", json={
        "answers": [{"question_id": question.id, "answer": "true"}],
        "plan_context": context(task),
    }, headers={"Idempotency-Key": "unpaired-practice"})
    assert response.status_code == 200, response.text
    assert complete(client, task, response.json()["attempt_refs"]).status_code == 200
    assert stored_minutes(db_session) == 4
