from datetime import timedelta

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models import Chunk, Course, CourseLesson, Document, KnowledgeEvidence, KnowledgePoint
from app.models import KnowledgePointQuestion, Question, Quiz, QuizAttempt, ReviewItem, now
from app.models.curation_models import CurationRetiredChunk


def course(db, uid="local", title="微积分试点"):
    row = Course(user_id=uid, title=title)
    db.add(row)
    db.commit()
    return row


def bank(db, row, kind, *, matching_quote=True):
    doc = Document(user_id=row.user_id, title="教材", source_type="text", status="ready")
    quiz = Quiz(user_id=row.user_id, title="切线斜率练习", activity_kind="formative")
    point = KnowledgePoint(user_id=row.user_id, name="切线斜率")
    db.add_all([doc, quiz, point])
    db.flush()
    row.source_document_ids = [*(row.source_document_ids or []), doc.id]
    sign = kind == "slope_sign"
    stem = ("函数 $f(x)=x^2$ 在 $x=-4$ 处的切线斜率的符号是什么？" if sign else
            "函数 $f(x)=x^2$ 在 $x=4$ 处的切线斜率是多少？")
    texts = ["零", "负", "正"] if sign else ["4", "8", "16"]
    question = Question(user_id=row.user_id, quiz_id=quiz.id, ordinal=1, type="single_choice",
                        stem=stem, options=[{"key": key, "text": text, "private": "PRIVATE"}
                                            for key, text in zip("ABC", texts)], answer="B",
                        explanation="PRIVATE_EXPLANATION", kp_analysis="PRIVATE_RUBRIC",
                        source_document_id=doc.id, source_quote=stem)
    lesson = CourseLesson(course_id=row.id, user_id=row.user_id, title="导数", quiz_id=quiz.id)
    chunk = Chunk(user_id=row.user_id, document_id=doc.id, ordinal=1,
                  text=stem if matching_quote else "另一道题", locator="p.4")
    db.add_all([lesson, chunk, question])
    db.flush()
    db.add(KnowledgePointQuestion(question_id=question.id, knowledge_point_id=point.id))
    db.commit()
    return question, chunk


def endpoint(row, action):
    return f"/api/courses/{row.id}/slope-transfer/{action}"


def start(client, row, kind):
    response = client.post(endpoint(row, "start"), json={"kind": kind})
    assert response.status_code == 200, response.text
    assert "PRIVATE" not in response.text and "source_quote" not in response.text
    return response.json()


@pytest.mark.parametrize("kind", ["slope_sign", "slope_value"])
def test_real_bound_transfer_only_counts_a_committed_answer(client, db_session, kind):
    row = course(db_session)
    question, chunk = bank(db_session, row, kind)
    data = start(client, row, kind)
    assert data["kind"] == kind and data["evidence_eligible"] is True
    assert data["prediction"]["stem"] != data["question"]["stem"] == question.stem
    assert data["board"] == {
        "id": "calculus_tangent", "function": "square", "initial_x": 1 if kind == "slope_sign" else -1,
        "min_x": -2, "max_x": 2, "step": 0.05,
    }
    assert start(client, row, kind) == data
    path = endpoint(row, "attempt")
    payload = {"transfer_token": data["transfer_token"], "answer": "B"}
    for extra in ({"correct": True}, {"prediction": "B"}, {"canvas_outcome": {"independent": True}}):
        assert client.post(path, json={**payload, **extra}).status_code == 422
    assert client.post(path, json={**payload, "answer": "Z"}).status_code == 422
    assert db_session.scalars(select(KnowledgeEvidence)).all() == []
    result = client.post(path, json=payload)
    assert result.status_code == 200, result.text
    assert result.json() == {"correct": True, "evidence_recorded": True,
                             "source_document_id": question.source_document_id, "source_locator": chunk.locator}
    assert client.post(path, json=payload).json() == result.json()
    assert client.post(path, json={**payload, "answer": "A"}).status_code == 409
    evidence = db_session.scalars(select(KnowledgeEvidence)).one()
    assert evidence.source == "variant" and evidence.independent and evidence.question_id == question.id
    assert evidence.detail["origin_id"] == data["transfer_token"]


@pytest.mark.parametrize("blocker", ["missing", "retired", "guess", "hint", "answer", "exposed"])
def test_transfer_without_independence_or_live_source_stays_practice(client, db_session, blocker):
    row = course(db_session)
    question, chunk = bank(db_session, row, "slope_value", matching_quote=blocker != "missing")
    data = start(client, row, "slope_value")
    assert data["evidence_eligible"] is (blocker != "missing")
    if blocker == "retired":
        db_session.add(CurationRetiredChunk(chunk_id=chunk.id))
    elif blocker == "exposed":
        db_session.add(ReviewItem(user_id=row.user_id, question_id=question.id, due_at=now()))
    db_session.commit()
    assistance = {"guess": {"self_reported_guess": True}, "hint": {"used_hint": True},
                  "answer": {"used_answer": True}}
    result = client.post(endpoint(row, "attempt"), json={
        "transfer_token": data["transfer_token"], "answer": "B", **assistance.get(blocker, {}),
    })
    assert result.status_code == 200, result.text
    assert result.json()["correct"] and result.json()["evidence_recorded"] is False
    if blocker in {"missing", "retired"}:
        assert result.json()["source_document_id"] is result.json()["source_locator"] is None
    assert db_session.scalars(select(KnowledgeEvidence)).all() == []


def test_transfer_binding_course_exam_and_account_isolation(client, db_session, monkeypatch):
    row = course(db_session)
    later = course(db_session, title="微积分 2")
    other = course(db_session, uid="other")
    question, _ = bank(db_session, row, "slope_sign")
    data = start(client, row, "slope_sign")
    payload = {"answer": "B", "transfer_token": data["transfer_token"]}
    assert client.post(endpoint(later, "start"), json={"kind": "slope_sign"}).status_code == 404
    assert client.post(endpoint(other, "attempt"), json=payload).status_code == 404
    with monkeypatch.context() as patch:
        patch.setattr(get_settings(), "default_user_id", "other")
        assert client.post(endpoint(other, "attempt"), json=payload).status_code == 404
    exam = Quiz(user_id="local", title="考试", activity_kind="summative")
    db_session.add(exam)
    db_session.flush()
    active = QuizAttempt(user_id="local", quiz_id=exam.id, contract_version=1, activity_kind="summative",
                         status="in_progress", mode="strict", deadline_at=now() + timedelta(hours=1))
    db_session.add(active)
    db_session.commit()
    for route, body in [("start", {"kind": "slope_sign"}), ("attempt", payload)]:
        response = client.post(endpoint(row, route), json=body)
        assert response.status_code == 409 and response.json()["detail"]["code"] == "EXAM_ACTIVE"
    active.status = "submitted"
    question.answer = "C"
    db_session.commit()
    response = client.post(endpoint(row, "attempt"), json=payload)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "SOURCE_CHANGED"
    fallback = start(client, row, "slope_sign")
    assert not fallback["evidence_eligible"]
    response = client.post(endpoint(row, "attempt"), json={"answer": "C", "transfer_token": fallback["transfer_token"]})
    assert response.status_code == 200 and response.json()["correct"]
    assert not response.json()["evidence_recorded"]
    assert db_session.scalars(select(KnowledgeEvidence)).all() == []
