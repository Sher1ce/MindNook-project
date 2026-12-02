"""教域：临时 SQLite 上验证权威时间、并发、答案投影、证据和迁移。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json

import pytest
from sqlalchemy import func, inspect, select

from app import db
from app.config import get_settings
from app.exam_migration import ATTEMPT_COLUMNS, migrate_exam_schema
from app.models import KnowledgeEvidence, KnowledgePoint, KnowledgePointQuestion, Question, Quiz, QuizAttempt, ReviewItem
from app.services.teaching import exam_grading, exam_mode
from app.services.knowledge.knowledge_evidence import backfill_point


@pytest.fixture
def exam(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "exam_mode_enabled", True)
    clock = [datetime(2026, 11, 15, 1)]
    monkeypatch.setattr(exam_mode, "now", lambda: clock[0])
    with db.SessionLocal() as session:
        quiz = Quiz(title="考试", document_ids=[], activity_kind="summative")
        point = KnowledgePoint(name="测试点", subject_id=None)
        session.add_all([quiz, point])
        session.flush()
        questions = [Question(quiz_id=quiz.id, ordinal=i + 1, type=kind, stem=f"题目{i}",
                             options=[{"key": "A", "text": "甲"}, {"key": "B", "text": "乙"}] if kind == "single_choice" else [],
                             answer="A" if kind == "single_choice" else "true", explanation="秘密解析",
                             kp_analysis="内部笔记", source_quote="含答案原文", difficulty="medium")
                     for i, kind in enumerate(["single_choice", "true_false", "single_choice"])]
        session.add_all(questions)
        session.flush()
        for q in questions:
            session.add(KnowledgePointQuestion(knowledge_point_id=point.id, question_id=q.id))
        session.commit()
        return {"quiz": quiz.id, "questions": [q.id for q in questions], "point": point.id, "clock": clock}


def start(client, exam, **body):
    response = client.post(f"/api/quizzes/{exam['quiz']}/attempts/start", json=body or {"mode": "strict", "time_limit_seconds": 60})
    assert response.status_code == 200, response.text
    return response.json()


def path(exam, attempt):
    return f"/api/quizzes/{exam['quiz']}/attempts/{attempt['attempt_id']}"


def assert_hidden(value):
    forbidden = {"answer", "correct_answer", "explanation", "kp_analysis", "source_quote", "source_document_id",
                 "question_snapshot", "reference_answer", "reference_steps", "reference_citations", "point_ids"}
    if isinstance(value, dict):
        assert not (set(value) & forbidden), set(value) & forbidden
        for item in value.values():
            assert_hidden(item)
    elif isinstance(value, list):
        for item in value:
            assert_hidden(item)


def count_evidence():
    with db.SessionLocal() as session:
        return session.scalar(select(func.count()).select_from(KnowledgeEvidence))


def test_start_idempotent_deadline_and_restore(client, exam):
    attempt = start(client, exam)
    assert attempt["deadline_at"] == "2026-11-15T01:01:00+00:00"
    assert attempt["remaining_seconds"] == 60
    assert attempt["draft"] == {} and attempt["draft_revision"] == 0
    assert start(client, exam)["attempt_id"] == attempt["attempt_id"]
    exam["clock"][0] += timedelta(seconds=17)
    restored = client.get(f"/api/quizzes/{exam['quiz']}/attempts/current").json()
    assert restored["remaining_seconds"] == 43 and restored["started_at"] == attempt["started_at"]
    assert client.get("/api/quizzes/attempts/active").json()["attempt_id"] == attempt["attempt_id"]
    assert client.get("/api/quizzes").json()[0]["last_score"] is None
    with db.SessionLocal() as session:
        saved = session.get(QuizAttempt, attempt["attempt_id"])
        assert saved.submitted_at is None and saved.score is None


def test_estimate_actual_types_and_difficulty(client, exam):
    with db.SessionLocal() as session:
        for index, (kind, difficulty) in enumerate([("short_answer", "easy"), ("calculation", "hard"), ("short_answer", None)], 4):
            session.add(Question(quiz_id=exam["quiz"], ordinal=index, type=kind, difficulty=difficulty, stem="计算", answer="1"))
        session.commit()
    result = client.get(f"/api/quizzes/{exam['quiz']}/estimate").json()
    assert result["suggested_seconds"] == 3 * 90 + 240 + 540 + 360 + 600
    assert result["buffer_seconds"] == 600
    assert sum(r["count"] for r in result["basis"]) == 6
    assert any(r["note"] == "缺少难度，按 medium" for r in result["basis"])
    assert start(client, exam, mode="normal")["time_limit_seconds"] == result["suggested_seconds"]


def test_draft_cas_revision_and_replay(client, exam):
    attempt = start(client, exam)
    body = {"answers": [{"question_id": exam["questions"][0], "answer": "A"}], "draft_revision": 0}
    saved = client.patch(path(exam, attempt), json=body, headers={"Idempotency-Key": "draft1"})
    assert saved.status_code == 200 and saved.json()["draft_revision"] == 1
    assert client.patch(path(exam, attempt), json=body, headers={"Idempotency-Key": "draft1"}).json()["draft_revision"] == 1
    conflict = client.patch(path(exam, attempt), json=body)
    assert conflict.status_code == 409 and conflict.json()["detail"]["code"] == "DRAFT_CONFLICT"
    assert client.get(path(exam, attempt)).json()["draft"][exam["questions"][0]] == "A"


@pytest.mark.parametrize("offset,reason", [(-0.001, "manual"), (0, "timeout"), (0.001, "timeout")])
def test_deadline_boundary_late_payload_ignored(client, exam, offset, reason):
    attempt = start(client, exam)
    qid = exam["questions"][0]
    assert client.patch(path(exam, attempt), json={"answers": [{"question_id": qid, "answer": "A"}], "draft_revision": 0}).status_code == 200
    exam["clock"][0] += timedelta(seconds=60 + offset)
    result = client.post(path(exam, attempt) + "/submit", json={"answers": [{"question_id": qid, "answer": "B"}], "draft_revision": 1})
    assert result.status_code == 200, result.text
    data = result.json()
    assert data["submitted_mode"] == reason
    assert data["results"][0]["your_answer"] == ("B" if reason == "manual" else "A")
    assert data["late_payload_ignored"] == (reason == "timeout")
    assert data["timeout_unanswered"] == (2 if reason == "timeout" else 0)


@pytest.mark.parametrize("endpoint", ["current", "attempt", "quiz"])
def test_lazy_get_seals_without_model_then_reconcile(client, exam, monkeypatch, endpoint):
    attempt = start(client, exam)
    client.patch(path(exam, attempt), json={"answers": [{"question_id": exam["questions"][0], "answer": "A"}], "draft_revision": 0})
    exam["clock"][0] += timedelta(seconds=60)
    with monkeypatch.context() as patch:
        patch.setattr(exam_grading, "grade_question", lambda *a, **kw: pytest.fail("GET 不能判分"))
        url = (f"/api/quizzes/{exam['quiz']}/attempts/current" if endpoint == "current" else
               path(exam, attempt) if endpoint == "attempt" else f"/api/quizzes/{exam['quiz']}")
        result = client.get(url).json()
        if endpoint == "quiz":
            result = result["last_attempt"]
    assert result["status"] == "submitted" and result["submitted_mode"] == "timeout"
    assert result["timeout_unanswered"] == 2 and result["pending_count"] == 1
    assert result["submitted_at"] == attempt["deadline_at"]
    assert count_evidence() == 0
    assert client.patch(path(exam, attempt), json={"answers": [], "draft_revision": 1}).status_code == 409
    graded = client.post(path(exam, attempt) + "/reconcile", json={})
    assert graded.status_code == 200 and graded.json()["correct"] == 1
    assert graded.json()["message"] == "超时未答 2 题"


def test_early_submit_unanswered_evidence_and_replay(client, exam):
    attempt = start(client, exam)
    assert count_evidence() == 0
    result = client.post(path(exam, attempt) + "/submit", json={"answers": [
        {"question_id": exam["questions"][0], "answer": "A"},
        {"question_id": exam["questions"][1], "answer": "false"}], "draft_revision": 0})
    assert result.status_code == 200, result.text
    result = result.json()
    assert (result["correct"], result["incorrect"], result["unanswered"]) == (1, 1, 1)
    assert result["accuracy"] == 0.5 and result["score"] == 50
    assert result["submitted_mode"] == "manual" and result["timeout_unanswered"] == 0
    assert result["results"][2]["correct"] is None
    assert count_evidence() == 2
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(ReviewItem)) == 1
        backfill_point(session, session.get(KnowledgePoint, exam["point"]))
        session.commit()
        rows = session.scalars(select(KnowledgeEvidence)).all()
        assert len(rows) == 2 and all(r.independent is None for r in rows)
    retry = client.post(path(exam, attempt) + "/submit", json={"answers": [], "draft_revision": 999})
    assert retry.status_code == 200 and retry.json()["correct"] == 1
    assert count_evidence() == 2


@pytest.mark.parametrize("answers", [[], [{"answer": "  "}], [{"answer": "\n\t"}]])
def test_all_blank_score_null(client, exam, answers):
    attempt = start(client, exam)
    values = [{**a, "question_id": exam["questions"][0]} for a in answers]
    result = client.post(path(exam, attempt) + "/submit", json={"answers": values, "draft_revision": 0}).json()
    assert result["unanswered"] == 3 and result["graded_count"] == 0
    assert result["score"] is None and result["accuracy"] is None
    assert count_evidence() == 0


def test_public_projections_and_explicit_reveal(client, exam):
    assert_hidden(client.get(f"/api/quizzes/{exam['quiz']}").json())
    attempt = start(client, exam)
    assert_hidden(attempt)
    assert_hidden(client.get(f"/api/quizzes/{exam['quiz']}").json())
    assert client.get(path(exam, attempt) + "/answers").status_code == 409
    result = client.post(path(exam, attempt) + "/submit", json={"answers": [{"question_id": exam["questions"][0], "answer": "A"}], "draft_revision": 0}).json()
    assert_hidden(result)
    assert_hidden(client.get(f"/api/quizzes/{exam['quiz']}").json())
    with db.SessionLocal() as session:
        assert session.get(QuizAttempt, attempt["attempt_id"]).revealed_at is None
    revealed = client.get(path(exam, attempt) + "/answers")
    assert revealed.status_code == 200 and revealed.json()["revealed_at"]
    assert revealed.json()["results"][0]["correct_answer"] == "A" and "kp_analysis" not in revealed.text
    again = start(client, exam)
    assert client.get(path(exam, attempt) + "/answers").status_code == 409
    client.post(path(exam, again) + "/submit", json={"answers": [{"question_id": exam["questions"][0], "answer": "A"}], "draft_revision": 0})
    with db.SessionLocal() as session:
        evidence = session.scalar(select(KnowledgeEvidence).where(KnowledgeEvidence.dedupe_key == f"quiz:{again['attempt_id']}:{exam['questions'][0]}"))
        assert evidence.used_answer and evidence.independent is False


def test_normal_never_auto_closes_and_soft_disable(client, exam, monkeypatch):
    attempt = start(client, exam, mode="normal", time_limit_seconds=1)
    exam["clock"][0] += timedelta(days=2)
    assert client.get(path(exam, attempt)).json()["status"] == "in_progress"
    assert attempt["deadline_at"] is None
    monkeypatch.setattr(get_settings(), "exam_mode_enabled", False)
    assert client.post(f"/api/quizzes/{exam['quiz']}/attempts/start", json={}).status_code == 404
    assert client.get(f"/api/quizzes/{exam['quiz']}/estimate").status_code == 404
    assert client.get(path(exam, attempt)).status_code == 200
    assert client.post(path(exam, attempt) + "/submit", json={}).status_code == 200


@pytest.mark.parametrize("body", [{"mode": "strict"}, {"mode": "strict", "time_limit_seconds": 0},
    {"mode": "strict", "time_limit_seconds": 86401}, {"time_limit_seconds": True},
    {"time_limit_seconds": 1.5}, {"started_at": "fake"}, {"timing_choice": "suggested", "time_limit_seconds": 3}])
def test_bad_start(client, exam, body):
    assert client.post(f"/api/quizzes/{exam['quiz']}/attempts/start", json=body).status_code == 422


def test_legacy_submit_cannot_bypass_exam_and_formative_excluded(client, exam):
    assert client.post(f"/api/quizzes/{exam['quiz']}/submit", json={"answers": []}).status_code == 409
    with db.SessionLocal() as session:
        quiz = session.get(Quiz, exam["quiz"])
        quiz.activity_kind = "formative"
        session.commit()
    assert client.post(f"/api/quizzes/{exam['quiz']}/attempts/start", json={}).status_code == 422
    legacy = client.post(f"/api/quizzes/{exam['quiz']}/submit", json={"answers": []})
    assert legacy.status_code == 200


def test_guard_auxiliary_routes_and_release_on_expiry(client, exam):
    start(client, exam)
    for url in ("/api/chat/sessions", "/api/review/items", "/api/notes", "/api/mistakes", "/api/good-questions"):
        response = client.get(url)
        assert response.status_code == 409, (url, response.text)
        assert response.json()["detail"]["code"] == "EXAM_ACTIVE"
    assert client.post("/api/ai/assistant/ask", json={"surface": "home", "question": "解释"}).status_code == 409
    exam["clock"][0] += timedelta(seconds=60)
    assert client.get("/api/review/items").status_code == 200


def test_model_failure_sealed_and_retry_pending_only(client, exam, monkeypatch):
    from app.services.teaching.answer_key import save_correction
    with db.SessionLocal() as session:
        q = session.get(Question, exam["questions"][1])
        q.type, q.answer = "short_answer", "reference"
        save_correction(session, q, "reference")
        session.commit()
    attempt = start(client, exam)
    original = exam_grading.grade_question
    calls = []

    def fail_subjective(q, *args, **kwargs):
        calls.append(q.id)
        if q.type == "short_answer":
            raise RuntimeError("模型不可用")
        return original(q, *args, **kwargs)

    monkeypatch.setattr(exam_grading, "grade_question", fail_subjective)
    result = client.post(path(exam, attempt) + "/submit", json={"answers": [
        {"question_id": exam["questions"][0], "answer": "A"},
        {"question_id": exam["questions"][1], "answer": "reference"}], "draft_revision": 0})
    assert result.status_code == 202 and result.json()["status"] == "submitted"
    assert result.json()["correct"] == 1 and result.json()["pending_count"] == 1
    assert count_evidence() == 1
    assert client.patch(path(exam, attempt), json={"answers": [], "draft_revision": 1}).status_code == 409
    calls.clear()

    def recovered(q, *args, **kwargs):
        calls.append(q.id)
        return original(q, *args, **kwargs)

    monkeypatch.setattr(exam_grading, "grade_question", recovered)
    retry = client.post(path(exam, attempt) + "/reconcile", json={})
    assert retry.status_code == 200, retry.text
    assert calls == [exam["questions"][1]] and count_evidence() == 2


def test_concurrent_start_and_cas_and_submit(client, exam):
    with ThreadPoolExecutor(max_workers=2) as pool:
        starts = list(pool.map(lambda _: start(client, exam), range(2)))
    assert starts[0]["attempt_id"] == starts[1]["attempt_id"]
    attempt = starts[0]
    body = {"answers": [{"question_id": exam["questions"][0], "answer": "A"}], "draft_revision": 0}
    with ThreadPoolExecutor(max_workers=2) as pool:
        saves = list(pool.map(lambda _: client.patch(path(exam, attempt), json=body), range(2)))
    assert sorted(r.status_code for r in saves) == [200, 409]
    with ThreadPoolExecutor(max_workers=2) as pool:
        submits = list(pool.map(lambda _: client.post(path(exam, attempt) + "/submit", json={}), range(2)))
    assert all(r.status_code in (200, 202) for r in submits)
    assert count_evidence() == 1


def test_idempotent_start_conflicts_and_server_now_fresh(client, exam):
    url = f"/api/quizzes/{exam['quiz']}/attempts/start"
    body = {"mode": "strict", "time_limit_seconds": 60}
    first = client.post(url, json=body, headers={"Idempotency-Key": "start1"}).json()
    client.post(path(exam, first) + "/submit", json={})
    exam["clock"][0] += timedelta(seconds=10)
    replay = client.post(url, json=body, headers={"Idempotency-Key": "start1"}).json()
    assert replay["attempt_id"] == first["attempt_id"] and replay["status"] == "submitted"
    assert replay["server_now"] != first["server_now"]
    assert client.post(url, json={"mode": "normal"}, headers={"Idempotency-Key": "start1"}).status_code == 409


def test_frozen_question_and_point_mapping(client, exam):
    attempt = start(client, exam)
    with db.SessionLocal() as session:
        session.get(Question, exam["questions"][0]).answer = "B"
        session.query(KnowledgePointQuestion).delete()
        session.commit()
    result = client.post(path(exam, attempt) + "/submit", json={"answers": [{"question_id": exam["questions"][0], "answer": "A"}], "draft_revision": 0}).json()
    assert result["correct"] == 1 and count_evidence() == 1


def test_timeout_batch_dry_run(client, exam):
    attempt = start(client, exam)
    exam["clock"][0] += timedelta(seconds=61)
    with db.SessionLocal() as session:
        assert exam_mode.close_expired(session)["count"] == 1
        assert session.get(QuizAttempt, attempt["attempt_id"]).status == "in_progress"
        assert exam_mode.close_expired(session, apply=True)["count"] == 1
        assert exam_mode.close_expired(session, apply=True)["count"] == 0
    assert count_evidence() == 0


def test_migration_idempotent_and_reset_preserves_legacy(tmp_path):
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    original = ("old", "q", "local", 75.0, json.dumps({"x": "ε−0"}), "[]", "2026-01-01 00:00:00")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE quizzes (id VARCHAR(36) PRIMARY KEY)")
        connection.exec_driver_sql("INSERT INTO quizzes VALUES ('q')")
        connection.exec_driver_sql("CREATE TABLE quiz_attempts (id VARCHAR(36) PRIMARY KEY, quiz_id VARCHAR(36) REFERENCES quizzes(id) ON DELETE CASCADE, user_id TEXT NOT NULL, score FLOAT NOT NULL, answers JSON, results JSON, submitted_at DATETIME NOT NULL)")
        connection.exec_driver_sql("CREATE INDEX old_user ON quiz_attempts(user_id)")
        connection.exec_driver_sql("INSERT INTO quiz_attempts VALUES (?,?,?,?,?,?,?)", original)
    for _ in range(2):
        migrate_exam_schema(engine)
        with engine.connect() as connection:
            assert tuple(connection.exec_driver_sql("SELECT id,quiz_id,user_id,score,answers,results,submitted_at FROM quiz_attempts").one()) == original
            assert set(ATTEMPT_COLUMNS) <= {c["name"] for c in inspect(connection).get_columns("quiz_attempts")}
            assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
            assert "old_user" in {r[1] for r in connection.exec_driver_sql("PRAGMA index_list(quiz_attempts)")}
    migrate_exam_schema(engine, reset=True)
    migrate_exam_schema(engine, reset=True)
    with engine.connect() as connection:
        assert tuple(connection.exec_driver_sql("SELECT * FROM quiz_attempts").one()) == original
        assert all(not c["nullable"] for c in inspect(connection).get_columns("quiz_attempts") if c["name"] in {"score", "submitted_at"})
    engine.dispose()


def test_assistance_flags_cannot_be_cleared(client, exam):
    attempt = start(client, exam)
    qid = exam["questions"][0]
    for revision, flag in enumerate([True, False]):
        response = client.patch(path(exam, attempt), json={"answers": [
            {"question_id": qid, "answer": "A", "used_hint": flag}], "draft_revision": revision})
        assert response.status_code == 200
    client.post(path(exam, attempt) + "/submit", json={})
    with db.SessionLocal() as session:
        evidence = session.scalar(select(KnowledgeEvidence))
        assert evidence.used_hint and evidence.independent is False
        backfill_point(session, session.get(KnowledgePoint, exam["point"]))
        session.commit()
    assert count_evidence() == 1


def test_one_active_globally_and_ownership(client, exam, monkeypatch):
    attempt = start(client, exam)
    with db.SessionLocal() as session:
        other = Quiz(title="另一卷", document_ids=[])
        session.add(other)
        session.commit()
        other_id = other.id
    conflict = client.post(f"/api/quizzes/{other_id}/attempts/start", json={})
    assert conflict.status_code == 409 and conflict.json()["detail"]["attempt_id"] == attempt["attempt_id"]
    assert client.get(f"/api/quizzes/{other_id}/attempts/{attempt['attempt_id']}").status_code == 404
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get(path(exam, attempt)).status_code == 404
    assert client.post(path(exam, attempt) + "/submit", json={}).status_code == 404


def test_complete_draft_timeout_has_no_unanswered(client, exam):
    attempt = start(client, exam)
    answers = [{"question_id": qid, "answer": "true" if i == 1 else "A"} for i, qid in enumerate(exam["questions"])]
    assert client.patch(path(exam, attempt), json={"answers": answers, "draft_revision": 0}).status_code == 200
    exam["clock"][0] += timedelta(seconds=61)
    result = client.post(path(exam, attempt) + "/submit", json={}).json()
    assert result["submitted_mode"] == "timeout" and result["timeout_unanswered"] == 0
    assert result["correct"] == 3 and result["accuracy"] == 1


def test_pending_and_unanswered_events_never_backfill_evidence(client, exam):
    from app.models import LearningEvent
    from app.services.knowledge.knowledge_evidence import record_learning_event
    attempt = start(client, exam)
    exam["clock"][0] += timedelta(seconds=61)
    client.get(path(exam, attempt))
    with db.SessionLocal() as session:
        point = session.get(KnowledgePoint, exam["point"])
        event = LearningEvent(kind="quiz", question_id=exam["questions"][0], knowledge_point_id=point.id,
            correct=True, detail={"source": "quiz", "quiz_attempt_id": attempt["attempt_id"],
                                  "used_hint": False, "used_answer": False})
        session.add(event)
        session.flush()
        record_learning_event(session, event)
        backfill_point(session, point)
        backfill_point(session, point)
        session.commit()
    assert count_evidence() == 0


def test_stale_judging_token_cannot_write_then_lease_takeover(client, exam, monkeypatch):
    from app.models import now
    attempt = start(client, exam)
    original = exam_grading.grade_question

    def replace_lease(question, *args, **kwargs):
        grade = original(question, *args, **kwargs)
        with db.SessionLocal() as session:
            saved = session.get(QuizAttempt, attempt["attempt_id"])
            saved.judging_token = "other-worker"
            saved.lease_expires_at = now() - timedelta(seconds=1)
            session.commit()
        return grade

    monkeypatch.setattr(exam_grading, "grade_question", replace_lease)
    response = client.post(path(exam, attempt) + "/submit", json={"answers": [
        {"question_id": exam["questions"][0], "answer": "A"}], "draft_revision": 0})
    assert response.status_code == 202 and count_evidence() == 0
    monkeypatch.setattr(exam_grading, "grade_question", original)
    response = client.post(path(exam, attempt) + "/reconcile", json={})
    assert response.status_code == 200 and count_evidence() == 1


def test_grading_side_effects_rollback_atomically(client, exam, monkeypatch):
    from app.services.knowledge import knowledge_evidence
    attempt = start(client, exam)
    original = knowledge_evidence.add_evidence

    def fail_after_insert(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("写证据后失败")

    monkeypatch.setattr(knowledge_evidence, "add_evidence", fail_after_insert)
    response = client.post(path(exam, attempt) + "/submit", json={"answers": [
        {"question_id": exam["questions"][0], "answer": "A"}], "draft_revision": 0})
    assert response.status_code == 202 and count_evidence() == 0
    monkeypatch.setattr(knowledge_evidence, "add_evidence", original)
    assert client.post(path(exam, attempt) + "/reconcile", json={}).status_code == 200
    assert count_evidence() == 1


def test_zero_is_answered_and_question_without_reference_pending(client, exam):
    with db.SessionLocal() as session:
        q = session.get(Question, exam["questions"][0])
        q.answer = "0"
        session.get(Question, exam["questions"][1]).answer = ""
        session.commit()
    attempt = start(client, exam)
    response = client.post(path(exam, attempt) + "/submit", json={"answers": [
        {"question_id": exam["questions"][0], "answer": "0"},
        {"question_id": exam["questions"][1], "answer": "false"}], "draft_revision": 0})
    result = response.json()
    assert response.status_code == 202
    assert result["answered_count"] == 2 and result["unanswered"] == 1 and result["pending_count"] == 1
    assert result["accuracy"] == 1 and count_evidence() == 1


def test_schema_reset_refuses_exam_facts(client, exam):
    start(client, exam)
    with pytest.raises(ValueError, match="考试事实"):
        migrate_exam_schema(db.engine, reset=True)
    with db.engine.connect() as connection:
        assert set(ATTEMPT_COLUMNS) <= {c["name"] for c in inspect(connection).get_columns("quiz_attempts")}


def test_exam_migration_failure_blocks_startup(client, monkeypatch):
    import app.exam_migration as migration

    def fail(*args):
        raise RuntimeError("required exam schema unavailable")

    monkeypatch.setattr(migration, "migrate_exam_schema", fail)
    with pytest.raises(RuntimeError, match="required exam schema"):
        db.init_db()


def test_database_busy_is_retryable(client, exam, monkeypatch):
    import sqlite3
    from sqlalchemy.exc import OperationalError

    def busy(*args):
        raise OperationalError("UPDATE quizzes", {}, sqlite3.OperationalError("database is locked"))

    monkeypatch.setattr(exam_mode, "lock", busy)
    response = client.post(f"/api/quizzes/{exam['quiz']}/attempts/start", json={})
    assert response.status_code == 503 and response.headers["Retry-After"] == "2"


def test_generation_metadata_only_until_explicit_start(client, exam, document):
    response = client.post("/api/quizzes/generate", json={"document_ids": [document["id"]],
        "count": 2, "types": ["single_choice", "true_false"]})
    assert response.status_code == 200, response.text
    prepared = response.json()
    assert prepared["question_count"] == 2 and "questions" not in prepared
    assert_hidden(prepared)
    assert client.get("/api/quizzes/attempts/active").json() is None
    response = client.post(f"/api/quizzes/{prepared['id']}/attempts/start", json={"mode": "normal"})
    assert response.status_code == 200 and len(response.json()["questions"]) == 2
