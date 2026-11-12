"""T41 / B2 错题三态：三态流转、证据门禁、幂等、隔离与审计。"""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.models import (
    BlockAttempt, Course, CourseLesson, KnowledgeEvidence, KnowledgePoint, LectureBlock,
    MistakeState, Question, Quiz, ReviewHistory, ReviewItem, Subject, now,
)
from app.services.knowledge import link_question


def make_question(db_session, *, point=None, quiz=None, qtype="true_false",
                  stem="判断：水的沸点是 100 摄氏度", answer="true", ordinal=1,
                  source_document_id=None):
    quiz = quiz or Quiz(title="三态测验", document_ids=[])
    db_session.add(quiz)
    db_session.flush()
    question = Question(quiz_id=quiz.id, ordinal=ordinal, type=qtype, stem=stem,
                        answer=answer, source_document_id=source_document_id)
    db_session.add(question)
    db_session.flush()
    if point is not None:
        link_question(point, question.id)
    db_session.commit()
    return quiz, question


def submit(client, quiz_id, question_id, answer, **extra):
    response = client.post(f"/api/quizzes/{quiz_id}/submit", json={
        "answers": [{"question_id": question_id, "answer": answer, **extra}],
        "allow_ai": False,
    })
    assert response.status_code == 200, response.text
    return response.json()


def mistake_list(client, **params):
    response = client.get("/api/mistakes", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def state_of(db_session, question_id):
    db_session.expire_all()
    row = db_session.scalar(select(MistakeState).where(
        MistakeState.item_key == f"question:{question_id}"))
    assert row is not None
    return row


def review_item_of(db_session, question_id):
    db_session.expire_all()
    item = db_session.scalar(select(ReviewItem).where(ReviewItem.question_id == question_id))
    assert item is not None
    return item


def shift(db_session, state, *, corrected_days=0, redo_days=None):
    """把时间窗拨到过去，避免测试依赖真实时钟跳跃。"""
    state.corrected_at = now() - timedelta(days=corrected_days) if corrected_days else now()
    state.redo_at = now() - timedelta(days=redo_days) if redo_days is not None else (
        state.corrected_at + timedelta(hours=24))
    db_session.commit()


def correct(client, mistake_id, *, cause="看错了单位", fix="先换算单位再代入",
            version=1, key="k1"):
    return client.post(f"/api/mistakes/{mistake_id}/correction", json={
        "cause": cause, "fix": fix, "version": version, "idempotency_key": key,
    })


def verify(client, mistake_id, *, ref, version, key="r1"):
    return client.post(f"/api/mistakes/{mistake_id}/redo-verification", json={
        "attempt_ref": ref, "version": version, "idempotency_key": key,
    })


@pytest.fixture
def wrong_question(client, db_session):
    point = KnowledgePoint(user_id="local", name="物态变化", understanding_status="没接触过")
    db_session.add(point)
    db_session.commit()
    quiz, question = make_question(db_session, point=point)
    wrong = submit(client, quiz.id, question.id, "false")
    assert wrong["correct_count"] == 0
    state = state_of(db_session, question.id)
    return point, quiz, question, state


# ---------------------------------------------------------------------------
# 创建与列表
# ---------------------------------------------------------------------------

def test_wrong_answer_creates_pending_without_counting_mastery(client, db_session, wrong_question):
    point, quiz, question, state = wrong_question
    evidence = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.knowledge_point_id == point.id))
    assert evidence == 1  # 只有 B1 的错答证据，不升档
    db_session.refresh(point)
    # 一次错答只产生弱证据，六档不会被抬到能独立做
    assert point.understanding_status in ("没接触过", "见过")

    listing = mistake_list(client)
    assert listing["total"] == 1
    item = listing["items"][0]
    assert item["id"] == state.id
    assert item["status"] == "pending"
    assert item["question_id"] == question.id
    assert item["point_ids"] == [point.id]
    assert item["point_names"] == ["物态变化"]
    assert item["cycle"] == 1 and item["version"] == 1
    assert item["origin_ref"] == {"kind": "quiz_attempt", "id": item["origin_ref"]["id"],
                                  "question_key": question.id}
    assert item["origin_snapshot"]["attempt_key"].startswith("quiz_attempt:")
    assert item["stem"] == question.stem
    assert item["transitions"] == []


def test_list_filters_status_and_subject(client, db_session, wrong_question):
    point, *_ = wrong_question
    assert mistake_list(client, status="pending")["total"] == 1
    assert mistake_list(client, status="corrected")["total"] == 0
    assert client.get("/api/mistakes", params={"status": "bogus"}).status_code == 422
    assert mistake_list(client, subject_id=point.subject_id or "x")["total"] == 0
    assert client.get("/api/mistakes", params={"limit": 0}).status_code == 422


def test_detail_and_unknown_id(client, db_session, wrong_question):
    _, _, _, state = wrong_question
    detail = client.get(f"/api/mistakes/{state.id}")
    assert detail.status_code == 200
    assert detail.json()["item_key"] == state.item_key
    assert client.get("/api/mistakes/nope").status_code == 404
    assert client.get("/api/mistakes/nope").json()["detail"]["code"] == "NOT_FOUND"


def test_manual_mistake_enters_pending_and_keeps_my_answer(client, db_session):
    response = client.post("/api/mistakes", json={
        "question_text": "求 x²-1 的零点", "my_answer": "x=1", "correct_answer": "x=±1",
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mistake"] is not None
    assert body["mistake"]["status"] == "pending"
    assert body["mistake"]["origin_ref"]["kind"] == "manual"
    assert body["mistake"]["origin_snapshot"]["answer"] == "x=1"
    assert body["mistake"]["origin_snapshot"]["graded"] is None
    assert body["mistake"]["cycle"] == 1


# ---------------------------------------------------------------------------
# 订正门禁
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("cause,fix", [("", "先换算单位"), ("看错单位", ""),
                                       ("   ", "   ")])
def test_blank_cause_or_fix_is_rejected(client, wrong_question, cause, fix):
    _, _, _, state = wrong_question
    response = correct(client, state.id, cause=cause, fix=fix)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_CORRECTION"


def test_too_long_text_is_rejected(client, wrong_question):
    _, _, _, state = wrong_question
    response = correct(client, state.id, cause="错" * 2001)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_CORRECTION"


def test_correction_sets_corrected_without_new_evidence(client, db_session, wrong_question):
    point, quiz, question, state = wrong_question
    before = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.knowledge_point_id == point.id))
    db_session.refresh(point)
    stage_before = point.understanding_status
    response = correct(client, state.id)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mistake"]["status"] == "corrected"
    assert body["mistake"]["cause"] == "看错了单位"
    assert body["mistake"]["fix"] == "先换算单位再代入"
    assert body["mistake"]["version"] == 2
    assert body["transition_id"]
    redo_at = body["mistake"]["redo_at"]
    corrected_at = body["mistake"]["corrected_at"]
    assert redo_at and corrected_at
    from datetime import datetime
    delta = datetime.fromisoformat(redo_at) - datetime.fromisoformat(corrected_at)
    assert delta == timedelta(hours=24)
    after = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.knowledge_point_id == point.id))
    assert after == before  # 订正不写正确证据、不升掌握度
    db_session.refresh(point)
    assert point.understanding_status == stage_before
    detail = client.get(f"/api/mistakes/{state.id}").json()
    assert [row["to"] for row in detail["transitions"]] == ["corrected"]
    assert detail["transitions"][0]["from"] == "pending"


def test_version_conflict_and_missing_version(client, wrong_question):
    _, _, _, state = wrong_question
    assert correct(client, state.id, version=0).status_code == 409
    assert correct(client, state.id, version=0).json()["detail"]["code"] == "VERSION_CONFLICT"
    assert correct(client, state.id, version=1).status_code == 200
    again = correct(client, state.id, version=1, key="k2")
    assert again.status_code == 409  # 版本冲突（不同幂等键）
    assert again.json()["detail"]["code"] == "VERSION_CONFLICT"


def test_same_idempotency_key_is_stable(client, wrong_question):
    _, _, _, state = wrong_question
    first = correct(client, state.id, version=1, key="same")
    assert first.status_code == 200
    version = first.json()["mistake"]["version"]
    replay = correct(client, state.id, version=1, key="same")
    assert replay.status_code == 200
    assert replay.json()["transition_id"] == first.json()["transition_id"]
    assert replay.json()["mistake"]["version"] == version
    conflict = correct(client, state.id, cause="另一个错因", version=1, key="same")
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_recorrection_resets_redo_window_and_requires_version(client, db_session, wrong_question):
    _, _, _, state = wrong_question
    first = correct(client, state.id, version=1, key="first")
    assert first.status_code == 200
    state = state_of(db_session, state.question_id)
    old_redo_at = first.json()["mistake"]["redo_at"]
    second = correct(client, state.id, version=2, cause="新错因", fix="新订正方法", key="second")
    assert second.status_code == 200, second.text
    body = second.json()
    assert body["mistake"]["version"] == 3
    assert body["mistake"]["cause"] == "新错因"
    assert body["mistake"]["redo_at"] >= old_redo_at
    detail = client.get(f"/api/mistakes/{state.id}").json()
    assert [row["to"] for row in detail["transitions"]] == ["corrected", "corrected"]
    stale = correct(client, state.id, version=2, key="stale")
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "VERSION_CONFLICT"


def test_conflict_rolls_back_without_events(client, db_session, wrong_question):
    point, _, question, state = wrong_question
    before = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.knowledge_point_id == point.id))
    response = correct(client, state.id, version=99, key="wrong-version")
    assert response.status_code == 409
    db_session.expire_all()
    state = state_of(db_session, question.id)
    assert state.status == "pending" and state.version == 1
    assert state.cause is None and state.fix is None
    detail = client.get(f"/api/mistakes/{state.id}").json()
    assert detail["transitions"] == []
    after = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.knowledge_point_id == point.id))
    assert after == before


# ---------------------------------------------------------------------------
# 复做核验门禁
# ---------------------------------------------------------------------------

def test_redo_before_24h_is_too_early(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    assert correct(client, state.id, version=1).status_code == 200
    right = submit(client, quiz.id, question.id, "true")
    response = verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=2)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "TOO_EARLY"


def test_attempt_before_correction_is_stale(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    right = submit(client, quiz.id, question.id, "true")  # 订正之前的作答
    assert correct(client, state.id, version=1).status_code == 200
    state = state_of(db_session, question.id)
    shift(db_session, state, corrected_days=0)  # 订正时间晚于这次作答
    response = verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=2)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "STALE_ATTEMPT"


def test_ungraded_attempt_cannot_certify(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    assert correct(client, state.id, version=1).status_code == 200
    state = state_of(db_session, question.id)
    shift(db_session, state, corrected_days=3, redo_days=2)
    question.type = "short_answer"
    db_session.commit()
    pending = submit(client, quiz.id, question.id, "随便写点")
    assert pending["pending_count"] == 1
    response = verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": pending["attempt_id"], "question_key": question.id,
    }, version=2)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "UNGRADED"


@pytest.mark.parametrize("flag", ["used_hint", "used_answer"])
def test_assisted_attempt_cannot_certify(client, db_session, wrong_question, flag):
    _, quiz, question, state = wrong_question
    assert correct(client, state.id, version=1).status_code == 200
    state = state_of(db_session, question.id)
    shift(db_session, state, corrected_days=3, redo_days=2)
    right = submit(client, quiz.id, question.id, "true", **{flag: True})
    response = verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=2)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verified"] is False
    assert body["rejection_reason"]
    assert body["evidence_ids"] == []
    assert body["mistake"]["status"] == "corrected"


def test_wrong_attempt_keeps_corrected(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    assert correct(client, state.id, version=1).status_code == 200
    state = state_of(db_session, question.id)
    shift(db_session, state, corrected_days=3, redo_days=2)
    wrong = submit(client, quiz.id, question.id, "false")
    response = verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": wrong["attempt_id"], "question_key": question.id,
    }, version=2)
    assert response.status_code == 200
    assert response.json()["verified"] is False
    assert response.json()["mistake"]["status"] == "corrected"


def test_attempt_before_latest_wrong_is_stale(client, db_session, wrong_question):
    """本轮订正后若又答错，只能用那次错答之后的新独立正确作答认证。"""
    _, quiz, question, state = wrong_question
    assert correct(client, state.id, version=1).status_code == 200
    state = state_of(db_session, question.id)
    shift(db_session, state, corrected_days=3, redo_days=2)
    right = submit(client, quiz.id, question.id, "true")
    later_wrong = submit(client, quiz.id, question.id, "false")
    db_session.expire_all()
    state = state_of(db_session, question.id)
    assert state.status == "corrected"
    assert state.last_wrong_ref["id"] == later_wrong["attempt_id"]
    response = verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=2, key="older")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "STALE_ATTEMPT"


def test_new_independent_attempt_passes_and_reuses_evidence(client, db_session, wrong_question):
    point, quiz, question, state = wrong_question
    assert correct(client, state.id, version=1).status_code == 200
    state = state_of(db_session, question.id)
    shift(db_session, state, corrected_days=3, redo_days=2)
    right = submit(client, quiz.id, question.id, "true")
    response = verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=2)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verified"] is True
    assert body["rejection_reason"] is None
    assert body["mistake"]["status"] == "redo_passed"
    assert body["mistake"]["redone_at"]
    assert body["evidence_ids"]
    # 同一原始作答只保留一份证据（复用 B1 的 quiz:{attempt}:{question} 键），
    # 不因复做另复制 quiz 证据：该点一共只有「错一次 + 对一次」两条。
    rows = list(db_session.scalars(select(KnowledgeEvidence).where(
        KnowledgeEvidence.knowledge_point_id == point.id,
        KnowledgeEvidence.dedupe_key == f"quiz:{right['attempt_id']}:{question.id}")))
    assert len(rows) == 1
    assert rows[0].id in body["evidence_ids"]
    assert rows[0].source == "quiz" and rows[0].independent is True
    total = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.knowledge_point_id == point.id))
    assert total == 2
    copied = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.dedupe_key.like("quiz_attempt:%")))
    assert copied == 0
    detail = client.get(f"/api/mistakes/{state.id}").json()
    assert [row["to"] for row in detail["transitions"]] == ["corrected", "redo_passed"]
    assert detail["transitions"][-1]["to"] == "redo_passed"


def test_replay_of_same_verification_is_idempotent(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    assert correct(client, state.id, version=1).status_code == 200
    state = state_of(db_session, question.id)
    shift(db_session, state, corrected_days=3, redo_days=2)
    right = submit(client, quiz.id, question.id, "true")
    ref = {"kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id}
    first = verify(client, state.id, ref=ref, version=2, key="same")
    assert first.status_code == 200 and first.json()["verified"] is True
    replay = verify(client, state.id, ref=ref, version=2, key="same")
    assert replay.status_code == 200
    assert replay.json()["evidence_ids"] == first.json()["evidence_ids"]
    # 重放不重复写证据
    rows = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.dedupe_key == f"quiz:{right['attempt_id']}:{question.id}"))
    assert rows == 1


def test_second_redo_verification_is_invalid_transition(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    assert correct(client, state.id, version=1).status_code == 200
    state = state_of(db_session, question.id)
    shift(db_session, state, corrected_days=3, redo_days=2)
    right = submit(client, quiz.id, question.id, "true")
    assert verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=2).status_code == 200
    response = verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=3, key="other")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "INVALID_TRANSITION"


def test_unknown_or_foreign_attempt_ref_is_rejected(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    assert correct(client, state.id, version=1).status_code == 200
    state = state_of(db_session, question.id)
    shift(db_session, state, corrected_days=3, redo_days=2)
    response = verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": "missing", "question_key": question.id,
    }, version=2)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INVALID_REF"
    manual = verify(client, state.id, ref={"kind": "manual", "id": question.id}, version=2)
    assert manual.status_code == 422


def test_review_history_attempt_can_certify_and_reuses_evidence(
        client, db_session, wrong_question):
    point, quiz, question, state = wrong_question
    assert correct(client, state.id, version=1).status_code == 200
    state = state_of(db_session, question.id)
    shift(db_session, state, corrected_days=3, redo_days=2)
    item = review_item_of(db_session, question.id)
    before = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.knowledge_point_id == point.id))
    attempt = client.post(f"/api/review/items/{item.id}/attempt", json={"answer": "true"})
    assert attempt.status_code == 200, attempt.text
    history = db_session.scalar(select(ReviewHistory).where(
        ReviewHistory.review_item_id == item.id))
    assert history is not None and history.correct is True
    after_submit = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.knowledge_point_id == point.id))
    assert after_submit == before + 1
    response = verify(client, state.id, ref={
        "kind": "review_history", "id": history.id, "question_key": question.id,
    }, version=2)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verified"] is True
    assert body["mistake"]["status"] == "redo_passed"
    assert body["evidence_ids"]
    # 复用同一份 review:{history} 证据，不另复制一份
    rows = list(db_session.scalars(select(KnowledgeEvidence).where(
        KnowledgeEvidence.dedupe_key == f"review:{history.id}")))
    assert len(rows) == 1 and rows[0].id in body["evidence_ids"]
    total = db_session.scalar(select(func.count()).select_from(KnowledgeEvidence).where(
        KnowledgeEvidence.knowledge_point_id == point.id))
    assert total == after_submit


def test_review_history_with_hint_cannot_certify(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    assert correct(client, state.id, version=1).status_code == 200
    state = state_of(db_session, question.id)
    shift(db_session, state, corrected_days=3, redo_days=2)
    item = review_item_of(db_session, question.id)
    attempt = client.post(f"/api/review/items/{item.id}/attempt",
                          json={"answer": "true", "used_hint": True})
    assert attempt.status_code == 200, attempt.text
    history = db_session.scalar(select(ReviewHistory).where(
        ReviewHistory.review_item_id == item.id))
    response = verify(client, state.id, ref={
        "kind": "review_history", "id": history.id, "question_key": question.id,
    }, version=2)
    assert response.status_code == 200
    assert response.json()["verified"] is False
    assert response.json()["mistake"]["status"] == "corrected"


def test_origin_snapshot_keeps_the_first_wrong_answer(client, db_session, wrong_question):
    point, quiz, question, state = wrong_question
    first_ref = state.origin_ref
    item = review_item_of(db_session, question.id)
    attempt = client.post(f"/api/review/items/{item.id}/attempt", json={"answer": "错误"})
    assert attempt.status_code == 200, attempt.text
    db_session.expire_all()
    state = state_of(db_session, question.id)
    assert state.status == "pending"
    assert state.origin_ref == first_ref
    assert state.origin_snapshot["answer"] == "false"  # 第一次错答快照不被覆盖
    assert state.last_wrong_ref["kind"] == "review_history"
    assert state.last_wrong_ref["id"] != first_ref["id"]


def test_block_attempt_kind_can_certify_redo(client, db_session):
    """T41 块题优先用 block_attempt 引用；证据同样复用 B1 的 block:{attempt} 键。"""
    subject = Subject(user_id="local", name="数学")
    db_session.add(subject)
    db_session.flush()
    point = KnowledgePoint(user_id="local", name="极限", subject_id=subject.id,
                           understanding_status="能跟做")
    course = Course(user_id="local", subject_id=subject.id, title="微积分")
    db_session.add_all([point, course])
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, title="极限", order_index=0,
                          status="in_progress")
    db_session.add(lesson)
    db_session.flush()
    block = LectureBlock(
        course_id=course.id, lesson_id=lesson.id, order_index=0, title="极限讲义",
        content_md="正文", status="ready", source_doc_ids=[],
        questions=[{"id": "bq1", "stem": "极限存在则唯一", "type": "true_false",
                    "answer": "true", "difficulty": "easy",
                    "knowledge_point_id": point.id}],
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
    assert correct(client, state.id, version=1).status_code == 200
    state = db_session.scalar(select(MistakeState).where(MistakeState.block_id == block.id))
    shift(db_session, state, corrected_days=3, redo_days=2)

    right = client.post(f"/api/learning/blocks/{block.id}/submit", json={
        "answer": "true", "question_id": "bq1", "idempotency_key": "right-1"})
    assert right.status_code == 200, right.text
    assert right.json()["correct"] is True
    attempt_id = right.json()["attempt_id"]
    response = verify(client, state.id, ref={
        "kind": "block_attempt", "id": attempt_id, "question_key": "bq1",
    }, version=2)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verified"] is True and body["mistake"]["status"] == "redo_passed", body
    rows = list(db_session.scalars(select(KnowledgeEvidence).where(
        KnowledgeEvidence.dedupe_key == f"block:{attempt_id}")))
    assert len(rows) == 1 and rows[0].id in body["evidence_ids"]
    assert db_session.get(BlockAttempt, attempt_id) is not None


# ---------------------------------------------------------------------------
# 再错与新轮
# ---------------------------------------------------------------------------

def test_new_wrong_answer_opens_next_cycle(client, db_session, wrong_question):
    point, quiz, question, state = wrong_question
    assert correct(client, state.id, version=1).status_code == 200
    state = state_of(db_session, question.id)
    shift(db_session, state, corrected_days=3, redo_days=2)
    right = submit(client, quiz.id, question.id, "true")
    assert verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=2).status_code == 200

    submit(client, quiz.id, question.id, "false")
    db_session.expire_all()
    state = state_of(db_session, question.id)
    assert state.status == "pending"
    assert state.cycle == 2
    assert state.cause is None and state.fix is None
    assert state.corrected_at is None and state.redo_at is None
    assert state.redone_at is None and state.redo_evidence_id is None
    detail = client.get(f"/api/mistakes/{state.id}").json()
    assert detail["transitions"][-1]["to"] == "pending"
    assert detail["transitions"][0]["cause"] == "看错了单位"  # 旧订正留在审计里
    # 旧证据不能认证新轮
    response = verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=state.version, key="new-round")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "INVALID_TRANSITION"


def test_correction_after_passing_requires_new_cycle(client, db_session, wrong_question):
    _, quiz, question, state = wrong_question
    assert correct(client, state.id, version=1).status_code == 200
    state = state_of(db_session, question.id)
    shift(db_session, state, corrected_days=3, redo_days=2)
    right = submit(client, quiz.id, question.id, "true")
    assert verify(client, state.id, ref={
        "kind": "quiz_attempt", "id": right["attempt_id"], "question_key": question.id,
    }, version=2).status_code == 200
    response = correct(client, state.id, version=3, key="after-pass")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "INVALID_TRANSITION"


# ---------------------------------------------------------------------------
# 隔离
# ---------------------------------------------------------------------------

def test_other_user_cannot_read_or_change(client, db_session, wrong_question, monkeypatch):
    _, _, _, state = wrong_question
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get(f"/api/mistakes/{state.id}").status_code == 404
    assert mistake_list(client)["total"] == 0
    response = correct(client, state.id, version=1)
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "NOT_FOUND"
