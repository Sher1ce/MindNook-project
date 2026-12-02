"""T41 / B2 错题三态：复做幂等、多来源认证、轮次演进与隔离。"""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.models import (
    BlockAttempt, Course, CourseLesson, KnowledgeEvidence, KnowledgePoint, LectureBlock,
    MistakeState, Question, Quiz, ReviewHistory, ReviewItem, Subject, now,
)
from app.services.knowledge.knowledge import link_question


def _make_question(db_session, *, point=None, quiz=None, qtype="true_false",
                   stem="判断：水的沸点是 100 摄氏度", answer="true", ordinal=1):
    quiz = quiz or Quiz(title="三态测验", document_ids=[])
    db_session.add(quiz)
    db_session.flush()
    question = Question(quiz_id=quiz.id, ordinal=ordinal, type=qtype, stem=stem, answer=answer)
    db_session.add(question)
    db_session.flush()
    if point is not None:
        link_question(point, question.id)
    db_session.commit()
    return quiz, question


def _submit(client, quiz_id, question_id, answer, **extra):
    response = client.post(f"/api/quizzes/{quiz_id}/submit", json={
        "answers": [{"question_id": question_id, "answer": answer, **extra}],
        "allow_ai": False,
    })
    assert response.status_code == 200, response.text
    return response.json()


def _state_of(db_session, question_id):
    db_session.expire_all()
    row = db_session.scalar(select(MistakeState).where(MistakeState.item_key == f"question:{question_id}"))
    assert row is not None
    return row


def _review_item_of(db_session, question_id):
    db_session.expire_all()
    item = db_session.scalar(select(ReviewItem).where(ReviewItem.question_id == question_id))
    assert item is not None
    return item


def _shift(db_session, state, *, corrected_days=0, redo_days=None):
    state.corrected_at = now() - timedelta(days=corrected_days) if corrected_days else now()
    state.redo_at = now() - timedelta(days=redo_days) if redo_days is not None else (
        state.corrected_at + timedelta(hours=24))
    db_session.commit()


def _correct(client, mistake_id, *, cause="看错了单位", fix="先换算单位再代入", version=1, key="k1"):
    return client.post(f"/api/mistakes/{mistake_id}/correction", json={
        "cause": cause, "fix": fix, "version": version, "idempotency_key": key,
    })


def _verify(client, mistake_id, *, ref, version, key="r1"):
    return client.post(f"/api/mistakes/{mistake_id}/redo-verification", json={
        "attempt_ref": ref, "version": version, "idempotency_key": key,
    })


@pytest.fixture
def wrong_question(client, db_session):
    point = KnowledgePoint(user_id="local", name="物态变化", understanding_status="没接触过")
    db_session.add(point)
    db_session.commit()
    quiz, question = _make_question(db_session, point=point)
    wrong = _submit(client, quiz.id, question.id, "false")
    assert wrong["correct_count"] == 0
    return point, quiz, question, _state_of(db_session, question.id)


def test_replay_of_same_verification_is_idempotent(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    assert _correct(client, state.id, version=1).status_code == 200
    state = _state_of(db_session, question.id)
    _shift(db_session, state, corrected_days=3, redo_days=2)
    right = _submit(client, quiz.id, question.id, "true")
    ref = {"kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id}
    first = _verify(client, state.id, ref=ref, version=2, key="same")
    assert first.status_code == 200 and first.json()["verified"] is True
    replay = _verify(client, state.id, ref=ref, version=2, key="same")
    assert replay.status_code == 200
    assert replay.json()["evidence_ids"] == first.json()["evidence_ids"]
    rows = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.dedupe_key == f"quiz:{right['attempt_id']}:{question.id}"))
    assert rows == 1


def test_second_redo_verification_is_invalid_transition(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    assert _correct(client, state.id, version=1).status_code == 200
    state = _state_of(db_session, question.id)
    _shift(db_session, state, corrected_days=3, redo_days=2)
    right = _submit(client, quiz.id, question.id, "true")
    assert _verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=2).status_code == 200
    response = _verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=3, key="other")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "INVALID_TRANSITION"


def test_unknown_or_foreign_attempt_ref_is_rejected(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    assert _correct(client, state.id, version=1).status_code == 200
    state = _state_of(db_session, question.id)
    _shift(db_session, state, corrected_days=3, redo_days=2)
    response = _verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": "missing", "question_key": question.id,
    }, version=2)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_REF"
    manual = _verify(client, state.id, ref={"kind": "manual", "id": question.id}, version=2)
    assert manual.status_code == 422


def test_review_history_attempt_can_certify_and_reuses_evidence(client, db_session, wrong_question):
    point, quiz, question, state = wrong_question
    assert _correct(client, state.id, version=1).status_code == 200
    state = _state_of(db_session, question.id)
    _shift(db_session, state, corrected_days=3, redo_days=2)
    item = _review_item_of(db_session, question.id)
    before = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.knowledge_point_id == point.id))
    attempt = client.post(f"/api/review/items/{item.id}/attempt", json={"answer": "true"})
    assert attempt.status_code == 200, attempt.text
    history = db_session.scalar(select(ReviewHistory).where(ReviewHistory.review_item_id == item.id))
    assert history is not None and history.correct is True
    after_submit = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.knowledge_point_id == point.id))
    assert after_submit == before + 1
    response = _verify(client, state.id, ref={
        "kind": "review_history", "id": history.id, "question_key": question.id,
    }, version=2)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verified"] is True
    assert body["mistake"]["status"] == "redo_passed"
    assert body["evidence_ids"]
    rows = list(db_session.scalars(select(KnowledgeEvidence).where(
        KnowledgeEvidence.dedupe_key == f"review:{history.id}")))
    assert len(rows) == 1 and rows[0].id in body["evidence_ids"]
    total = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.knowledge_point_id == point.id))
    assert total == after_submit


def test_review_history_with_hint_cannot_certify(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    assert _correct(client, state.id, version=1).status_code == 200
    state = _state_of(db_session, question.id)
    _shift(db_session, state, corrected_days=3, redo_days=2)
    item = _review_item_of(db_session, question.id)
    attempt = client.post(f"/api/review/items/{item.id}/attempt",
                          json={"answer": "true", "used_hint": True})
    assert attempt.status_code == 200, attempt.text
    history = db_session.scalar(select(ReviewHistory).where(ReviewHistory.review_item_id == item.id))
    response = _verify(client, state.id, ref={
        "kind": "review_history", "id": history.id, "question_key": question.id,
    }, version=2)
    assert response.status_code == 200
    assert response.json()["verified"] is False
    assert response.json()["mistake"]["status"] == "corrected"


def test_origin_snapshot_keeps_the_first_wrong_answer(client, db_session, wrong_question):
    point, quiz, question, state = wrong_question
    first_ref = state.origin_ref
    item = _review_item_of(db_session, question.id)
    attempt = client.post(f"/api/review/items/{item.id}/attempt", json={"answer": "错误"})
    assert attempt.status_code == 200, attempt.text
    db_session.expire_all()
    state = _state_of(db_session, question.id)
    assert state.status == "pending"
    assert state.origin_ref == first_ref
    assert state.origin_snapshot["answer"] == "false"
    assert state.last_wrong_ref["kind"] == "review_history"
    assert state.last_wrong_ref["id"] != first_ref["id"]


def test_block_attempt_kind_can_certify_redo(client, db_session):
    """T41 块题优先用 block_attempt 引用；证据同样复用 B1 的 block:{attempt} 键。"""
    subject = Subject(user_id="local", name="数学")
    db_session.add(subject)
    db_session.flush()
    point = KnowledgePoint(user_id="local", name="极限", subject_id=subject.id, understanding_status="能跟做")
    course = Course(user_id="local", subject_id=subject.id, title="微积分")
    db_session.add_all([point, course])
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, title="极限", order_index=0, status="in_progress")
    db_session.add(lesson)
    db_session.flush()
    block = LectureBlock(
        course_id=course.id, lesson_id=lesson.id, order_index=0, title="极限讲义",
        content_md="正文", status="ready", source_doc_ids=[],
        questions=[{"id": "bq1", "stem": "极限存在则唯一", "type": "true_false",
                    "answer": "true", "difficulty": "easy", "knowledge_point_id": point.id}],
    )
    db_session.add(block)
    db_session.commit()

    wrong = client.post(f"/api/learning/blocks/{block.id}/submit", json={
        "answer": "false", "question_id": "bq1", "idempotency_key": "wrong-1"})
    assert wrong.status_code == 200, wrong.text
    state = db_session.scalar(select(MistakeState).where(MistakeState.block_id == block.id))
    assert state is not None and state.status == "pending"
    assert state.item_key == f"block:{block.id}:bq1"
    assert state.point_ids == [point.id]
    assert _correct(client, state.id, version=1).status_code == 200
    state = db_session.scalar(select(MistakeState).where(MistakeState.block_id == block.id))
    _shift(db_session, state, corrected_days=3, redo_days=2)

    right = client.post(f"/api/learning/blocks/{block.id}/submit", json={
        "answer": "true", "question_id": "bq1", "idempotency_key": "right-1"})
    assert right.status_code == 200, right.text
    assert right.json()["correct"] is True
    attempt_id = right.json()["attempt_id"]
    response = _verify(client, state.id, ref={
        "kind": "block_attempt", "id": attempt_id, "question_key": "bq1",
    }, version=2)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verified"] is True and body["mistake"]["status"] == "redo_passed", body
    rows = list(db_session.scalars(select(KnowledgeEvidence).where(KnowledgeEvidence.dedupe_key == f"block:{attempt_id}")))
    assert len(rows) == 1 and rows[0].id in body["evidence_ids"]
    assert db_session.get(BlockAttempt, attempt_id) is not None


def test_new_wrong_answer_opens_next_cycle(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    assert _correct(client, state.id, version=1).status_code == 200
    state = _state_of(db_session, question.id)
    _shift(db_session, state, corrected_days=3, redo_days=2)
    right = _submit(client, quiz.id, question.id, "true")
    assert _verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=2).status_code == 200

    _submit(client, quiz.id, question.id, "false")
    db_session.expire_all()
    state = _state_of(db_session, question.id)
    assert state.status == "pending"
    assert state.cycle == 2
    assert state.cause is None and state.fix is None
    assert state.corrected_at is None and state.redo_at is None
    assert state.redone_at is None and state.redo_evidence_id is None
    detail = client.get(f"/api/mistakes/{state.id}").json()
    assert detail["transitions"][-1]["to"] == "pending"
    assert detail["transitions"][0]["cause"] == "看错了单位"
    response = _verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=state.version, key="new-round")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "INVALID_TRANSITION"


def test_correction_after_passing_requires_new_cycle(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    assert _correct(client, state.id, version=1).status_code == 200
    state = _state_of(db_session, question.id)
    _shift(db_session, state, corrected_days=3, redo_days=2)
    right = _submit(client, quiz.id, question.id, "true")
    assert _verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=2).status_code == 200
    response = _correct(client, state.id, version=3, key="after-pass")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "INVALID_TRANSITION"


def test_other_user_cannot_read_or_change(client, db_session, wrong_question, monkeypatch):
    _, _, _, state = wrong_question
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get(f"/api/mistakes/{state.id}").status_code == 404
    res = client.get("/api/mistakes")
    assert res.status_code == 200 and res.json()["total"] == 0
    response = _correct(client, state.id, version=1)
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "NOT_FOUND"
