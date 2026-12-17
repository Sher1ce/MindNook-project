from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.models import (
    BlockAttempt, Course, CourseLesson, KnowledgeDraft, KnowledgeNote,
    KnowledgePoint, LearningEvent, LectureBlock, Subject,
)
from app.services.knowledge import insights


@pytest.fixture
def report_data(db_session):
    subject = Subject(name="红岩 Python")
    other = Subject(name="其他学科")
    db_session.add_all([subject, other])
    db_session.flush()
    course = Course(subject_id=subject.id, title="Python 入门")
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(course_id=course.id, title="变量")
    db_session.add(lesson)
    db_session.flush()
    old = datetime(2026, 9, 1)
    stamp = datetime(2026, 11, 2, 3)
    point = KnowledgePoint(subject_id=subject.id, name="变量", understanding_status="见过", created_at=stamp)
    reused = KnowledgePoint(subject_id=subject.id, name="对象", understanding_status="没接触过", created_at=old)
    private = KnowledgePoint(user_id="intruder", subject_id=subject.id, name="私有秘密", created_at=stamp)
    db_session.add_all([point, reused, private])
    db_session.flush()
    block = LectureBlock(course_id=course.id, lesson_id=lesson.id, title="变量讲义",
                         questions=[{"id": "q1", "knowledge_point_id": point.id}])
    db_session.add(block)
    db_session.flush()
    attempt = BlockAttempt(block_id=block.id, question_id="q1", correct=True, duration_ms=60000, created_at=stamp)
    pending = BlockAttempt(block_id=block.id, question_id="q1", correct=False, duration_ms=30000, created_at=stamp)
    legacy = BlockAttempt(block_id=block.id, question_id="q1", correct=False, duration_ms=120000, created_at=stamp)
    db_session.add_all([attempt, pending, legacy])
    db_session.flush()
    rows = [
        LearningEvent(subject_id=subject.id, kind="practice", knowledge_point_id=point.id,
                      block_id=block.id, correct=True, duration_ms=60000,
                      detail={"attempt_id": attempt.id, "answer": "标签"}, created_at=stamp),
        LearningEvent(subject_id=subject.id, kind="practice", block_id=block.id,
                      question_id="q1", correct=None, duration_ms=30000,
                      detail={"attempt_id": pending.id}, created_at=stamp),
        LearningEvent(subject_id=subject.id, kind="practice", knowledge_point_id=point.id,
                      correct=False, duration_ms=60000, created_at=stamp + timedelta(days=1)),
        LearningEvent(subject_id=subject.id, kind="lecture", block_id=block.id,
                      duration_ms=300000, created_at=stamp),
        LearningEvent(subject_id=subject.id, kind="note", detail={"content": "范围外"}, created_at=old),
        LearningEvent(subject_id=other.id, kind="practice", correct=True, created_at=stamp),
        LearningEvent(user_id="intruder", subject_id=subject.id, kind="note",
                      detail={"content": "私有秘密"}, created_at=stamp),
        BlockAttempt(user_id="intruder", block_id=block.id, correct=True, duration_ms=999999, created_at=stamp),
        KnowledgeDraft(subject_id=subject.id, name="变量", status="confirmed", knowledge_point_id=point.id,
                       batch_key="one", created_at=stamp),
        KnowledgeDraft(subject_id=subject.id, name="对象", status="confirmed", knowledge_point_id=reused.id,
                       batch_key="one", created_at=stamp),
        KnowledgeDraft(subject_id=subject.id, name="待确认", status="draft", batch_key="two", created_at=stamp),
        KnowledgeNote(subject_id=subject.id, batch_key="one", note_md="记住变量是标签。", created_at=stamp),
        KnowledgeNote(user_id="intruder", subject_id=subject.id, batch_key="private", note_md="私有秘密", created_at=stamp),
    ]
    db_session.add_all(rows)
    db_session.commit()
    return subject, point, block


def get_report(client, subject_id, **params):
    return client.get("/api/learning/report", params={"subject_id": subject_id,
                      "since": "2026-11-01", "until": "2026-11-09", **params})


def test_report_statistics_deduplicate_pending_and_legacy(client, db_session, report_data):
    subject, point, _ = report_data
    before = db_session.scalar(select(func.count()).select_from(LearningEvent))
    response = get_report(client, subject.id)
    assert response.status_code == 200, response.text
    result = response.json()
    stats = result["stats"]
    assert stats["learning_days"] == 2
    assert stats["learned_blocks"] == 1
    assert stats["answered"] == 4
    assert (stats["correct"], stats["wrong"], stats["pending"]) == (1, 2, 1)
    assert stats["accuracy"] == 33.3
    assert stats["duration_ms"] == 570000
    assert stats["new_knowledge_points"] == 1
    assert stats["confirmed_drafts"] == 2
    assert stats["status_distribution"] == {"没接触过": 1, "见过": 1, "能跟做": 0, "能独立做": 0, "熟练稳定": 0, "能讲明白": 0}
    assert stats["practice_by_knowledge"] == [{"knowledge_point_id": point.id, "name": "变量", "questions": 4, "wrong": 2}]
    markdown = result["markdown"]
    for text in ("红岩 Python 学习报告", "概览", "知识点变化", "薄弱点", "练习记录", "学习事件时间线", "归纳师笔记", "下一步建议", "记住变量是标签。"):
        assert text in markdown
    assert "私有秘密" not in markdown
    assert "范围外" not in markdown
    assert "待确认" not in markdown
    assert result["filename"] == "红岩 Python_学习报告_2026-11-01_2026-11-09.md"
    assert get_report(client, subject.id).json() == result
    assert db_session.scalar(select(func.count()).select_from(LearningEvent)) == before


def test_empty_report_and_default_window(client, db_session, monkeypatch):
    subject = Subject(name="空学科")
    db_session.add(subject)
    db_session.commit()
    monkeypatch.setattr(insights, "today", lambda: "2026-11-09")
    result = client.get("/api/learning/report", params={"subject_id": subject.id}).json()
    assert "该时间段没有学习记录" in result["markdown"]
    assert result["stats"]["since"] == "2026-10-11"
    assert result["stats"]["until"] == "2026-11-09"
    assert result["stats"]["answered"] == 0
    assert result["stats"]["accuracy"] is None
    assert get_report(client, subject.id, since="2025-11-10").status_code == 200
    assert get_report(client, subject.id, since="2025-11-09").status_code == 200


@pytest.mark.parametrize("params", [
    {"since": "2026-11-10"}, {"since": "2025-11-08"},
    {"since": "2026-02-30"}, {"since": "20261101"},
    {"since": "2026-1-01"}, {"until": "bad"},
    {"since": "2026-11-01T00:00:00"},
    {"since": "9999-12-01", "until": "9999-12-31"},
    {"since": "0001-01-01", "until": "0001-01-02"},
])
def test_report_invalid_dates(client, report_data, params):
    assert get_report(client, report_data[0].id, **params).status_code == 422


def test_report_requires_subject_and_hides_foreign_subject(client, report_data, monkeypatch):
    assert client.get("/api/learning/report").status_code == 422
    assert client.get("/api/learning/report?subject_id=").status_code == 422
    assert get_report(client, "missing").status_code == 404
    monkeypatch.setattr(get_settings(), "default_user_id", "intruder")
    assert get_report(client, report_data[0].id).status_code == 404


def test_report_beijing_bounds_and_latest_thirty(client, db_session, report_data):
    subject, _, _ = report_data
    start = datetime(2026, 10, 31, 16)
    for index in range(35):
        db_session.add(LearningEvent(subject_id=subject.id, kind="note",
                                    detail={"summary": f"记录{index:02}"}, created_at=start + timedelta(minutes=index)))
    db_session.add_all([
        LearningEvent(subject_id=subject.id, kind="note", detail={"summary": "之前"}, created_at=start - timedelta(microseconds=1)),
        LearningEvent(subject_id=subject.id, kind="note", detail={"summary": "之后"}, created_at=start + timedelta(days=1)),
    ])
    db_session.commit()
    result = get_report(client, subject.id, until="2026-11-01").json()
    timeline = result["markdown"].split("## 学习事件时间线")[1].split("## 归纳师笔记")[0]
    assert "记录00" not in timeline and "记录04" not in timeline
    assert timeline.count("| 笔记 |") == 30
    assert timeline.index("记录34") < timeline.index("记录05")
    assert "之前" not in timeline and "之后" not in timeline
    assert result["stats"]["learning_days"] == 1


def test_report_normal_submit_entry_and_top_five(client, db_session, report_data, monkeypatch):
    # 时间无关：报告区间覆盖到"今天"，避免测试在跨天后失败（旧写法固定 2026-11-09 会漏掉新事件）。
    monkeypatch.setattr(insights, "today", lambda: datetime.now().date().isoformat())
    subject, point, block = report_data
    block.questions = [{"id": "objective", "type": "single_choice", "stem": "变量是什么？",
                        "options": ["标签", "盒子"], "answer": "A", "knowledge_point_id": point.id}]
    for index in range(8):
        db_session.add(KnowledgePoint(subject_id=subject.id, name=f"薄弱{index}",
                                      understanding_status="没接触过", wrong_count=index + 1))
    db_session.commit()
    response = client.post(f"/api/learning/blocks/{block.id}/submit", json={
        "question_id": "objective", "answer": "A", "duration_ms": 12345, "idempotency_key": "report-real-submit",
    })
    assert response.status_code == 200, response.text
    result = client.get("/api/learning/report", params={"subject_id": subject.id, "since": "2026-11-01"}).json()
    assert result["stats"]["answered"] == 5
    assert result["stats"]["duration_ms"] == 582345
    weak = result["markdown"].split("## 薄弱点")[1].split("## 练习记录")[0]
    assert weak.count("- 薄弱") == 5
    assert weak.index("薄弱7") < weak.index("薄弱3")
    assert "薄弱2" not in weak


def test_report_linked_attempt_across_midnight_is_not_counted_twice(client, db_session, report_data):
    subject, _, block = report_data
    attempt = BlockAttempt(block_id=block.id, correct=False, duration_ms=90000,
                           created_at=datetime(2026, 10, 31, 15, 59, 59))
    db_session.add(attempt)
    db_session.flush()
    db_session.add(LearningEvent(subject_id=subject.id, block_id=block.id, kind="practice", correct=None,
                                detail={"attempt_id": attempt.id}, duration_ms=90000,
                                created_at=datetime(2026, 10, 31, 16)))
    db_session.commit()
    previous = get_report(client, subject.id, since="2026-10-31", until="2026-10-31").json()
    current = get_report(client, subject.id, since="2026-11-01", until="2026-11-01").json()
    assert previous["stats"]["answered"] == 0
    assert previous["stats"]["duration_ms"] == 0
    assert current["stats"]["answered"] == 1
    assert current["stats"]["pending"] == 1
    assert current["stats"]["duration_ms"] == 90000
