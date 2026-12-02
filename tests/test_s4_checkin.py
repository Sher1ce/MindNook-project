"""Check-in routes against an isolated SQLite database and request identities."""

from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db, make_engine
from app.models import (
    Base, BlockAttempt, Chapter, ChatMessage, ChatSession, Course, CourseLesson,
    KnowledgeEvidence, KnowledgePoint, LearningEvent, LectureBlock, Question,
    Quiz, QuizAttempt, Subject,
)
from app.routers.review.checkin import router
from app.services.knowledge import insights
from app.services.platform.auth_context import bind_user_context
from app.services.review.study_checkin import get_checkin_poster, get_checkin_summary

TODAY = date(2026, 11, 27)


def stamp(days_ago=0):
    # UTC 04:00 is noon in the learning calendar.
    return datetime.combine(TODAY - timedelta(days=days_ago), datetime.min.time()).replace(hour=4)


@pytest.fixture
def checkin(monkeypatch):
    monkeypatch.setattr(insights, "today", TODAY.isoformat)
    monkeypatch.setattr(get_settings(), "auth_enabled", True)
    engine = make_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    application = FastAPI()
    application.include_router(router)

    def test_db():
        with Session(engine) as session:
            yield session

    @application.middleware("http")
    async def test_identity(request, call_next):
        user = request.headers.get("X-Test-Account")
        if user in {"alice", "bob"}:
            with bind_user_context(user):
                return await call_next(request)
        return await call_next(request)

    application.dependency_overrides[get_db] = test_db
    try:
        with TestClient(application, headers={"X-Test-Account": "alice"}) as client, Session(engine) as seed:
            yield client, seed
    finally:
        engine.dispose()


def payload(client, endpoint="summary", *, days=None, user="alice"):
    params = {"days": days} if days is not None else {}
    response = client.get(f"/api/checkin/{endpoint}", params=params, headers={"X-Test-Account": user})
    assert response.status_code == 200, response.text
    return response.json()


def add(seed, row):
    seed.add(row)
    seed.flush()
    return row


def add_event(seed, days_ago, *, user="alice", **fields):
    return add(seed, LearningEvent(user_id=user, created_at=stamp(days_ago), **{"kind": "lecture", **fields}))


def add_evidence(seed, point_id, days_ago, *, user="alice", **fields):
    return add(seed, KnowledgeEvidence(
        user_id=user, knowledge_point_id=point_id, created_at=stamp(days_ago),
        **{"source": "quiz", "correct": True, "independent": True, **fields},
    ))


def add_block(seed, subject):
    course = add(seed, Course(user_id=subject.user_id, subject_id=subject.id, title="函数"))
    lesson = add(seed, CourseLesson(user_id=subject.user_id, course_id=course.id, order_index=1, title="极限"))
    return add(seed, LectureBlock(course_id=course.id, lesson_id=lesson.id, order_index=1))


def test_empty_and_default_windows(checkin):
    client, _ = checkin
    summary = payload(client)
    assert summary == {
        "since": "2026-10-29", "until": "2026-11-27", "today_checked_in": False,
        "current_streak": 0, "longest_streak": 0, "total_active_days": 0, "subject_breakdown": [],
        "calendar": [
            {"date": (TODAY - timedelta(days=offset)).isoformat(), "checked_in": False, "activity_count": 0}
            for offset in range(29, -1, -1)
        ],
    }
    poster = payload(client, "poster")
    assert len(poster["calendar"]) == 7
    assert poster["question_count"] == poster["graded_count"] == poster["correct_count"] == 0
    assert poster["accuracy_rate"] is None
    assert poster["new_independent_points"] == poster["new_proficient_points"] == 0
    assert poster["highlight_quote"]


@pytest.mark.parametrize("get_stats, query_marker", [
    (get_checkin_summary, "SELECT subjects.id, subjects.name"),
    (get_checkin_poster, "UNION ALL"),
])
def test_checkin_uses_one_snapshot_across_concurrent_commit(tmp_path, get_stats, query_marker):
    engine = make_engine(f"sqlite:///{(tmp_path / 'checkin.db').as_posix()}")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as reader, Session(engine) as writer, bind_user_context("alice"):
            writer_committed = False

            @event.listens_for(reader.connection(), "after_cursor_execute")
            def insert_after_read(_conn, _cursor, statement, _params, _context, _many):
                nonlocal writer_committed
                if not writer_committed and query_marker in statement:
                    add_event(writer, 0, kind="practice", correct=True)
                    writer.commit()
                    writer_committed = True

            before = get_stats(reader, days=1, today=TODAY)
            assert writer_committed
            assert before["calendar"][0]["activity_count"] == 0
            if get_stats is get_checkin_poster:
                assert before["question_count"] == before["graded_count"] == before["correct_count"] == 0

            reader.rollback()
            after = get_stats(reader, days=1, today=TODAY)
            assert after["calendar"][0]["activity_count"] == 1
            if get_stats is get_checkin_poster:
                assert after["question_count"] == after["graded_count"] == after["correct_count"] == 1
    finally:
        engine.dispose()


def test_streak_uses_full_history_and_breaks_after_a_missed_day(checkin):
    client, seed = checkin
    for days_ago in (4, 3, 2):
        add_event(seed, days_ago)
    add_event(seed, -1)  # A future record cannot extend the streak.
    seed.commit()
    broken = payload(client, days=2)
    assert (broken["current_streak"], broken["longest_streak"], broken["total_active_days"]) == (0, 3, 0)

    add_event(seed, 1)
    seed.commit()
    open_streak = payload(client, days=1)
    assert open_streak["today_checked_in"] is False
    assert (open_streak["current_streak"], open_streak["longest_streak"]) == (4, 4)

    add_event(seed, 0)
    seed.commit()
    continuous = payload(client, days=2)
    assert continuous["today_checked_in"] is True
    assert (continuous["current_streak"], continuous["longest_streak"], continuous["total_active_days"]) == (5, 5, 2)


def test_beijing_midnight_and_deduplication(checkin):
    client, seed = checkin
    midnight = datetime(2026, 11, 26, 16)
    subject = add(seed, Subject(user_id="alice", name="数学"))
    block = add_block(seed, subject)
    linked = add(seed, BlockAttempt(
        user_id="alice", block_id=block.id, created_at=midnight - timedelta(microseconds=1), correct=False,
    ))
    add(seed, LearningEvent(
        user_id="alice", subject_id=subject.id, created_at=midnight, kind="practice",
        detail={"attempt_id": linked.id, "explanation": "private explanation"},
    ))
    add(seed, BlockAttempt(
        user_id="alice", block_id=block.id, created_at=midnight - timedelta(microseconds=2), correct=True,
    ))
    seed.commit()

    poster = payload(client, "poster", days=2)
    assert [day["activity_count"] for day in poster["calendar"]] == [1, 1]
    assert poster["current_streak"] == 2
    assert poster["subject_breakdown"] == [
        {"subject_id": subject.id, "name": "数学", "activity_count": 2, "active_days": 2},
    ]
    assert (poster["question_count"], poster["graded_count"], poster["accuracy_rate"]) == (2, 1, 100.0)
    assert "private explanation" not in str(poster)


def test_cross_table_activity_and_poster_accuracy(checkin):
    client, seed = checkin
    subject = add(seed, Subject(user_id="alice", name="数学"))
    chapter = add(seed, Chapter(user_id="alice", subject_id=subject.id, name="导数"))
    add_event(seed, 0, subject_id=subject.id, kind="practice", correct=False)
    session = add(seed, ChatSession(user_id="alice"))
    for role in ("user", "assistant"):
        add(seed, ChatMessage(
            user_id="alice", session_id=session.id, role=role, content="private chat", created_at=stamp(1),
            page_context_json={"subject_id": subject.id},
        ))
    add_event(seed, 4, kind="mastery")
    add_event(seed, 4, kind="check", detail={"source": "wrong_answer"})
    add_event(seed, 4, kind="note", detail={"event_type": "mistake_transition"})
    quiz = add(seed, Quiz(user_id="alice", title="测验"))
    question = add(seed, Question(
        user_id="alice", chapter_id=chapter.id, quiz_id=quiz.id, ordinal=1,
        type="true_false", stem="private stem", answer="private answer",
    ))
    add(seed, QuizAttempt(
        user_id="alice", quiz_id=quiz.id, submitted_at=stamp(2),
        answers={question.id: "T", "q2": "F", "q3": "answer pending", "q4": ""},
        results=[
            {"question_id": question.id, "correct": True, "grading_status": "graded", "correct_answer": "secret"},
            {"question_id": "q2", "correct": True},
            {"question_id": "q3", "correct": False, "grading_status": "pending"},
            {"question_id": "q4", "correct": False, "grading_status": "graded"},
            {"question_id": "q5", "correct": None, "grading_status": "unanswered"},
        ],
    ))
    add(seed, QuizAttempt(
        user_id="alice", quiz_id=quiz.id, submitted_at=stamp(3), status="in_progress",
        results=[{"correct": True, "grading_status": "graded"}],
    ))
    seed.commit()

    poster = payload(client, "poster", days=5)
    assert [day["activity_count"] for day in poster["calendar"]] == [0, 0, 1, 1, 1]
    assert poster["total_active_days"] == 3
    assert poster["subject_breakdown"] == [
        {"subject_id": subject.id, "name": "数学", "activity_count": 3, "active_days": 3},
    ]
    assert (poster["question_count"], poster["graded_count"], poster["correct_count"]) == (4, 3, 2)
    assert poster["accuracy_rate"] == 66.7
    assert all(secret not in str(poster) for secret in ("private", "secret", "answer pending"))


def test_poster_evidence_gains_use_period_boundaries(checkin):
    client, seed = checkin
    old = add(seed, KnowledgePoint(user_id="alice", name="旧知识点"))
    new = add(seed, KnowledgePoint(user_id="alice", name="新知识点"))
    assisted = add(seed, KnowledgePoint(user_id="alice", name="看过提示", understanding_status="熟练稳定"))
    add_evidence(seed, old.id, 6)
    add_evidence(seed, old.id, 1)
    add_evidence(seed, new.id, 2)
    add_evidence(seed, new.id, -1)
    add_evidence(seed, assisted.id, 1, used_hint=True)
    add_evidence(seed, assisted.id, 0, source="self")
    seed.commit()

    recent = payload(client, "poster", days=3)
    assert (recent["new_independent_points"], recent["new_proficient_points"]) == (1, 1)
    week = payload(client, "poster")
    assert (week["new_independent_points"], week["new_proficient_points"]) == (2, 1)


def test_multi_user_queries_and_explicit_override_are_isolated(checkin):
    client, seed = checkin
    alice_subject = add(seed, Subject(user_id="alice", name="数学"))
    bob_subject = add(seed, Subject(user_id="bob", name="他人的学科"))
    add_event(seed, 0, subject_id=alice_subject.id, kind="practice", correct=False)
    add_event(seed, 0, subject_id=bob_subject.id)  # A bad cross-owner link cannot expose Bob's subject.
    add_event(seed, 0, user="bob", subject_id=bob_subject.id, kind="practice", correct=True)
    add_event(seed, 1, user="bob", subject_id=bob_subject.id)
    session = add(seed, ChatSession(user_id="bob"))
    add(seed, ChatMessage(user_id="bob", session_id=session.id, role="user", content="秘密", created_at=stamp(2)))
    quiz = add(seed, Quiz(user_id="bob", title="他人的测试"))
    add(seed, QuizAttempt(
        user_id="bob", quiz_id=quiz.id, submitted_at=stamp(2), results=[{"correct": True}],
    ))
    bob_block = add_block(seed, bob_subject)
    add(seed, BlockAttempt(user_id="bob", block_id=bob_block.id, created_at=stamp(3), correct=True))
    bob_point = add(seed, KnowledgePoint(user_id="bob", name="他人的知识点"))
    alice_point = add(seed, KnowledgePoint(user_id="alice", name="自己的知识点"))
    add_evidence(seed, bob_point.id, 0, user="bob")
    add_evidence(seed, alice_point.id, 0, user="bob")
    add_evidence(seed, bob_point.id, 0)
    seed.commit()

    alice = payload(client, "poster", user="alice")
    assert (alice["total_active_days"], alice["question_count"], alice["accuracy_rate"]) == (1, 1, 0.0)
    assert alice["new_independent_points"] == 0
    assert alice["subject_breakdown"] == [
        {"subject_id": alice_subject.id, "name": "数学", "activity_count": 1, "active_days": 1},
    ]
    bob = payload(client, "poster", user="bob")
    assert (bob["total_active_days"], bob["question_count"], bob["accuracy_rate"]) == (4, 3, 100.0)
    assert bob["new_independent_points"] == 1
    assert [subject["subject_id"] for subject in bob["subject_breakdown"]] == [bob_subject.id]
    assert client.get("/api/checkin/poster", params={"user_id": "bob"}).json() == alice
    assert client.get("/api/checkin/summary", headers={"X-Test-Account": ""}).status_code == 401
    with bind_user_context("alice"), pytest.raises(HTTPException) as error:
        get_checkin_summary(seed, user_id="bob")
    assert error.value.status_code == 403


@pytest.mark.parametrize(("endpoint", "maximum"), [("summary", 365), ("poster", 90)])
def test_day_query_bounds(checkin, endpoint, maximum):
    client, _ = checkin
    for days in (1, maximum):
        assert len(payload(client, endpoint, days=days)["calendar"]) == days
    for days in (0, maximum + 1, "invalid"):
        assert client.get(f"/api/checkin/{endpoint}", params={"days": days}).status_code == 422
