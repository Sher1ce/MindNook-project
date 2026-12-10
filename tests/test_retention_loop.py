"""错题自动排复测与复测概览的闭环测试。"""
import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import db
from app.config import get_settings
from app.llm import FakeLLM
from app.models import Course, CourseLesson, KnowledgePoint, LearningEvent, LectureBlock, Subject, now
from app.services.review import retention


class FakeLoopLLM(FakeLLM):
    """复测判分：答案含“标签”即通过，便于断言 summary 的通过率。"""

    def __init__(self):
        self.payloads = []

    def chat(self, messages, **kwargs):
        assert kwargs["json_mode"] is True
        payload = json.loads(messages[1]["content"])
        self.payloads.append(payload)
        correct = "标签" in payload["answer"]
        return json.dumps({"correct": correct,
                           "feedback": "抓住了标签与对象的关系。" if correct else "请回看变量与对象的关系。"},
                          ensure_ascii=False)


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLoopLLM()
    monkeypatch.setattr(retention, "get_llm", lambda: fake)
    return fake


@pytest.fixture
def blocks(db_session):
    rows = {}
    for key, user, title in [("a1", "local", "Python"), ("a2", "local", "Python 进阶"),
                             ("b1", "local", "其他学科"), ("private", "other", "私有学科")]:
        subject = Subject(user_id=user, name=title)
        db_session.add(subject)
        db_session.flush()
        course = Course(user_id=user, subject_id=subject.id, title=title)
        db_session.add(course)
        db_session.flush()
        lesson = CourseLesson(user_id=user, course_id=course.id, title="变量", order_index=0)
        db_session.add(lesson)
        db_session.flush()
        block = LectureBlock(course_id=course.id, lesson_id=lesson.id, title="变量",
                             content_md="变量是对象的标签，可以指向不同类型的对象。")
        db_session.add(block)
        db_session.flush()
        rows[key] = {"block_id": block.id, "subject_id": subject.id}
    point = KnowledgePoint(user_id="local", subject_id=rows["a1"]["subject_id"], name="变量")
    db_session.add(point)
    db_session.commit()
    rows["point_id"] = point.id
    return rows


def from_wrong(client, block, **extra):
    body = {"block_id": block["block_id"], "question": "变量是什么？", **extra}
    response = client.post("/api/retention/from-wrong", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_from_wrong_schedules_three_days_and_is_idempotent(client, blocks):
    before = datetime.now(timezone.utc)
    first = from_wrong(client, blocks["a1"], question_id="q1",
                       knowledge_point_id=blocks["point_id"])
    assert first["scheduled"] is True
    assert first["reason"] is None
    due = datetime.fromisoformat(first["due_at"])
    # models.now() 为低精度时钟做严格递增补偿，可能比 datetime.now() 快几微秒；
    # 上限留 1 秒容差，仍能验证“约三天后”而非精确到微秒。
    assert before + timedelta(days=3) <= due <= datetime.now(timezone.utc) + timedelta(days=3, seconds=1)
    # 同来源题+知识点重复触发只排一次。
    second = from_wrong(client, blocks["a1"], question_id="q1",
                        knowledge_point_id=blocks["point_id"])
    assert second == first
    # 已到期但还没作答的排期同样复用，不重复堆一条。
    with db.SessionLocal() as session:
        row = session.get(LearningEvent, first["event_id"])
        row.detail = {**row.detail, "due_at": (now() - timedelta(minutes=1)).isoformat()}
        session.commit()
    overdue = from_wrong(client, blocks["a1"], question_id="q1",
                         knowledge_point_id=blocks["point_id"])
    assert overdue["event_id"] == first["event_id"]
    assert overdue["due_at"] != first["due_at"]
    # 不同来源题、不同知识点分别排期。
    other_question = from_wrong(client, blocks["a1"], question_id="q2",
                                knowledge_point_id=blocks["point_id"])
    assert other_question["event_id"] != first["event_id"]
    with db.SessionLocal() as session:
        rows = list(session.scalars(select(LearningEvent).where(LearningEvent.kind == "check")))
        assert len(rows) == 2
        row = session.get(LearningEvent, first["event_id"])
        assert row.user_id == "local"
        assert row.subject_id == blocks["a1"]["subject_id"]
        assert row.block_id == blocks["a1"]["block_id"]
        assert row.question_id == "q1"
        assert row.knowledge_point_id == blocks["point_id"]
        assert row.detail["source"] == "wrong_answer"
        assert row.detail["question"] == "变量是什么？"
        assert row.detail["answer"] is None and row.detail["correct"] is None
    due = client.get("/api/retention/due").json()
    assert [item["event_id"] for item in due] == [first["event_id"]]
    summary = client.get("/api/retention/summary").json()
    assert summary["due_today"] == 1
    assert summary["scheduled_total"] == 2


def test_from_wrong_derives_question_and_skips_unusable_sources(client, blocks, db_session):
    block = db_session.get(LectureBlock, blocks["a1"]["block_id"])
    block.questions = [{"id": "q1", "stem": "块内题干：变量指向什么？"}]
    db_session.commit()
    derived = client.post("/api/retention/from-wrong", json={
        "block_id": blocks["a1"]["block_id"], "question_id": "q1",
    }).json()
    assert derived["scheduled"] is True
    with db.SessionLocal() as session:
        row = session.get(LearningEvent, derived["event_id"])
        assert row.detail["question"] == "块内题干：变量指向什么？"
    # 无块/无题目时不排期，也不写事件。
    assert client.post("/api/retention/from-wrong", json={}).json() == {
        "scheduled": False, "reason": "missing_block", "event_id": None, "due_at": None,
    }
    assert client.post("/api/retention/from-wrong", json={
        "block_id": blocks["b1"]["block_id"],
    }).json()["reason"] == "missing_question"
    # 他人讲义块、伪造学科都不能排期。
    assert client.post("/api/retention/from-wrong", json={
        "block_id": blocks["private"]["block_id"], "question": "偷看",
    }).status_code == 404
    assert client.post("/api/retention/from-wrong", json={
        "block_id": blocks["a1"]["block_id"], "question": "题目",
        "subject_id": blocks["private"]["subject_id"],
    }).status_code == 404
    with db.SessionLocal() as session:
        assert len(list(session.scalars(select(LearningEvent)))) == 1


def test_summary_due_and_scheduled_filters(client, blocks, monkeypatch):
    for block, days in ((blocks["a1"], 0), (blocks["a2"], 1), (blocks["b1"], 0)):
        response = client.post("/api/retention/check", json={
            "block_id": block["block_id"], "question": "变量是什么？", "due_in_days": days,
        })
        assert response.status_code == 200, response.text
    summary = client.get("/api/retention/summary").json()
    assert summary["due_today"] == 2
    assert summary["scheduled_total"] == 3
    assert set(summary) == {"due_today", "scheduled_total", "passed_rate_7d", "failed_recent"}
    assert summary["passed_rate_7d"] is None
    assert summary["failed_recent"] == []
    scoped = client.get("/api/retention/summary",
                        params={"subject_id": blocks["a1"]["subject_id"]}).json()
    assert scoped["due_today"] == 1
    assert scoped["scheduled_total"] == 1
    # 用户隔离：他人看不到排期，也不能查询本人学科。
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    other = client.get("/api/retention/summary").json()
    assert other == {"due_today": 0, "scheduled_total": 0,
                     "passed_rate_7d": None, "failed_recent": []}
    assert client.get("/api/retention/summary",
                      params={"subject_id": blocks["a1"]["subject_id"]}).status_code == 404
    monkeypatch.setattr(get_settings(), "default_user_id", "local")
    assert len(client.get("/api/retention/due").json()) == 2


def test_summary_rates_failed_recent_and_fake_llm_grading(client, blocks, llm):
    scheduled = from_wrong(client, blocks["a1"], question_id="q1",
                           knowledge_point_id=blocks["point_id"])
    with db.SessionLocal() as session:
        row = session.get(LearningEvent, scheduled["event_id"])
        row.detail = {**row.detail, "due_at": (now() - timedelta(minutes=1)).isoformat()}
        session.commit()
    assert client.get("/api/retention/summary").json()["due_today"] == 1
    answer = client.post(f"/api/retention/{scheduled['event_id']}/answer",
                         json={"answer": "变量是对象的标签"})
    assert answer.status_code == 200, answer.text
    assert answer.json()["correct"] is True
    assert llm.payloads[0]["question"] == "变量是什么？"
    passed = client.get("/api/retention/summary").json()
    assert passed["due_today"] == 0
    assert passed["passed_rate_7d"] == 100.0
    assert passed["failed_recent"] == []

    # 另排一题并答错：通过率、最近未过列表和 kind=retention 事件同步更新。
    retry = from_wrong(client, blocks["a1"], question_id="q2", knowledge_point_id=blocks["point_id"])
    with db.SessionLocal() as session:
        row = session.get(LearningEvent, retry["event_id"])
        row.detail = {**row.detail, "due_at": (now() - timedelta(minutes=1)).isoformat()}
        session.commit()
    assert client.post(f"/api/retention/{retry['event_id']}/answer",
                       json={"answer": "变量是固定盒子"}).json()["correct"] is False
    summary = client.get("/api/retention/summary").json()
    assert summary["due_today"] == 0
    assert summary["passed_rate_7d"] == 50.0
    assert [item["question"] for item in summary["failed_recent"]] == ["变量是什么？"]
    assert summary["failed_recent"][0]["event_id"]
    assert summary["failed_recent"][0]["due_at"].startswith("20")
    with db.SessionLocal() as session:
        events = list(session.scalars(select(LearningEvent).where(LearningEvent.kind == "retention")))
        assert len(events) == 2
        assert sum(event.correct is True for event in events) == 1
        assert events[0].detail["next_action"] in {"本次复测通过", "建议回看块"}


def test_summary_seven_day_window_and_isolation(client, blocks):
    with db.SessionLocal() as session:
        recent = LearningEvent(
            user_id="local", subject_id=blocks["a1"]["subject_id"], kind="retention",
            correct=False, created_at=now() - timedelta(days=2),
            detail={"question": "近期错题", "due_at": now().isoformat(), "correct": False},
        )
        stale = LearningEvent(
            user_id="local", subject_id=blocks["a1"]["subject_id"], kind="retention",
            correct=True, created_at=now() - timedelta(days=9),
            detail={"question": "过期记录", "due_at": now().isoformat(), "correct": True},
        )
        foreign = LearningEvent(
            user_id="other", subject_id=blocks["private"]["subject_id"], kind="retention",
            correct=False, created_at=now() - timedelta(days=1),
            detail={"question": "他人错题", "due_at": now().isoformat(), "correct": False},
        )
        session.add_all([recent, stale, foreign])
        session.commit()
    summary = client.get("/api/retention/summary").json()
    # 7 天窗口只统计近期记录：过期通过记录和他人记录都不参与。
    assert summary["passed_rate_7d"] == 0.0
    assert [(item["question"], item["event_id"]) for item in summary["failed_recent"]] == [
        ("近期错题", recent.id)]
    assert summary["scheduled_total"] == 0
