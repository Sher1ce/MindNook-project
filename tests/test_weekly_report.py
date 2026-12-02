from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.models import (
    BlockAttempt, Course, CourseLesson, KnowledgeEvidence, KnowledgePoint,
    LearningEvent, LectureBlock, Subject,
)
from app.services.knowledge import insights


URL = "/api/learning/insights/weekly-report"
START = datetime(2026, 11, 3, 16)  # November 4, 00:00 Beijing.


@pytest.fixture(autouse=True)
def weekly_clock(monkeypatch):
    monkeypatch.setattr(insights, "today", lambda: "2026-11-10")


@pytest.fixture
def subjects(db_session):
    rows = [Subject(name="数学"), Subject(name="物理"), Subject(name="空学科"),
            Subject(user_id="other", name="私有学科")]
    db_session.add_all(rows)
    db_session.commit()
    return rows


def event(session, subject, kind="practice", *, at=START, **kwargs):
    row = LearningEvent(user_id=subject.user_id, subject_id=subject.id,
                        kind=kind, created_at=at, **kwargs)
    session.add(row)
    return row


def block(session, subject):
    course = Course(user_id=subject.user_id, subject_id=subject.id, title="入门")
    session.add(course)
    session.flush()
    lesson = CourseLesson(user_id=subject.user_id, course_id=course.id, title="第一课")
    session.add(lesson)
    session.flush()
    row = LectureBlock(course_id=course.id, lesson_id=lesson.id, title="讲义")
    session.add(row)
    session.flush()
    return row


def report(client, subject=None):
    response = client.get(URL, params={"subject_id": subject.id} if subject else {})
    assert response.status_code == 200, response.text
    return response.json()


def test_statistics_pending_grades_and_read_only(client, db_session, subjects):
    subject = subjects[0]
    lecture = block(db_session, subject)
    for _ in range(2):
        event(db_session, subject, "lecture", block_id=lecture.id)
    for correct in (True, False, None):
        event(db_session, subject, correct=correct, block_id=lecture.id,
              at=START + timedelta(days=1))
    for kind, outcomes in (("check", (True, False, None)),
                           ("retention", (True, True, False, None))):
        for correct in outcomes:
            event(db_session, subject, kind, correct=correct)
    db_session.commit()
    before = db_session.scalar(select(func.count()).select_from(LearningEvent))
    result = report(client, subject)
    stats = result["stats"]
    assert stats["since"] == "2026-11-04" and stats["until"] == "2026-11-10"
    assert stats["has_records"] is True
    assert (stats["learning_days"], stats["learned_blocks"]) == (2, 1)
    assert (stats["answered"], stats["correct"], stats["wrong"], stats["pending"]) == (3, 1, 1, 1)
    assert stats["accuracy"] == 50.0
    assert (stats["check_count"], stats["check_graded"], stats["check_passed"], stats["check_pass_rate"]) == (3, 2, 1, 50.0)
    assert (stats["retention_count"], stats["retention_graded"], stats["retention_passed"], stats["retention_pass_rate"]) == (4, 3, 2, 66.7)
    assert len(result["highlights"]) == len(result["next_steps"]) == 2
    for text in ("学情师周报", "本周概览", "本周亮点", "薄弱知识点", "下一步建议", "66.7%"):
        assert text in result["markdown"]
    assert report(client, subject) == result
    assert db_session.scalar(select(func.count()).select_from(LearningEvent)) == before


@pytest.mark.parametrize("query", [{}, {"subject_id": ""}])
def test_all_subjects_weighted_rates_and_distinct_days(client, db_session, subjects, query):
    math, physics = subjects[:2]
    event(db_session, math, correct=False)
    for _ in range(3):
        event(db_session, physics, correct=True)
    event(db_session, physics, "check", correct=True)
    event(db_session, math, "check", correct=False)
    event(db_session, math, "check", correct=False)
    db_session.commit()
    result = client.get(URL, params=query).json()
    stats = result["stats"]
    assert stats["learning_days"] == 1
    assert stats["answered"] == 4 and stats["accuracy"] == 75.0
    assert stats["check_pass_rate"] == 33.3
    groups = {row["subject_id"]: row for row in stats["subjects"]}
    assert set(groups) == {row.id for row in subjects[:3]}
    assert groups[math.id]["accuracy"] == 0.0
    assert groups[physics.id]["accuracy"] == 100.0
    assert groups[subjects[2].id]["has_records"] is False
    assert all(text in result["markdown"] for text in ("全部学科", "按学科分组", "### 数学", "### 物理"))


def test_beijing_week_boundaries_and_accuracy_comparison(client, db_session, subjects):
    subject = subjects[0]
    for at, correct in ((START - timedelta(days=7, microseconds=1), True),
                        (START - timedelta(days=7), False),
                        (START - timedelta(microseconds=1), True),
                        (START, True),
                        (START + timedelta(days=7) - timedelta(microseconds=1), True),
                        (START + timedelta(days=7), False)):
        event(db_session, subject, at=at, correct=correct)
    db_session.commit()
    result = report(client, subject)
    stats = result["stats"]
    assert stats["answered"] == 2 and stats["learning_days"] == 2
    assert stats["accuracy"] == 100 and stats["previous_accuracy"] == 50
    assert stats["accuracy_change"] == 50
    assert "提升 50 个百分点" in result["highlights"][1]


@pytest.mark.parametrize("current,previous,phrase", [(False, True, "下降 100"), (True, True, "持平")])
def test_accuracy_trend_rules(client, db_session, subjects, current, previous, phrase):
    event(db_session, subjects[0], correct=current)
    event(db_session, subjects[0], correct=previous, at=START - timedelta(days=1))
    db_session.commit()
    assert phrase in report(client, subjects[0])["highlights"][1]


def test_weak_top_three_and_evidence_only_activity(client, db_session, subjects):
    subject = subjects[0]
    points = [KnowledgePoint(subject_id=subject.id, name=name) for name in ("A", "B", "C", "D")]
    db_session.add_all(points)
    db_session.flush()
    for point, count in zip(points, (1, 4, 2, 3)):
        point.wrong_count = count
        for _ in range(count):
            db_session.add(KnowledgeEvidence(knowledge_point_id=point.id, source="review",
                                              correct=False, created_at=START))
    db_session.commit()
    result = report(client, subject)
    stats = result["stats"]
    assert stats["has_records"] is True and stats["learning_days"] == 1
    assert stats["answered"] == 0 and stats["accuracy"] is None
    assert [row["name"] for row in stats["weak_points"]] == ["B", "D", "C"]
    assert [row["wrong"] for row in stats["weak_points"]] == [4, 3, 2]
    assert "B" in result["next_steps"][0]
    assert "暂无已判分作答" in result["highlights"][1]


def test_empty_copy_and_no_grades(client, db_session, subjects):
    for result in (report(client), report(client, subjects[0])):
        stats = result["stats"]
        assert stats["has_records"] is False
        assert stats["learning_days"] == stats["answered"] == stats["learned_blocks"] == 0
        assert stats["accuracy"] is stats["check_pass_rate"] is stats["retention_pass_rate"] is None
        assert "本周还没有学习记录" in result["markdown"]
        assert len(result["highlights"]) == len(result["next_steps"]) == 2
    event(db_session, subjects[0], correct=None)
    event(db_session, subjects[0], "check", correct=None)
    db_session.commit()
    stats = report(client, subjects[0])["stats"]
    assert stats["has_records"] is True
    assert stats["pending"] == 1 and stats["check_graded"] == 0
    assert stats["accuracy"] is stats["check_pass_rate"] is None


def test_legacy_attempt_deduplication_preserves_pending(client, db_session, subjects):
    subject = subjects[0]
    lecture = block(db_session, subject)
    linked = BlockAttempt(block_id=lecture.id, correct=False, created_at=START)
    legacy = BlockAttempt(block_id=lecture.id, correct=True, created_at=START)
    foreign = BlockAttempt(user_id="other", block_id=lecture.id, correct=True, created_at=START)
    db_session.add_all([linked, legacy, foreign])
    db_session.flush()
    event(db_session, subject, correct=None, block_id=lecture.id, detail={"attempt_id": linked.id})
    db_session.commit()
    stats = report(client, subject)["stats"]
    assert stats["answered"] == 2 and stats["pending"] == 1
    assert stats["correct"] == 1 and stats["wrong"] == 0 and stats["accuracy"] == 100
    assert stats["learning_days"] == 1


def test_user_isolation_on_every_source(client, db_session, subjects, monkeypatch):
    own, foreign = subjects[0], subjects[3]
    private = KnowledgePoint(user_id="other", subject_id=own.id, name="私有知识点")
    db_session.add(private)
    db_session.flush()
    event(db_session, own, correct=True)
    event(db_session, foreign, correct=False)
    db_session.add_all([
        LearningEvent(user_id="other", subject_id=own.id, kind="practice", correct=False, created_at=START),
        KnowledgeEvidence(user_id="other", knowledge_point_id=private.id, source="review",
                          correct=False, created_at=START),
        KnowledgeEvidence(user_id="local", knowledge_point_id=private.id, source="review",
                          correct=False, created_at=START),
    ])
    db_session.commit()
    for result in (report(client), report(client, own)):
        assert result["stats"]["answered"] == 1 and result["stats"]["accuracy"] == 100
        assert result["stats"]["weak_points"] == []
        assert "私有" not in result["markdown"]
    assert client.get(URL, params={"subject_id": foreign.id}).status_code == 404
    assert client.get(URL, params={"subject_id": "missing"}).status_code == 404
    monkeypatch.setattr(get_settings(), "default_user_id", "nobody")
    assert report(client)["stats"]["subjects"] == []
    assert client.get(URL, params={"subject_id": own.id}).status_code == 404


def test_subject_names_are_escaped_in_markdown(client, db_session, subjects):
    subjects[0].name = "数学\n## 注入 [链接](https://example.com)"
    db_session.commit()
    markdown = report(client)["markdown"]
    assert "\n## 注入" not in markdown
    assert r"\[链接\]" in markdown
