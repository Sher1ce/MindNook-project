"""T40 学习闭环 MVP：助教人设卡片、讲义块拆分、作答幂等与学习事件。"""
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import db
from app.config import get_settings
from app.models import (
    BlockAttempt, Course, CourseLesson, LearningEvent, LectureBlock, Subject,
    SubjectAssistant, now,
)

DEFAULT_STYLE = {"detail": "detailed", "answer_policy": "no_direct",
                 "practice_mode": "interleaved"}

LESSON_MD = """# 第一课 变量

## 变量是标签

Python 的变量不是盒子，而是贴在对象上的标签。

### 类型是动态的

同一个名字可以先后指向整数和字符串。
"""


@pytest.fixture
def setup(db_session):
    subject = Subject(user_id="local", name="Python 入门")
    db_session.add(subject)
    db_session.flush()
    course = Course(user_id="local", subject_id=subject.id, title="红岩 Python",
                    total_lessons=3)
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, order_index=1,
                          title="变量", content_md=LESSON_MD)
    plain = CourseLesson(user_id="local", course_id=course.id, order_index=2,
                         title="长文", content_md="字" * 1700)
    empty = CourseLesson(user_id="local", course_id=course.id, order_index=3,
                         title="空课", content_md="")
    db_session.add_all([lesson, plain, empty])
    db_session.commit()
    return {
        "subject_id": subject.id, "course_id": course.id,
        "lesson_id": lesson.id, "plain_lesson_id": plain.id,
        "empty_lesson_id": empty.id,
    }


def block_path(setup, lesson_id=None):
    return (f"/api/courses/{setup['course_id']}/lessons/"
            f"{lesson_id or setup['lesson_id']}/blocks")


def make_blocks(client, setup, lesson_id=None):
    response = client.post(block_path(setup, lesson_id))
    assert response.status_code == 200, response.text
    return response.json()


def test_assistant_defaults_and_version_increment(client, setup):
    path = f"/api/subjects/{setup['subject_id']}/assistant"
    initial = client.get(path)
    assert initial.status_code == 200, initial.text
    body = initial.json()
    assert body["subject_id"] == setup["subject_id"]
    assert body["persona"] == ""
    assert body["contract"] == ""
    assert body["style"] == DEFAULT_STYLE
    assert body["version"] == 1
    assert body["updated_at"]

    updated = client.put(path, json={
        "persona": "老周，先问思路再讲",
        "style": {"practice_mode": "strict"},
        "contract": "每次先提示，不直接给答案",
    })
    assert updated.status_code == 200, updated.text
    saved = updated.json()
    assert saved["version"] == 2
    assert saved["persona"] == "老周，先问思路再讲"
    assert saved["contract"] == "每次先提示，不直接给答案"
    assert saved["style"] == {**DEFAULT_STYLE, "practice_mode": "strict"}

    # PUT 为部分更新：未传字段保持原值，但版本仍递增。
    partial = client.put(path, json={"contract": "每段 10 分钟"})
    assert partial.status_code == 200
    assert partial.json()["version"] == 3
    assert partial.json()["persona"] == "老周，先问思路再讲"
    assert partial.json()["style"]["practice_mode"] == "strict"
    assert partial.json()["contract"] == "每段 10 分钟"

    assert client.get(path).json() == partial.json()
    with db.SessionLocal() as session:
        row = session.get(SubjectAssistant, setup["subject_id"])
        assert row.version == 3
        assert row.user_id == "local"


def test_assistant_is_isolated_per_user(client, setup, monkeypatch):
    path = f"/api/subjects/{setup['subject_id']}/assistant"
    assert client.get(path).status_code == 200
    monkeypatch.setattr(get_settings(), "default_user_id", "intruder")
    assert client.get(path).status_code == 404
    assert client.put(path, json={"persona": "偷看"}).status_code == 404
    monkeypatch.setattr(get_settings(), "default_user_id", "local")
    body = client.get(path).json()
    assert body["persona"] == ""
    assert body["version"] == 1


def test_blocks_split_by_headings_and_are_idempotent(client, setup):
    blocks = make_blocks(client, setup)
    assert [block["title"] for block in blocks] == ["变量是标签", "类型是动态的"]
    assert [block["order_index"] for block in blocks] == [0, 1]
    assert "Python 的变量不是盒子" in blocks[0]["content_md"]
    assert "同一个名字可以先后指向" in blocks[1]["content_md"]
    assert "###" not in blocks[0]["content_md"]
    assert all(block["questions"] == [] for block in blocks)
    assert all(block["source_doc_ids"] == [] for block in blocks)
    assert all(block["version"] == 1 and block["status"] == "ready" for block in blocks)
    assert all(block["course_id"] == setup["course_id"] for block in blocks)
    assert all(block["lesson_id"] == setup["lesson_id"] for block in blocks)
    assert blocks[0]["created_at"]

    again = client.post(block_path(setup))
    assert again.status_code == 200
    assert again.json() == blocks
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(LectureBlock)) == 2


def test_blocks_without_headings_split_every_800_chars(client, setup):
    blocks = make_blocks(client, setup, setup["plain_lesson_id"])
    assert [block["order_index"] for block in blocks] == [0, 1, 2]
    lengths = [len(block["content_md"]) for block in blocks]
    assert lengths == [800, 800, 100]
    assert "".join(block["content_md"] for block in blocks) == "字" * 1700
    assert blocks[0]["title"] == "长文（1/3）"
    assert blocks[2]["title"] == "长文（3/3）"


def test_empty_lesson_generates_no_blocks(client, setup):
    assert make_blocks(client, setup, setup["empty_lesson_id"]) == []
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(LectureBlock)) == 0


def test_get_block_and_cross_user_404(client, setup, monkeypatch):
    block = make_blocks(client, setup)[0]
    path = f"/api/learning/blocks/{block['id']}"
    response = client.get(path)
    assert response.status_code == 200, response.text
    assert response.json()["content_md"] == block["content_md"]
    assert client.get("/api/learning/blocks/not-found").status_code == 404

    monkeypatch.setattr(get_settings(), "default_user_id", "intruder")
    assert client.get(path).status_code == 404


def test_submit_pending_writes_attempt_and_event_in_one_transaction(client, setup):
    block = make_blocks(client, setup)[0]
    response = client.post(f"/api/learning/blocks/{block['id']}/submit", json={
        "answer": "变量是贴在对象上的标签", "used_hint": True, "duration_ms": 1200,
    })
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["correct"] is None
    assert result["feedback"] == "已记录，等待批改"
    assert result["attempt_id"] and result["event_id"]

    with db.SessionLocal() as session:
        attempt = session.get(BlockAttempt, result["attempt_id"])
        event = session.get(LearningEvent, result["event_id"])
        assert attempt.block_id == block["id"]
        assert attempt.user_id == "local"
        assert attempt.answer == "变量是贴在对象上的标签"
        assert attempt.used_hint is True
        assert attempt.duration_ms == 1200
        assert event.kind == "practice"
        assert event.user_id == "local"
        assert event.subject_id == setup["subject_id"]
        assert event.block_id == block["id"]
        assert event.correct is None
        assert event.score is None
        assert event.duration_ms == 1200
        assert event.detail["attempt_id"] == attempt.id
        assert event.detail["graded"] is False

    events = client.get(f"/api/learning/events?subject_id={setup['subject_id']}").json()["items"]
    assert [item["id"] for item in events] == [result["event_id"]]


def test_submit_idempotency_key_returns_existing_event(client, setup):
    block = make_blocks(client, setup)[0]
    path = f"/api/learning/blocks/{block['id']}/submit"
    first = client.post(path, json={
        "answer": "第一次作答", "idempotency_key": "attempt-key-1",
    })
    assert first.status_code == 200, first.text
    second = client.post(path, json={
        "answer": "网络重试的第二次作答", "idempotency_key": "attempt-key-1",
    })
    assert second.status_code == 200, second.text
    assert second.json() == first.json()
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(BlockAttempt)) == 1
        assert session.scalar(select(func.count()).select_from(LearningEvent)) == 1


def test_submit_reuses_question_grading_when_id_matches(client, setup):
    block = make_blocks(client, setup)[0]
    with db.SessionLocal() as session:
        row = session.get(LectureBlock, block["id"])
        row.questions = [{
            "id": "q-variable", "type": "single_choice", "stem": "变量是什么？",
            "options": ["盒子", "标签"], "answer": "标签",
            "explanation": "变量是贴在对象上的标签",
        }]
        session.commit()

    path = f"/api/learning/blocks/{block['id']}/submit"
    right = client.post(path, json={"answer": "标签", "question_id": "q-variable"})
    assert right.status_code == 200, right.text
    assert right.json()["correct"] is True
    assert right.json()["feedback"] == "变量是贴在对象上的标签"

    wrong = client.post(path, json={"answer": "盒子", "question_id": "q-variable"})
    assert wrong.json()["correct"] is False
    assert wrong.json()["question_id"] == "q-variable"

    unmatched = client.post(path, json={"answer": "随便", "question_id": "q-unknown"})
    assert unmatched.json()["correct"] is None
    assert unmatched.json()["feedback"] == "已记录，等待批改"

    with db.SessionLocal() as session:
        events = list(session.scalars(select(LearningEvent).order_by(
            LearningEvent.created_at, LearningEvent.id)))
        assert [event.correct for event in events] == [True, False, None]
        assert [event.score for event in events] == [1.0, 0.0, None]


def test_submit_cross_user_is_404_and_writes_nothing(client, setup, monkeypatch):
    block = make_blocks(client, setup)[0]
    monkeypatch.setattr(get_settings(), "default_user_id", "intruder")
    path = f"/api/learning/blocks/{block['id']}/submit"
    assert client.post(path, json={"answer": "偷答"}).status_code == 404
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(BlockAttempt)) == 0
        assert session.scalar(select(func.count()).select_from(LearningEvent)) == 0


def test_events_create_filter_order_and_user_isolation(client, setup):
    subject_id = setup["subject_id"]
    with db.SessionLocal() as session:
        other = Subject(user_id="local", name="高等数学")
        session.add(other)
        session.commit()
        other_subject_id = other.id
        # 其他用户的事件不能出现在当前用户的档案里。
        session.add(LearningEvent(user_id="other", subject_id=subject_id,
                                  kind="note", detail={"secret": True}))
        session.commit()

    first = client.post("/api/learning/events", json={
        "kind": "note", "subject_id": subject_id, "detail": {"title": "第一条笔记"},
    })
    assert first.status_code == 200, first.text
    assert first.json()["kind"] == "note"
    assert first.json()["detail"] == {"title": "第一条笔记"}

    second = client.post("/api/learning/events", json={
        "kind": "summary", "subject_id": other_subject_id, "detail": {"title": "小结"},
    })
    assert second.status_code == 200, second.text

    # 固定时间戳，保证列表倒序断言不受同一微秒内写入影响。
    with db.SessionLocal() as session:
        older = session.get(LearningEvent, first.json()["id"])
        newer = session.get(LearningEvent, second.json()["id"])
        newer.created_at = now()
        older.created_at = newer.created_at - timedelta(seconds=10)
        session.commit()

    filtered = client.get(f"/api/learning/events?subject_id={subject_id}")
    assert filtered.status_code == 200
    assert [item["id"] for item in filtered.json()["items"]] == [first.json()["id"]]

    everything = client.get("/api/learning/events")
    assert [item["id"] for item in everything.json()["items"]] == [
        second.json()["id"], first.json()["id"],
    ]
    assert client.get("/api/learning/events?limit=1").json()["items"][0]["id"] == second.json()["id"]


def test_event_validation_and_cross_user_404(client, setup, monkeypatch):
    subject_id = setup["subject_id"]
    assert client.post("/api/learning/events", json={
        "kind": "practice", "subject_id": subject_id, "detail": {},
    }).status_code == 422
    assert client.post("/api/learning/events", json={
        "kind": "note", "subject_id": "not-found", "detail": {},
    }).status_code == 404

    block = make_blocks(client, setup)[0]
    monkeypatch.setattr(get_settings(), "default_user_id", "intruder")
    assert client.post("/api/learning/events", json={
        "kind": "note", "subject_id": subject_id, "detail": {},
    }).status_code == 404
    monkeypatch.setattr(get_settings(), "default_user_id", "local")
    assert client.post("/api/learning/events", json={
        "kind": "note", "subject_id": subject_id, "block_id": block["id"], "detail": {},
    }).status_code == 200
    monkeypatch.setattr(get_settings(), "default_user_id", "intruder")
    assert client.post("/api/learning/events", json={
        "kind": "note", "subject_id": subject_id, "block_id": block["id"], "detail": {},
    }).status_code == 404


def test_init_db_is_repeatable_with_learning_tables(client, setup):
    db.init_db()
    db.init_db()
    blocks = make_blocks(client, setup)
    assert len(blocks) == 2
    assert client.get(f"/api/learning/blocks/{blocks[0]['id']}").status_code == 200
