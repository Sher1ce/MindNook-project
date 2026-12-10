import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pytest
from sqlalchemy import select

from app import db
from app.config import get_settings
from app.llm import FakeLLM
from app.models import Course, CourseLesson, LearningEvent, LectureBlock, Subject
from app.services.review import retention


class FakeRetentionLLM(FakeLLM):
    def __init__(self):
        self.payloads = []
        self.response = None

    def chat(self, messages, **kwargs):
        assert kwargs["json_mode"] is True
        assert "延迟复测判定" in messages[0]["content"]
        payload = json.loads(messages[1]["content"])
        self.payloads.append(payload)
        if self.response is not None:
            return self.response
        correct = payload["answer"] == "变量是对象的标签"
        return json.dumps({"correct": correct,
                           "feedback": "抓住了标签与对象的关系。" if correct else "请回看变量与对象的关系。"})


@pytest.fixture
def llm(monkeypatch):
    fake = FakeRetentionLLM()
    monkeypatch.setattr(retention, "get_llm", lambda: fake)
    return fake


@pytest.fixture
def blocks(db_session):
    rows = []
    for user, title in [("local", "Python"), ("local", "其他学科"), ("other", "私有学科")]:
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
        rows.append({"block_id": block.id, "subject_id": subject.id})
    db_session.commit()
    return rows


def schedule(client, block, question="变量是什么？", days=0):
    response = client.post("/api/retention/check", json={
        "block_id": block["block_id"], "question": question, "due_in_days": days,
    })
    assert response.status_code == 200, response.text
    return response.json()


def test_default_schedule_and_pending_idempotency(client, blocks, monkeypatch):
    # models.now() advances monotonically within a Windows clock tick; compare
    # the default delay against the same fixed service clock, not raw wall time.
    clock = datetime(2026, 11, 9, 10)
    monkeypatch.setattr(retention, "now", lambda: clock)
    body = {"block_id": blocks[0]["block_id"], "question": "  变量是什么？  "}
    first = client.post("/api/retention/check", json=body)
    assert first.status_code == 200, first.text
    event = first.json()
    due = datetime.fromisoformat(event["due_at"])
    assert due == (clock + timedelta(days=3)).replace(tzinfo=timezone.utc)
    assert schedule(client, blocks[0], days=9) == event
    assert client.get("/api/retention/due").json() == []
    with db.SessionLocal() as session:
        rows = list(session.scalars(select(LearningEvent)))
        assert len(rows) == 1
        assert rows[0].kind == "check"
        assert rows[0].user_id == "local"
        assert rows[0].subject_id == blocks[0]["subject_id"]
        assert rows[0].detail == {"question": "变量是什么？", "answer": None, "correct": None,
                                  "due_at": event["due_at"], "block_id": blocks[0]["block_id"]}
    assert schedule(client, blocks[0], question="类型可以改变吗？", days=3) != event


def test_due_filter_subject_time_and_timezone(client, blocks, monkeypatch):
    clock = datetime(2026, 11, 9, 10)
    monkeypatch.setattr(retention, "now", lambda: clock)
    future = schedule(client, blocks[0], days=1)
    ready = schedule(client, blocks[0], question="现在复测", days=0)
    other_subject = schedule(client, blocks[1], days=0)
    with db.SessionLocal() as session:
        row = session.get(LearningEvent, ready["event_id"])
        row.detail = {**row.detail, "due_at": "2026-11-09T18:00:00+08:00"}
        session.add(LearningEvent(kind="check", block_id=blocks[0]["block_id"], detail={"due_at": "bad"}))
        session.commit()
    due = client.get("/api/retention/due").json()
    assert {item["event_id"] for item in due} == {ready["event_id"], other_subject["event_id"]}
    assert set(due[0]) == {"event_id", "block_id", "question", "due_at"}
    filtered = client.get("/api/retention/due", params={"subject_id": blocks[0]["subject_id"]})
    assert [item["event_id"] for item in filtered.json()] == [ready["event_id"]]
    monkeypatch.setattr(retention, "now", lambda: clock + timedelta(days=1))
    assert future["event_id"] in {item["event_id"] for item in client.get("/api/retention/due").json()}


@pytest.mark.parametrize("answer,correct,action", [
    ("变量是对象的标签", True, "本次复测通过"), ("变量是固定类型的盒子", False, "建议回看块"),
])
def test_submit_grade_persistence_and_retry(client, blocks, llm, answer, correct, action):
    check = schedule(client, blocks[0])
    with db.SessionLocal() as session:
        event = session.get(LearningEvent, check["event_id"])
        event.knowledge_point_id = "optional-kp"
        session.commit()
    path = f"/api/retention/{check['event_id']}/answer"
    response = client.post(path, json={"answer": answer})
    assert response.status_code == 200, response.text
    assert response.json()["correct"] is correct
    assert set(response.json()) == {"correct", "feedback"}
    assert response.json()["feedback"]
    assert client.get("/api/retention/due").json() == []
    assert client.post(path, json={"answer": "重试不同的答案"}).json() == response.json()
    assert len(llm.payloads) == 1
    assert llm.payloads[0]["question"] == "变量是什么？"
    assert "变量是对象的标签" in llm.payloads[0]["content_md"]
    with db.SessionLocal() as session:
        result = session.scalar(select(LearningEvent).where(LearningEvent.kind == "retention"))
        assert result.correct is correct
        assert result.user_id == "local"
        assert result.subject_id == blocks[0]["subject_id"]
        assert result.knowledge_point_id == "optional-kp"
        assert result.detail["knowledge_point_id"] == "optional-kp"
        assert result.detail["check_event_id"] == check["event_id"]
        assert result.detail["answer"] == answer
        assert result.detail["due_at"] == check["due_at"]
        assert result.detail["next_action"] == action
        assert retention.submit_retention(session, check["event_id"], answer)["next_action"] == action
        assert len(list(session.scalars(select(LearningEvent)))) == 2
    # 完成后允许为同一个问题安排下一次复测。
    assert schedule(client, blocks[0], days=3)["event_id"] != check["event_id"]


def test_isolation_for_blocks_events_subjects_and_completion(client, blocks, llm, monkeypatch):
    check = schedule(client, blocks[0])
    assert client.post("/api/retention/check", json={
        "block_id": blocks[2]["block_id"], "question": "偷看",
    }).status_code == 404
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get("/api/retention/due").json() == []
    assert client.get("/api/retention/due", params={"subject_id": blocks[0]["subject_id"]}).status_code == 404
    assert client.post(f"/api/retention/{check['event_id']}/answer", json={"answer": "偷答"}).status_code == 404
    # 即使他人事件引用同一个源事件，也不能隐藏本人的到期排期。
    with db.SessionLocal() as session:
        session.add(LearningEvent(user_id="other", kind="retention", detail={"check_event_id": check["event_id"]}))
        session.commit()
    foreign = schedule(client, blocks[2])
    monkeypatch.setattr(get_settings(), "default_user_id", "local")
    assert [row["event_id"] for row in client.get("/api/retention/due").json()] == [check["event_id"]]
    assert client.post(f"/api/retention/{foreign['event_id']}/answer", json={"answer": "偷答"}).status_code == 404
    assert llm.payloads == []


def test_early_missing_and_noncheck_submission(client, blocks, llm):
    check = schedule(client, blocks[0], days=1)
    assert client.post(f"/api/retention/{check['event_id']}/answer", json={"answer": "答案"}).status_code == 409
    assert client.post("/api/retention/missing/answer", json={"answer": "答案"}).status_code == 404
    with db.SessionLocal() as session:
        row = LearningEvent(kind="retention", block_id=blocks[0]["block_id"])
        session.add(row)
        session.commit()
        identifier = row.id
    assert client.post(f"/api/retention/{identifier}/answer", json={"answer": "答案"}).status_code == 404
    assert llm.payloads == []


@pytest.mark.parametrize("raw", ['{"correct":"false","feedback":"内容"}', '{"correct":true}',
                                 '{"correct":true,"feedback":"  "}', 'not JSON'])
def test_invalid_llm_result_keeps_check_pending(client, blocks, llm, raw):
    check = schedule(client, blocks[0])
    llm.response = raw
    response = client.post(f"/api/retention/{check['event_id']}/answer", json={"answer": "答案"})
    assert response.status_code == 502, response.text
    assert [row["event_id"] for row in client.get("/api/retention/due").json()] == [check["event_id"]]
    with db.SessionLocal() as session:
        assert list(session.scalars(select(LearningEvent).where(LearningEvent.kind == "retention"))) == []


@pytest.mark.parametrize("patch", [{"question": "  "}, {"due_in_days": -1}, {"due_in_days": 1.5},
                                    {"due_in_days": True}, {"due_in_days": 36501}])
def test_invalid_schedule(client, blocks, patch):
    body = {"block_id": blocks[0]["block_id"], "question": "问题", **patch}
    assert client.post("/api/retention/check", json=body).status_code == 422


def test_blank_answer(client, blocks, llm):
    check = schedule(client, blocks[0])
    assert client.post(f"/api/retention/{check['event_id']}/answer", json={"answer": " \n "}).status_code == 422
    assert llm.payloads == []


def test_concurrent_schedule_unique_event(client, blocks, monkeypatch):
    barrier, save = Barrier(2), retention._save

    def synchronized_save(session, event):
        barrier.wait(timeout=10)
        return save(session, event)

    monkeypatch.setattr(retention, "_save", synchronized_save)

    def work(_):
        with db.SessionLocal() as session:
            return retention.schedule_check(session, blocks[0]["block_id"], "并发问题", 3)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(work, range(2)))
    assert results[0] == results[1]
    with db.SessionLocal() as session:
        assert len(list(session.scalars(select(LearningEvent)))) == 1


def test_concurrent_submission_unique_result(client, blocks, llm, monkeypatch):
    check = schedule(client, blocks[0])
    barrier, save = Barrier(2), retention._save

    def synchronized_save(session, event):
        barrier.wait(timeout=10)
        return save(session, event)

    monkeypatch.setattr(retention, "_save", synchronized_save)

    def work(_):
        with db.SessionLocal() as session:
            return retention.submit_retention(session, check["event_id"], "变量是对象的标签")

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(work, range(2)))
    assert results[0] == results[1]
    with db.SessionLocal() as session:
        assert len(list(session.scalars(select(LearningEvent).where(LearningEvent.kind == "retention")))) == 1
