"""B1 acceptance: independent evidence, replay, real provenance and legacy schema."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text

from app import db
from app.models import (Base, BlockAttempt, Course, CourseLesson, KnowledgeEvidence, KnowledgePoint,
    LearningEvent, LectureBlock, Question, Quiz, QuizAttempt, ReviewHistory, ReviewItem,
    SessionTurn, Subject, TeachingSession, now)
from app.services.knowledge.knowledge import link_question, merge_points
from app.services.knowledge.knowledge_evidence import (
    add_evidence, backfill_point, calculate_understanding, evidence_for_points, recompute_all,
    recompute_understanding, record_question_evidence,
)


@pytest.fixture
def setup_point(db_session):
    point = KnowledgePoint(name="B1知识点")
    quiz = Quiz(title="B1测验", document_ids=[])
    db_session.add_all([point, quiz])
    db_session.flush()
    question = Question(quiz_id=quiz.id, ordinal=1, type="true_false", stem="独立判断", answer="true")
    db_session.add(question)
    db_session.flush()
    link_question(point, question.id)
    db_session.commit()
    return point, quiz, question


def add(db_session, point, index, *, source="quiz", hours=0, independent=True, correct=True, **kwargs):
    return add_evidence(db_session, point, source=source, dedupe_key="test:" + str(index),
        created_at=datetime(2026, 1, 1) + timedelta(hours=hours), independent=independent,
        correct=correct, **kwargs)


@pytest.mark.parametrize("count,hours,explained,status", [
    (0, 0, False, "没接触过"), (1, 0, False, "能独立做"),
    (2, 23.999, False, "能独立做"), (2, 24, False, "熟练稳定"),
    (3, 24, False, "熟练稳定"), (3, 24, True, "能讲明白"),
    (3, 23, True, "能独立做"),
])
def test_gates_and_spaced_boundary(db_session, setup_point, count, hours, explained, status):
    point, _, _ = setup_point
    for i in range(count):
        add(db_session, point, i, hours=hours * i / max(count - 1, 1))
    if explained:
        point.explained_at = now()
    result = recompute_understanding(db_session, point)
    assert result["understanding_status"] == status
    assert result["independent_correct_count"] == count


@pytest.mark.parametrize("source", ["self", "lesson", "review", "variant", "explain", "correction"])
def test_auxiliary_never_opens_independent_gate(db_session, setup_point, source):
    point, _, _ = setup_point
    for i in range(3):
        add(db_session, point, i, source=source, hours=24 * i)
    point.explained_at = now()
    result = recompute_understanding(db_session, point)
    assert result["independent_correct_count"] == 0
    assert result["understanding_status"] in {"见过", "能跟做"}


@pytest.mark.parametrize("independent,hint,answer,correct", [
    (None, False, False, True), (False, False, False, True), (True, True, False, True),
    (True, False, True, True), (True, False, False, False), (True, False, False, None),
])
def test_unknown_help_and_wrong_never_certify(db_session, setup_point, independent, hint, answer, correct):
    point, _, _ = setup_point
    add(db_session, point, 0, independent=independent, used_hint=hint, used_answer=answer, correct=correct)
    result = recompute_understanding(db_session, point)
    assert result["independent_correct_count"] == 0
    if independent is None or correct is None:
        assert result["calibrated"] is False


def test_photo_opens_gate_and_dedupe_is_per_user_and_point(db_session, setup_point):
    point, _, _ = setup_point
    add(db_session, point, 0, source="photo")
    add(db_session, point, 0, source="photo")
    assert recompute_understanding(db_session, point)["evidence_count"] == 1
    assert point.understanding_status == "能独立做"


def test_requested_transition_replay_and_interleaving(client, db_session, setup_point):
    point, _, _ = setup_point
    for i in range(3):
        add(db_session, point, i, hours=24 * i)
    point.explained_at = now()
    db_session.commit()
    path = f"/api/knowledge-points/{point.id}/recompute"
    first = client.post(path, json={"requested_status": "能讲明白"})
    assert first.status_code == 200, first.text
    assert first.json()["understanding_status"] == "见过"
    assert "跳档" in first.json()["status_reason"]
    db_session.refresh(point)
    snapshot = point.version, point.updated_at
    ids = [r.id for r in evidence_for_points(db_session, [point])]
    for _ in range(3):
        assert client.post(path, json={"requested_status": "能讲明白"}).json() == first.json()
    db_session.refresh(point)
    assert (point.version, point.updated_at) == snapshot
    assert [r.id for r in evidence_for_points(db_session, [point])] == ids
    second = client.post(path, json={"requested_status": "能独立做"})
    assert second.status_code == 200 and second.json()["understanding_status"] == "能跟做"
    assert client.post(path, json={"requested_status": "能讲明白"}).status_code == 200
    # Pure replay derives complete evidence once, then stays fixed.
    pure = client.post(path).json()
    assert pure["understanding_status"] == "能讲明白"
    assert client.post(path).json() == pure
    assert pure["evidence_count"] == 3


def test_no_evidence_legacy_counts_stay_uncalibrated_with_auxiliary(client, db_session, setup_point):
    point, _, _ = setup_point
    point.wrong_count = 3
    point.legacy_understanding_status = "基本掌握"
    add(db_session, point, 1, source="self", independent=False)
    db_session.commit()
    result = client.post(f"/api/knowledge-points/{point.id}/recompute", json={"requested_status": "能独立做"}).json()
    assert result["understanding_status"] == "见过" and not result["calibrated"]
    assert "证据门禁" in result["status_reason"] and "待校准" in result["status_reason"]


def test_explain_validation_auxiliary_and_idempotence(client, db_session, setup_point):
    point, _, _ = setup_point
    body = dict(method="先分析条件再分步计算", reason="因为需要遵守公式适用条件",
                boundary="只适用于给定条件满足的情况", example="例如换一组数值仍采用这个方法")
    path = f"/api/knowledge-points/{point.id}/explain"
    assert client.post(path, json={**body, "reason": " " * 20}).status_code == 422
    assert client.post(path, json={**body, "method": "太短"}).status_code == 422
    assert client.post(path, json={**body, "example": "长" * 2001}).status_code == 422
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    first = response.json()
    assert first["understanding_status"] == "见过" and first["evidence_count"] == 1
    assert first["explained_at"].endswith("+00:00")
    assert first["explained_at"] == client.get(f"/api/knowledge-points/{point.id}").json()["explained_at"]
    db_session.refresh(point)
    version = point.version
    assert client.post(path, json=body).json() == first
    db_session.refresh(point)
    assert point.version == version
    rows = client.get(f"/api/knowledge-points/{point.id}/evidence").json()
    assert rows[0]["source"] == "explain" and rows[0]["independent"] is False
    assert rows[0]["detail"]["semantic_verification"] == "pending"
    assert client.get("/api/knowledge-points", params={"status": "见过"}).json()[0]["evidence_count"] == 1


def test_quiz_history_mirror_dedup_and_independence_unknown(client, db_session, setup_point):
    point, quiz, question = setup_point
    attempt = QuizAttempt(quiz_id=quiz.id, score=100, answers={question.id: "true"},
        results=[{"question_id": question.id, "correct": True}])
    db_session.add(attempt)
    db_session.flush()
    db_session.add(LearningEvent(kind="practice", question_id=question.id, correct=True,
        detail={"source": "quiz", "attempt_id": attempt.id, "answer": "true"}))
    db_session.commit()
    result = client.post(f"/api/knowledge-points/{point.id}/recompute").json()
    assert result["evidence_count"] == 1 and result["calibrated"] is False
    assert result["understanding_status"] == "能跟做"
    rows = client.get(f"/api/knowledge-points/{point.id}/evidence").json()
    assert rows[0]["dedupe_key"] == f"quiz:{attempt.id}:{question.id}"
    assert rows[0]["detail"]["answer"] == "true"
    assert rows[0]["independent"] is None and rows[0]["question_summary"] == question.stem
    assert client.post(f"/api/knowledge-points/{point.id}/recompute").json() == result


def test_review_schedule_is_auxiliary_and_history_does_not_infer_help(db_session, setup_point):
    point, _, question = setup_point
    item = ReviewItem(question_id=question.id, due_at=now())
    db_session.add(item)
    db_session.flush()
    first = recompute_understanding(db_session, point)
    assert first["understanding_status"] == "见过" and first["calibrated"] is False
    db_session.add(ReviewHistory(review_item_id=item.id, answer="true", correct=True,
        interval_days=1, due_at=now(), status="learning"))
    db_session.flush()
    result = recompute_understanding(db_session, point)
    assert result["independent_correct_count"] == 0 and result["calibrated"] is False
    assert all(row.source == "review" for row in evidence_for_points(db_session, [point]))


def make_session(db_session, point):
    subject = Subject(name="B1学科")
    db_session.add(subject)
    db_session.flush()
    course = Course(title="B1课程", subject_id=subject.id)
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(course_id=course.id, title="课时")
    db_session.add(lesson)
    db_session.flush()
    block = LectureBlock(course_id=course.id, lesson_id=lesson.id, questions=[
        {"id": "block-q", "knowledge_point_id": point.id}])
    db_session.add(block)
    db_session.flush()
    session = TeachingSession(subject_id=subject.id, block_id=block.id, goal="学习",
        rubric={"questions": {"practice:0": {"prompt": "说明推导过程", "knowledge_point_id": point.id}}})
    db_session.add(session)
    db_session.flush()
    return block, session


def test_block_event_pair_and_session_existence_are_not_quiz(db_session, setup_point):
    point, _, _ = setup_point
    block, session = make_session(db_session, point)
    attempt = BlockAttempt(block_id=block.id, question_id="block-q", answer="回答", correct=True)
    db_session.add(attempt)
    db_session.flush()
    db_session.add(LearningEvent(kind="practice", block_id=block.id, question_id="block-q", correct=True,
        detail={"attempt_id": attempt.id, "used_hint": False, "graded": True, "answer": "回答"}))
    db_session.flush()
    result = recompute_understanding(db_session, point)
    assert result["evidence_count"] == 2 and result["independent_correct_count"] == 0
    assert result["calibrated"] is False
    assert {r.source for r in evidence_for_points(db_session, [point])} == {"lesson"}
    db_session.add_all([
        SessionTurn(session_id=session.id, idx=1, role="system", kind="reveal", payload={"question_id": "practice:0"}),
        SessionTurn(session_id=session.id, idx=2, role="student", kind="practice",
            payload={"question_id": "practice:0", "answer": "回答", "hint_level_used": 0, "verdict": "independent"}),
    ])
    db_session.flush()
    result = recompute_understanding(db_session, point)
    rows = evidence_for_points(db_session, [point])
    assert result["evidence_count"] == 2
    student = next(r for r in rows if r.dedupe_key.startswith("session-turn:"))
    assert student.used_answer is True and student.independent is False
    snapshot = [(r.id, r.dedupe_key) for r in rows]
    assert recompute_understanding(db_session, point) == result
    assert [(r.id, r.dedupe_key) for r in evidence_for_points(db_session, [point])] == snapshot


def test_recompute_batch_user_isolation_and_unlinked_history(client, db_session, setup_point):
    point, _, _ = setup_point
    foreign = KnowledgePoint(user_id="other", name="外部用户")
    db_session.add(foreign)
    db_session.flush()
    add(db_session, foreign, 0)
    db_session.commit()
    first = client.post("/api/knowledge-points/recompute")
    assert first.status_code == 200, first.text
    assert first.json()["points"] == 1
    assert first.json()["results"][0]["knowledge_point_id"] == point.id
    second = client.post("/api/knowledge-points/recompute").json()
    assert second["inserted_evidence"] == 0 and second["results"] == first.json()["results"]
    assert client.post(f"/api/knowledge-points/{foreign.id}/explain", json={
        key: "完整说明这个方法的适用条件" for key in ("method", "reason", "boundary", "example")}).status_code == 404


@pytest.mark.parametrize("origin", ["missing", "foreign"])
def test_event_cannot_forge_quiz_provenance(db_session, setup_point, origin):
    point, quiz, question = setup_point
    attempt_id = "no-such-attempt"
    if origin == "foreign":
        attempt = QuizAttempt(user_id="other", quiz_id=quiz.id, score=100,
            answers={question.id: "true"}, results=[{"question_id": question.id, "correct": True,
                "used_hint": False, "used_answer": False}])
        db_session.add(attempt)
        db_session.flush()
        attempt_id = attempt.id
    db_session.add(LearningEvent(kind="practice", knowledge_point_id=point.id, correct=True,
        question_id=question.id, detail={"source": "quiz", "quiz_attempt_id": attempt_id,
            "used_hint": False, "used_answer": False}))
    db_session.flush()
    result = recompute_understanding(db_session, point)
    assert result["independent_correct_count"] == 0 and result["calibrated"] is False
    assert all(row.source == "lesson" for row in evidence_for_points(db_session, [point]))


def test_merge_dedup_preserves_legacy_and_group_evidence(client, db_session, setup_point):
    point, _, question = setup_point
    duplicate = KnowledgePoint(name=point.name, legacy_understanding_status="基本掌握", calibrated=False)
    db_session.add(duplicate)
    db_session.flush()
    link_question(duplicate, question.id)
    record_question_evidence(db_session, question, source="quiz", correct=True, dedupe_key="same-answer")
    db_session.commit()
    view = client.get(f"/api/knowledge-points/{point.id}").json()
    rows = client.get(f"/api/knowledge-points/{point.id}/evidence").json()
    assert view["evidence_count"] == len(rows) == 1
    merge_points(db_session, duplicate, point)
    db_session.commit()
    assert len(evidence_for_points(db_session, [point])) == 1
    assert point.legacy_understanding_status == "基本掌握"


def test_real_old_evidence_check_constraint_migration(tmp_path):
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'b1-old.db').as_posix()}")
    try:
        Base.metadata.create_all(engine)
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO knowledge_points (id,user_id,name,summary,detail,importance,mastery,understanding_status,wrong_count,review_count,review_correct,last_activity_at,updated_at,created_at,version,calibrated) VALUES ('old','local','old','','',3,50,'基本掌握',2,0,0,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,1,0)"))
            connection.exec_driver_sql("DROP TABLE knowledge_evidence")
            connection.exec_driver_sql("CREATE TABLE knowledge_evidence (id VARCHAR(36) PRIMARY KEY, user_id VARCHAR(100) NOT NULL, knowledge_point_id VARCHAR(36) NOT NULL REFERENCES knowledge_points(id), question_id VARCHAR(36) REFERENCES questions(id), correct BOOLEAN NOT NULL, used_hint BOOLEAN NOT NULL, used_answer BOOLEAN NOT NULL, duration_ms INTEGER, difficulty VARCHAR(20), source VARCHAR(20) CHECK (source IN ('quiz','review','correction','variant')), created_at DATETIME NOT NULL)")
            connection.exec_driver_sql("INSERT INTO knowledge_evidence VALUES ('legacy','local','old',NULL,1,0,0,NULL,NULL,'quiz','2026-01-01')")
            for col in ("legacy_understanding_status", "calibrated", "explained_at", "status_reason", "status_request_key"):
                connection.exec_driver_sql(f"ALTER TABLE knowledge_points DROP COLUMN {col}")
        db.migrate_b1_schema(engine)
        db.migrate_b1_schema(engine)
        from sqlalchemy.orm import Session
        with Session(engine) as session:
            point = session.get(KnowledgePoint, "old")
            row = session.get(KnowledgeEvidence, "legacy")
            assert point.legacy_understanding_status == "基本掌握"
            assert point.understanding_status == "没接触过" and not point.calibrated
            assert row.correct is True and row.independent is None and row.dedupe_key == "legacy:legacy"
            add_evidence(session, point, source="photo", dedupe_key="new", correct=None, independent=None)
            first = recompute_all(session, "local")
            session.commit()
            snapshot = point.version, point.updated_at
            second = recompute_all(session, "local")
            assert second["results"] == first["results"] and second["inserted_evidence"] == 0
            assert (point.version, point.updated_at) == snapshot
            assert not session.execute(text("PRAGMA foreign_key_check")).all()
    finally:
        engine.dispose()
