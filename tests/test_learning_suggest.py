"""今天先学什么的优先级、历史状态与用户隔离。"""
from datetime import timedelta

import pytest

from app.config import get_settings
from app.models import (
    BlockAttempt, Course, CourseLesson, KnowledgePoint, LearningEvent, LectureBlock,
    Subject, now,
)


@pytest.fixture
def learning(db_session):
    subject = Subject(user_id="local", name="数学")
    db_session.add(subject)
    db_session.flush()
    course = Course(user_id="local", subject_id=subject.id, title="微积分", total_lessons=2)
    db_session.add(course)
    db_session.flush()
    lessons = [CourseLesson(user_id="local", course_id=course.id, title=title,
                            order_index=index)
               for index, title in enumerate(("极限", "导数"))]
    db_session.add_all(lessons)
    db_session.flush()
    blocks = [LectureBlock(course_id=course.id, lesson_id=lessons[0].id,
                           order_index=index, title=f"讲义 {index}")
              for index in range(2)]
    db_session.add_all(blocks)
    point = KnowledgePoint(user_id="local", subject_id=subject.id, name="极限定义",
                           understanding_status="没接触过")
    db_session.add(point)
    db_session.commit()
    return subject, course, lessons, blocks, point


def read(client):
    response = client.get("/api/learning/suggest")
    assert response.status_code == 200, response.text
    assert set(response.json()) == {"suggestion"}
    return response.json()["suggestion"]


def test_empty(client):
    assert read(client) is None


def test_continue_has_priority_and_skips_successful_block(client, db_session, learning):
    subject, course, lessons, blocks, _ = learning
    db_session.add_all([
        LearningEvent(user_id="local", subject_id=subject.id, kind="practice",
                      block_id=blocks[0].id, correct=True),
        BlockAttempt(user_id="local", block_id=blocks[0].id, correct=True),
    ])
    db_session.commit()
    assert read(client) == {
        "subject_id": subject.id, "subject_name": "数学", "course_id": course.id,
        "lesson_id": lessons[0].id, "lesson_title": "极限", "block_id": blocks[1].id,
        "reason": "继续上次的《极限》", "kind": "continue",
    }


@pytest.mark.parametrize("status", ["没接触过", "见过"])
def test_weak_point_before_new_course(client, db_session, learning, status):
    *_, point = learning
    point.understanding_status = status
    db_session.commit()
    result = read(client)
    assert result["kind"] == "weak_point"
    assert result["reason"] == "你在《极限定义》上还薄弱"
    assert result["block_id"] is None


def test_new_course_uses_first_lesson(client, db_session, learning):
    _, course, lessons, _, point = learning
    point.understanding_status = "能独立做"
    db_session.commit()
    result = read(client)
    assert result["kind"] == "new"
    assert result["reason"] == "还没开始《微积分》"
    assert result["course_id"] == course.id
    assert result["lesson_id"] == lessons[0].id
    assert result["block_id"] is None


def test_old_activity_falls_back_to_weak_point(client, db_session, learning):
    subject, _, _, blocks, _ = learning
    db_session.add(LearningEvent(user_id="local", subject_id=subject.id, kind="read",
                                 block_id=blocks[0].id, created_at=now() - timedelta(days=8)))
    db_session.commit()
    assert read(client)["kind"] == "weak_point"


def test_subject_note_without_block_can_resume(client, learning):
    subject, _, _, _, _ = learning
    response = client.post("/api/learning/events", json={
        "subject_id": subject.id, "kind": "note", "detail": {"text": "学习笔记"},
    })
    assert response.status_code == 200
    assert read(client)["kind"] == "continue"


def test_future_activity_does_not_resume(client, db_session, learning):
    subject, _, _, blocks, _ = learning
    db_session.add(LearningEvent(user_id="local", subject_id=subject.id, kind="lecture",
                                 block_id=blocks[0].id, created_at=now() + timedelta(days=1)))
    db_session.commit()
    assert read(client)["kind"] == "weak_point"


def test_event_without_subject_uses_owned_block_course(client, db_session, learning):
    _, _, _, blocks, _ = learning
    db_session.add(LearningEvent(user_id="local", subject_id=None, kind="lecture",
                                 block_id=blocks[0].id))
    db_session.commit()
    assert read(client)["kind"] == "continue"


def test_latest_lesson_activity_wins(client, db_session, learning):
    subject, course, lessons, blocks, _ = learning
    latest = LectureBlock(course_id=course.id, lesson_id=lessons[1].id, title="导数定义")
    db_session.add(latest)
    db_session.flush()
    db_session.add_all([
        LearningEvent(user_id="local", subject_id=subject.id, kind="read",
                      block_id=blocks[0].id, created_at=now() - timedelta(days=1)),
        LearningEvent(user_id="local", subject_id=subject.id, kind="read", block_id=latest.id),
    ])
    db_session.commit()
    result = read(client)
    assert result["lesson_id"] == lessons[1].id
    assert result["block_id"] == latest.id


def test_legacy_pending_attempt_is_continuable(client, db_session, learning):
    _, _, _, blocks, _ = learning
    db_session.add(BlockAttempt(user_id="local", block_id=blocks[0].id, correct=False))
    db_session.commit()
    result = read(client)
    assert result["kind"] == "continue"
    assert result["block_id"] == blocks[0].id


@pytest.mark.parametrize("completion", ["lesson", "blocks", "events", "attempts"])
def test_completed_content_is_not_continuation(client, db_session, learning, completion):
    subject, _, lessons, blocks, _ = learning
    db_session.add(LearningEvent(user_id="local", subject_id=subject.id, kind="read",
                                 block_id=blocks[0].id))
    if completion == "lesson":
        lessons[0].status = "completed"
    for block in blocks:
        if completion == "blocks":
            block.status = "completed"
        if completion == "events":
            db_session.add(LearningEvent(user_id="local", subject_id=subject.id,
                                         kind="practice", block_id=block.id, correct=True))
        if completion == "attempts":
            db_session.add(BlockAttempt(user_id="local", block_id=block.id, correct=True))
    db_session.commit()
    assert read(client)["kind"] == "weak_point"


def test_started_course_without_weak_points_has_no_new_suggestion(client, db_session, learning):
    _, _, lessons, _, point = learning
    point.understanding_status = "能独立做"
    lessons[0].status = "in_progress"
    db_session.commit()
    assert read(client) is None


def test_subject_and_course_without_lessons_are_empty(client, db_session):
    subject = Subject(user_id="local", name="物理")
    db_session.add(subject)
    db_session.flush()
    db_session.add_all([
        Course(user_id="local", subject_id=subject.id, title="力学"),
        KnowledgePoint(user_id="local", subject_id=subject.id, name="加速度"),
    ])
    db_session.commit()
    assert read(client) is None


def test_other_users_data_is_invisible(client, db_session, learning, monkeypatch):
    subject, _, _, blocks, _ = learning
    db_session.add(LearningEvent(user_id="local", subject_id=subject.id, kind="read",
                                 block_id=blocks[0].id))
    db_session.commit()
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert read(client) is None


def test_other_users_activity_cannot_affect_current_user(client, db_session, learning):
    subject, _, _, blocks, point = learning
    point.understanding_status = "能独立做"
    db_session.add_all([
        LearningEvent(user_id="other", subject_id=subject.id, kind="read", block_id=blocks[0].id),
        BlockAttempt(user_id="other", block_id=blocks[1].id, correct=True),
    ])
    db_session.commit()
    assert read(client)["kind"] == "new"


def test_suggested_target_is_opened_even_with_a_newer_course(client, db_session, learning):
    subject, course, lessons, blocks, _ = learning
    db_session.add_all([
        Course(user_id="local", subject_id=subject.id, title="较新课程",
               created_at=now() + timedelta(seconds=1)),
        LearningEvent(user_id="local", subject_id=subject.id, kind="read", block_id=blocks[0].id),
    ])
    db_session.commit()
    suggested = read(client)
    response = client.get("/api/learning/start", params={
        "subject_id": suggested["subject_id"], "course_id": suggested["course_id"],
        "lesson_id": suggested["lesson_id"],
    })
    assert response.status_code == 200, response.text
    assert response.json()["course"]["id"] == course.id
    assert response.json()["lesson"]["id"] == lessons[0].id


def test_start_target_still_checks_ownership(client, db_session, learning):
    subject, course, lessons, _, _ = learning
    course.user_id = "other"
    db_session.commit()
    response = client.get("/api/learning/start", params={
        "subject_id": subject.id, "course_id": course.id, "lesson_id": lessons[0].id,
    })
    assert response.status_code == 404


@pytest.mark.parametrize("foreign_row", ["subject", "course", "lesson", "knowledge"])
def test_foreign_owned_relations_are_excluded(client, db_session, learning, foreign_row):
    subject, course, lessons, _, point = learning
    rows = {"subject": subject, "course": course, "lesson": lessons[0], "knowledge": point}
    rows[foreign_row].user_id = "other"
    if foreign_row == "lesson":
        lessons[1].user_id = "other"
    db_session.commit()
    result = read(client)
    if foreign_row == "knowledge":
        assert result["kind"] == "new"
    else:
        assert result is None
