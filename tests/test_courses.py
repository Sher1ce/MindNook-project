"""T32 S2 课程生成：大纲/课时、CRUD、练习判分、进度、级联、隔离与 tutor 上下文。"""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import anyio
import pytest
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app import db, router_courses
from app.config import get_settings
from app.llm import FakeLLM, LLMError
from app.models import Chunk, Course, CourseLesson, Document, Quiz, QuizAttempt, now
from app.schemas import CourseGenerateIn, CourseTutorIn
from app.services import courses, research

TUTOR_ANSWER = """## 考查要点
本题主要考查本课核心公式的适用条件，需要掌握公式成立的前提。
知识点归类：本课核心概念、公式适用条件

## 解题思路
1. 回顾公式定义。
2. 代入题目条件。
3. 检查适用前提并得出结论。

## 关键点
公式只在满足前提时成立。

## 步骤1：写出公式
核心公式为 $a^2+b^2=c^2$。[通用]

## 步骤2：对照条件
按本课目标检查适用条件是否满足。[通用]

## 答案
公式在直角三角形中成立。[通用]

## 易错点
忽略适用条件。
"""


def generate_course(client, document, **overrides):
    payload = {"document_ids": [document["id"]], "goal": "掌握应力集中", **overrides}
    response = client.post("/api/courses/generate", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def parse_events(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    events = []
    for block in response.text.split("\n\n"):
        if not block.strip():
            continue
        name, payload = None, []
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[len("event: "):]
            elif line.startswith("data: "):
                payload.append(line[len("data: "):])
        assert name is not None
        events.append((name, json.loads("\n".join(payload))))
    return events


def deltas(events):
    return "".join(data["text"] for name, data in events if name == "delta")


def single(events, name):
    values = [data for event, data in events if event == name]
    assert len(values) == 1, (name, values)
    return values[0]


def test_generate_course_outline_and_lessons(client, document):
    data = generate_course(client, document)
    assert data["id"] and data["title"]
    assert data["goal"] == "掌握应力集中"
    # 默认 8 学时 → 6 课；全部课时都有目标、Markdown 讲义与公式。
    assert data["total_lessons"] == len(data["lessons"]) == 6
    assert data["status"] == "draft" and data["percent"] == 0
    assert data["source_document_ids"] == [document["id"]]
    for index, lesson in enumerate(data["lessons"], 1):
        assert lesson["order_index"] == index
        assert lesson["course_id"] == data["id"]
        assert lesson["status"] == "not_started"
        assert lesson["objectives"] and all(lesson["objectives"])
        assert lesson["content_md"].startswith("# ")
        assert "$" in lesson["content_md"]
        assert lesson["estimated_minutes"] == 80  # 8 小时 × 60 / 6 课
        assert lesson["quiz_id"] is None
    listing = client.get("/api/courses").json()
    assert [item["id"] for item in listing] == [data["id"]]
    assert listing[0]["total_lessons"] == 6 and listing[0]["percent"] == 0


def test_generate_lesson_count_follows_duration(client, document):
    four = generate_course(client, document, duration_hours=4)
    twelve = generate_course(client, document, duration_hours=12)
    assert four["total_lessons"] == 4
    assert twelve["total_lessons"] == 8
    assert len(client.get("/api/courses").json()) == 2


def test_generate_with_subject(client, document):
    subject = client.post("/api/subjects", json={"name": "材料力学"}).json()
    data = generate_course(client, document, subject_id=subject["id"])
    assert data["subject_id"] == subject["id"]
    assert data["subject_name"] == "材料力学"
    assert client.get("/api/courses").json()[0]["subject_name"] == "材料力学"


def test_generate_rejects_missing_and_unknown_documents(client):
    missing = client.post("/api/courses/generate", json={"document_ids": []})
    assert missing.status_code == 422 and "资料" in missing.json()["detail"]
    unknown = client.post("/api/courses/generate", json={"document_ids": ["不存在"]})
    assert unknown.status_code == 404
    assert client.get("/api/courses").json() == []


def test_generate_failure_does_not_persist(client, document, monkeypatch):
    calls = []

    def broken(self, messages, **kwargs):
        calls.append(messages)
        return "{}"

    monkeypatch.setattr(FakeLLM, "chat", broken)
    response = client.post("/api/courses/generate", json={"document_ids": [document["id"]]})
    assert response.status_code == 502
    assert isinstance(response.json()["detail"], str) and response.json()["detail"]
    assert len(calls) == 2  # 大纲一次格式重试后失败
    assert client.get("/api/courses").json() == []


def test_generate_content_failure_does_not_persist(client, document, monkeypatch):
    original = FakeLLM.chat

    def flaky(self, messages, **kwargs):
        if "任务：课时内容" in messages[0]["content"]:
            return json.dumps({"lessons": []})
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", flaky)
    response = client.post("/api/courses/generate", json={"document_ids": [document["id"]]})
    assert response.status_code == 502
    assert client.get("/api/courses").json() == []


def test_generate_mismatched_lesson_count_does_not_persist(client, document, monkeypatch):
    original = FakeLLM.chat

    def short(self, messages, **kwargs):
        data = json.loads(original(self, messages, **kwargs))
        if "任务：课时内容" in messages[0]["content"]:
            data["lessons"] = data["lessons"][:2]
        return json.dumps(data, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", short)
    response = client.post("/api/courses/generate", json={"document_ids": [document["id"]]})
    assert response.status_code == 502
    assert client.get("/api/courses").json() == []


def test_patch_course_and_lesson(client, document):
    data = generate_course(client, document)
    course_id = data["id"]
    lesson_id = data["lessons"][0]["id"]
    patched = client.patch(f"/api/courses/{course_id}", json={
        "title": "应力集中精讲", "description": "面向期末的复习课", "goal": "两天内掌握",
    })
    assert patched.status_code == 200, patched.text
    assert patched.json()["title"] == "应力集中精讲"
    assert patched.json()["description"] == "面向期末的复习课"
    assert patched.json()["goal"] == "两天内掌握"
    # 未提供的字段保持不变。
    assert patched.json()["total_lessons"] == data["total_lessons"]

    edited = client.patch(f"/api/courses/{course_id}/lessons/{lesson_id}", json={
        "title": "改后课时", "objectives": ["目标一", "目标二"],
        "content_md": "# 改后正文\n\n公式 $E=mc^2$。",
    })
    assert edited.status_code == 200, edited.text
    assert edited.json()["title"] == "改后课时"
    assert edited.json()["objectives"] == ["目标一", "目标二"]
    assert edited.json()["content_md"].startswith("# 改后正文")
    detail = client.get(f"/api/courses/{course_id}").json()
    assert detail["lessons"][0]["title"] == "改后课时"
    assert detail["updated_at"] >= data["updated_at"]
    assert client.patch(f"/api/courses/{course_id}", json={"title": " "}).status_code == 422


def test_start_complete_and_progress(client, document):
    data = generate_course(client, document)
    course_id = data["id"]
    lessons = data["lessons"]

    started = client.post(f"/api/courses/{course_id}/lessons/{lessons[0]['id']}/start").json()
    assert started["lesson"]["status"] == "in_progress"
    assert started["progress"]["in_progress"] == 1
    assert started["progress"]["percent"] == 0
    assert client.get(f"/api/courses/{course_id}").json()["status"] == "active"
    assert client.get("/api/courses").json()[0]["status"] == "active"

    completed = client.post(f"/api/courses/{course_id}/lessons/{lessons[0]['id']}/complete",
                            json={"self_completed": True}).json()
    assert completed["lesson"]["status"] == "completed"
    assert completed["progress"]["completed"] == 1
    assert completed["progress"]["total"] == len(lessons)
    assert completed["progress"]["percent"] == round(100 / len(lessons), 1)
    assert completed["progress"]["next_lesson"]["id"] == lessons[1]["id"]
    assert client.get("/api/courses").json()[0]["completed_lessons"] == 1

    for lesson in lessons[1:]:
        response = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/complete", json={"self_completed": True})
        assert response.status_code == 200, response.text
    progress = client.get(f"/api/courses/{course_id}/progress").json()
    assert progress["completed"] == progress["total"] == len(lessons)
    assert progress["percent"] == 100.0
    assert progress["status"] == "completed"
    assert progress["next_lesson"] is None
    assert client.get(f"/api/courses/{course_id}").json()["status"] == "completed"


def test_complete_low_score_marks_needs_review(client, document):
    data = generate_course(client, document)
    course_id = data["id"]
    lesson = data["lessons"][0]
    quiz_id = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/exercise").json()["quiz_id"]
    with db.SessionLocal() as session:
        session.add(QuizAttempt(user_id="local", quiz_id=quiz_id, score=40))
        session.commit()
    result = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/complete",
                         json={"score": 40}).json()
    assert result["lesson"]["status"] == "needs_review"
    assert result["progress"]["needs_review"] == 1
    assert result["progress"]["completed"] == 0
    assert result["progress"]["percent"] == 0
    # 下一课建议先回到需复习的课时。
    assert result["progress"]["next_lesson"]["id"] == lesson["id"]
    still_review = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/complete",
                               json={"score": 85}).json()
    assert still_review["lesson"]["status"] == "needs_review"
    passed = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/master").json()
    assert passed["lesson"]["status"] == "completed"
    assert passed["progress"]["needs_review"] == 0
    assert passed["progress"]["percent"] == round(100 / len(data["lessons"]), 1)


def test_exercise_generates_quiz_and_supports_grading(client, document):
    data = generate_course(client, document)
    course_id = data["id"]
    lesson = data["lessons"][0]
    response = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/exercise")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["lesson_id"] == lesson["id"]
    quiz = body["quiz"]
    assert 3 <= len(quiz["questions"]) <= 5
    assert client.get(f"/api/courses/{course_id}").json()["lessons"][0]["quiz_id"] == quiz["id"]
    assert client.get(f"/api/quizzes/{quiz['id']}").status_code == 200

    answers = [{"question_id": question["id"],
                "answer": "A" if question["type"] == "single_choice" else "true"}
               for question in quiz["questions"]]
    submitted = client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": answers})
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["score"] == 100
    assert submitted.json()["correct_count"] == submitted.json()["total"] == len(quiz["questions"])
    assert client.get("/api/review/items").json() == []

    again = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/exercise")
    assert again.status_code == 200
    assert again.json()["quiz_id"] == quiz["id"]
    regenerated = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/exercise",
                              json={"regenerate": True, "expected_quiz_id": quiz["id"]})
    assert regenerated.status_code == 200
    assert regenerated.json()["quiz_id"] != quiz["id"]
    assert client.get(f"/api/quizzes/{quiz['id']}").status_code == 200


def test_delete_course_cascades_lessons_and_keeps_quiz(client, document):
    data = generate_course(client, document)
    course_id = data["id"]
    lesson = data["lessons"][0]
    quiz_id = client.post(
        f"/api/courses/{course_id}/lessons/{lesson['id']}/exercise"
    ).json()["quiz"]["id"]
    assert client.delete(f"/api/courses/{course_id}").json() == {"ok": True}
    assert client.get(f"/api/courses/{course_id}").status_code == 404
    with db.SessionLocal() as session:
        assert session.scalars(select(Course).where(Course.id == course_id)).all() == []
        assert session.scalars(select(CourseLesson).where(
            CourseLesson.course_id == course_id)).all() == []
    # quiz 与知识点不属于课程，级联删除不应波及。
    assert client.get(f"/api/quizzes/{quiz_id}").status_code == 200
    assert client.get(f"/api/documents/{document['id']}").status_code == 200
    assert client.get("/api/courses").json() == []


def test_user_isolation(client, document, monkeypatch):
    data = generate_course(client, document)
    course_id, lesson_id = data["id"], data["lessons"][0]["id"]
    other = "另一位用户"
    settings = get_settings()
    monkeypatch.setattr(settings, "default_user_id", other)
    assert client.get("/api/courses").json() == []
    assert client.get(f"/api/courses/{course_id}").status_code == 404
    assert client.patch(f"/api/courses/{course_id}", json={"title": "越权"}).status_code == 404
    assert client.delete(f"/api/courses/{course_id}").status_code == 404
    assert client.get(f"/api/courses/{course_id}/progress").status_code == 404
    assert client.post(
        f"/api/courses/{course_id}/lessons/{lesson_id}/start").status_code == 404
    assert client.post(
        f"/api/courses/{course_id}/lessons/{lesson_id}/exercise").status_code == 404
    assert client.post(f"/api/courses/{course_id}/tutor",
                       json={"lesson_id": lesson_id, "question": "越权问题"}).status_code == 404
    monkeypatch.setattr(settings, "default_user_id", "local")
    assert client.get(f"/api/courses/{course_id}").status_code == 200


def test_lesson_from_other_course_is_rejected(client, document):
    first = generate_course(client, document)
    second = generate_course(client, document)
    foreign_lesson = second["lessons"][0]["id"]
    path = f"/api/courses/{first['id']}/lessons/{foreign_lesson}"
    assert client.patch(path, json={"title": "串课"}).status_code == 404
    assert client.post(f"{path}/start").status_code == 404
    assert client.post(f"{path}/exercise").status_code == 404
    assert client.post(f"{path}/complete", json={}).status_code == 404
    assert client.post(f"{path}/master").status_code == 404
    assert client.post(f"/api/courses/{first['id']}/tutor", json={
        "lesson_id": foreign_lesson, "question": "test",
    }).status_code == 404


class RecordingTutorLLM:
    def __init__(self, answer=TUTOR_ANSWER):
        self.answer = answer
        self.messages = None

    def chat(self, messages, **kwargs):
        self.messages = messages
        return self.answer

    def chat_stream(self, messages, **kwargs):
        self.messages = messages
        for index in range(0, len(self.answer), 7):
            yield self.answer[index:index + 7]


def test_tutor_streams_with_course_context(client, document, monkeypatch):
    data = generate_course(client, document)
    lesson = data["lessons"][1]
    stub = RecordingTutorLLM()
    monkeypatch.setattr(research, "get_llm", lambda: stub)
    question = "这一课的核心公式怎么用？"
    response = client.post(f"/api/courses/{data['id']}/tutor",
                           json={"lesson_id": lesson["id"], "question": question})
    events = parse_events(response)
    assert [name for name, _ in events][0] == "stage"
    assert deltas(events) == TUTOR_ANSWER
    assert single(events, "meta")["mode_used"] == "tutor"
    assert single(events, "done")["lesson_id"] == lesson["id"]
    assert single(events, "citations")["citations"] == []
    system = stub.messages[0]["content"]
    assert "任务：解题辅导" in system
    assert data["title"] in system
    assert lesson["title"] in system
    assert lesson["objectives"][0] in system
    assert lesson["content_md"][:20] in system
    assert "本轮教学范围限定在课程" in system
    assert question not in system
    assert stub.messages[-1] == {"role": "user", "content": question}
    # 课程答疑不写入任何聊天会话。
    assert client.get("/api/chat/sessions").json() == []


def test_tutor_non_stream_fallback(client, document, monkeypatch):
    data = generate_course(client, document)
    lesson = data["lessons"][0]
    stub = RecordingTutorLLM()
    monkeypatch.setattr(research, "get_llm", lambda: stub)
    response = client.post(f"/api/courses/{data['id']}/tutor", json={
        "lesson_id": lesson["id"], "question": "公式怎么用？", "stream": False,
    })
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer"] == TUTOR_ANSWER
    assert body["citations"] == [] and body["web_citations"] == []
    assert body["mode_used"] == "tutor" and body["lesson_id"] == lesson["id"]
    assert data["title"] in stub.messages[0]["content"]


def test_tutor_unknown_lesson_and_llm_failure(client, document, monkeypatch):
    data = generate_course(client, document)
    assert client.post(f"/api/courses/{data['id']}/tutor",
                       json={"lesson_id": "不存在", "question": "问"}).status_code == 404
    assert client.post(f"/api/courses/{data['id']}/tutor",
                       json={"lesson_id": data["lessons"][0]["id"], "question": ""}).status_code == 422

    def unavailable():
        raise LLMError("模型服务调用失败，请稍后重试")

    monkeypatch.setattr(research, "get_llm", unavailable)
    events = parse_events(client.post(
        f"/api/courses/{data['id']}/tutor",
        json={"lesson_id": data["lessons"][0]["id"], "question": "问一个问题"},
    ))
    assert events[0][0] == "error"
    assert events[0][1]["detail"] == "模型服务调用失败，请稍后重试"


def test_generate_request_id_returns_current_owned_course(client, document, monkeypatch):
    first = generate_course(client, document, request_id="retry-1")
    client.patch(f"/api/courses/{first['id']}", json={"title": "Edited"})

    def unexpected():
        pytest.fail("A replay must not call the model")

    monkeypatch.setattr(courses, "get_llm", unexpected)
    replay = client.post("/api/courses/generate", json={
        "request_id": "retry-1", "document_ids": ["removed-source"],
    })
    assert replay.status_code == 200
    assert replay.json()["id"] == first["id"]
    assert replay.json()["title"] == "Edited"
    assert replay.json()["stable_version"] > first["stable_version"]
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.post("/api/courses/generate", json={
        "request_id": "retry-1", "document_ids": [document["id"]],
    }).status_code == 404


def test_generate_concurrent_request_id(client, document, monkeypatch):
    barrier = Barrier(2)
    original = FakeLLM.chat

    def synchronized(self, messages, **kwargs):
        if messages[0]["content"] == courses.prompts.COURSE_OUTLINE:
            barrier.wait(timeout=10)
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", synchronized)
    payload = {"document_ids": [document["id"]], "request_id": "concurrent"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post("/api/courses/generate", json=payload), range(2)))
    assert [result.status_code for result in results] == [200, 200]
    assert results[0].json()["id"] == results[1].json()["id"]
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Course)) == 1
        assert session.scalar(select(func.count()).select_from(CourseLesson)) == 6


def test_request_id_unique_per_user_and_optional(client, document):
    first = generate_course(client, document, request_id="key")
    generate_course(client, document)
    generate_course(client, document)
    with db.SessionLocal() as session:
        session.add(Course(user_id="other", request_id="key", title="Other"))
        session.commit()
        session.add(Course(user_id="local", request_id="key", title="Duplicate"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    assert client.get(f"/api/courses/{first['id']}").status_code == 200


def test_failed_generate_request_can_be_retried(client, document, monkeypatch):
    original = FakeLLM.chat
    monkeypatch.setattr(FakeLLM, "chat", lambda *args, **kwargs: "{}")
    payload = {"document_ids": [document["id"]], "request_id": "retry-failed"}
    assert client.post("/api/courses/generate", json=payload).status_code == 502
    monkeypatch.setattr(FakeLLM, "chat", original)
    assert client.post("/api/courses/generate", json=payload).status_code == 200
    assert len(client.get("/api/courses").json()) == 1


def test_generation_models_run_without_transaction(client, document, monkeypatch):
    # 使用 SQLAlchemy 默认 expire_on_commit=True，捕获提交后隐式重开事务的回归。
    with Session(db.engine) as session:
        original = FakeLLM.chat
        calls = []

        def checked(self, messages, **kwargs):
            assert not session.in_transaction()
            calls.append(messages[0]["content"])
            return original(self, messages, **kwargs)

        monkeypatch.setattr(FakeLLM, "chat", checked)
        course = courses.generate_course(session, CourseGenerateIn(document_ids=[document["id"]]))
        lesson = courses.course_lessons(session, course)[0]
        quiz = courses.generate_exercise(session, course, lesson)
        assert quiz.id
        assert len(calls) == 3


@pytest.mark.parametrize("operation", ["course", "exercise"])
@pytest.mark.parametrize("change", ["chunk", "document"])
def test_generation_rechecks_archived_or_deleted_sources(client, document, monkeypatch, operation, change):
    data = generate_course(client, document) if operation == "exercise" else None
    original = FakeLLM.chat
    changed = False

    def changing(self, messages, **kwargs):
        nonlocal changed
        if not changed:
            changed = True
            with db.SessionLocal() as session:
                if change == "chunk":
                    chunk = session.scalar(select(Chunk).where(Chunk.document_id == document["id"]))
                    chunk.text = "Reindexed archive content"
                else:
                    session.delete(session.get(Document, document["id"]))
                session.commit()
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", changing)
    if operation == "course":
        response = client.post("/api/courses/generate", json={"document_ids": [document["id"]]})
    else:
        response = client.post(f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}/exercise")
    assert response.status_code == 409, response.text
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Course)) == (1 if data else 0)
        assert session.scalar(select(func.count()).select_from(Quiz)) == 0


def test_concurrent_exercises_reuse_winner(client, document, monkeypatch):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}/exercise"
    barrier = Barrier(2)
    original = courses.generate_questions

    def synchronized(*args):
        barrier.wait(timeout=10)
        return original(*args)

    monkeypatch.setattr(courses, "generate_questions", synchronized)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post(path), range(2)))
    assert [result.status_code for result in results] == [200, 200]
    assert results[0].json()["quiz_id"] == results[1].json()["quiz_id"]
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Quiz)) == 1


@pytest.mark.parametrize("change", ["delete", "edit"])
def test_exercise_rechecks_course_after_model(client, document, monkeypatch, change):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}"
    original = courses.generate_questions

    def changing(*args):
        if change == "delete":
            assert client.delete(path).status_code == 200
        else:
            assert client.patch(path, json={"title": "Changed"}).status_code == 200
        return original(*args)

    monkeypatch.setattr(courses, "generate_questions", changing)
    result = client.post(f"{path}/lessons/{data['lessons'][0]['id']}/exercise")
    assert result.status_code == (404 if change == "delete" else 409)
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Quiz)) == 0


@pytest.mark.parametrize("regenerate", [False, True])
def test_exercise_write_failure_is_atomic(client, document, monkeypatch, regenerate):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}/exercise"
    old = client.post(path).json()["quiz_id"] if regenerate else None
    original = courses.Question

    def broken(**kwargs):
        raise LLMError("Exercise write interrupted")

    monkeypatch.setattr(courses, "Question", broken)
    result = client.post(path, json={"regenerate": regenerate, "expected_quiz_id": old})
    assert result.status_code == 502
    monkeypatch.setattr(courses, "Question", original)
    detail = client.get(f"/api/courses/{data['id']}").json()
    assert detail["lessons"][0]["quiz_id"] == old
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Quiz)) == int(regenerate)


def test_complete_uses_latest_server_grade_and_review_exit(client, document):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}"
    quiz = client.post(f"{path}/exercise").json()["quiz"]
    assert client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": []}).json()["score"] == 0
    failed = client.post(f"{path}/complete", json={"score": 100}).json()
    assert failed["lesson"]["status"] == "needs_review"
    assert failed["progress"]["percent"] == 0
    assert client.post(f"{path}/start").json()["lesson"]["status"] == "needs_review"
    assert client.post(f"{path}/complete").json()["lesson"]["status"] == "needs_review"
    answers = [{"question_id": item["id"], "answer": "A" if item["type"] == "single_choice" else "true"}
               for item in quiz["questions"]]
    assert client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": answers}).json()["score"] == 100
    passed = client.post(f"{path}/complete", json={"score": 0}).json()
    assert passed["lesson"]["status"] == "completed"
    assert passed["progress"]["completed"] == 1
    assert client.post(f"/api/quizzes/{quiz['id']}/submit", json={"answers": []}).status_code == 200
    assert client.post(f"{path}/complete", json={"score": 100}).json()["lesson"]["status"] == "needs_review"
    assert client.post(f"{path}/master").json()["lesson"]["status"] == "completed"


def test_complete_filters_attempt_owner_and_old_quiz(client, document):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}"
    old = client.post(f"{path}/exercise").json()["quiz_id"]
    new = client.post(f"{path}/exercise", json={"regenerate": True, "expected_quiz_id": old}).json()["quiz_id"]
    with db.SessionLocal() as session:
        session.add_all([QuizAttempt(user_id="local", quiz_id=old, score=0),
                         QuizAttempt(user_id="other", quiz_id=new, score=0)])
        session.commit()
    assert client.post(f"{path}/complete", json={"score": 70}).status_code == 409


@pytest.mark.parametrize("client_score", [None, 0, 100])
def test_server_pass_threshold_is_sixty(client, document, client_score):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}"
    quiz_id = client.post(f"{path}/exercise").json()["quiz_id"]
    with db.SessionLocal() as session:
        session.add_all([
            QuizAttempt(user_id="local", quiz_id=quiz_id, score=0, submitted_at=now() - timedelta(days=1)),
            QuizAttempt(user_id="local", quiz_id=quiz_id, score=60),
        ])
        session.commit()
    body = {} if client_score is None else {"score": client_score}
    assert client.post(f"{path}/complete", json=body).json()["lesson"]["status"] == "completed"


def test_foreign_lesson_and_quiz_links_are_rejected(client, document):
    data = generate_course(client, document)
    lesson_id = data["lessons"][0]["id"]
    path = f"/api/courses/{data['id']}/lessons/{lesson_id}"
    with db.SessionLocal() as session:
        quiz = Quiz(user_id="other", title="Foreign")
        session.add(quiz)
        session.flush()
        session.get(CourseLesson, lesson_id).quiz_id = quiz.id
        session.commit()
    assert client.post(f"{path}/exercise").status_code == 404
    with db.SessionLocal() as session:
        session.get(CourseLesson, lesson_id).user_id = "other"
        session.commit()
    for action in ("exercise", "start", "complete", "master"):
        assert client.post(f"{path}/{action}").status_code == 404
    assert client.patch(path, json={"title": "Forbidden"}).status_code == 404
    assert client.post(f"/api/courses/{data['id']}/tutor", json={
        "lesson_id": lesson_id, "question": "Forbidden",
    }).status_code == 404


def test_stable_version_and_progress_snapshots(client, document):
    data = generate_course(client, document)
    assert data["stable_version"] == data["progress"]["stable_version"] == 1
    path = f"/api/courses/{data['id']}"
    lesson_path = f"{path}/lessons/{data['lessons'][0]['id']}"
    responses = [client.patch(path, json={"goal": "New goal"}).json(),
                 client.patch(lesson_path, json={"title": "New lesson"}).json(),
                 client.post(f"{lesson_path}/exercise").json(),
                 client.post(f"{lesson_path}/start").json(),
                 client.post(f"{lesson_path}/complete", json={"self_completed": True}).json()]
    for version, result in enumerate(responses, 2):
        assert result["stable_version"] == result["progress"]["stable_version"] == version
    reused = client.post(f"{lesson_path}/exercise").json()
    assert reused["stable_version"] == responses[-1]["stable_version"]
    for result in (client.get(path).json(), client.get("/api/courses").json()[0]):
        assert result["progress"]["completed"] == 1
        assert result["stable_version"] == 6


def test_stale_course_write_rolls_back_lesson(client, document):
    data = generate_course(client, document)
    with db.SessionLocal() as first, db.SessionLocal() as second:
        a = first.get(Course, data["id"])
        b = second.get(Course, data["id"])
        lesson = second.get(CourseLesson, data["lessons"][0]["id"])
        a.title = "Winner"
        first.commit()
        b.title = "Stale"
        lesson.status = "completed"
        with pytest.raises(StaleDataError):
            second.commit()
        second.rollback()
    detail = client.get(f"/api/courses/{data['id']}").json()
    assert detail["title"] == "Winner"
    assert detail["lessons"][0]["status"] == "not_started"


@pytest.mark.parametrize("same_lesson", [False, True])
def test_concurrent_complete_conflict_can_be_retried(client, document, monkeypatch, same_lesson):
    data = generate_course(client, document)
    paths = [f"/api/courses/{data['id']}/lessons/{data['lessons'][index]['id']}/complete"
             for index in (0, 0 if same_lesson else 1)]
    original = courses.course_lessons
    barrier = Barrier(2)

    def synchronized(*args):
        lessons = original(*args)
        barrier.wait(timeout=10)
        return lessons

    monkeypatch.setattr(courses, "course_lessons", synchronized)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda path: client.post(path, json={"self_completed": True}), paths))
    assert sorted(result.status_code for result in results) == [200, 409]
    monkeypatch.setattr(courses, "course_lessons", original)
    for path, result in zip(paths, results):
        if result.status_code == 409:
            assert client.post(path, json={"self_completed": True}).status_code == 200
    current = client.get(f"/api/courses/{data['id']}/progress").json()
    assert current["completed"] == (1 if same_lesson else 2)
    assert current["status"] == "active"


def test_course_revision_advances_with_frozen_clock(client, document, monkeypatch):
    data = generate_course(client, document)
    with db.SessionLocal() as session:
        timestamp = session.get(Course, data["id"]).updated_at
    monkeypatch.setattr(courses, "now", lambda: timestamp)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}"
    for version in (2, 3):
        result = client.patch(path, json={"title": f"Revision {version}"}).json()
        assert result["stable_version"] == version


def test_legacy_course_migration_is_repeatable(client, document):
    data = generate_course(client, document)
    # 去掉新列以复现升级前的已提交 T32 数据库。
    with db.engine.begin() as connection:
        connection.execute(text("DROP INDEX uq_courses_user_request"))
        connection.execute(text("ALTER TABLE courses DROP COLUMN request_id"))
        connection.execute(text("ALTER TABLE courses DROP COLUMN stable_version"))
    db.init_db()
    db.init_db()
    upgraded = client.get(f"/api/courses/{data['id']}")
    assert upgraded.status_code == 200
    assert upgraded.json()["stable_version"] == 1
    assert len(upgraded.json()["lessons"]) == len(data["lessons"])
    first = generate_course(client, document, request_id="after-migration")
    assert generate_course(client, document, request_id="after-migration")["id"] == first["id"]


def test_exercise_reuse_skips_model_and_unavailable_sources(client, document, monkeypatch):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}/exercise"
    quiz_id = client.post(path).json()["quiz_id"]
    with db.SessionLocal() as session:
        session.delete(session.get(Document, document["id"]))
        session.commit()

    def unavailable(*args):
        pytest.fail("Reusing an existing exercise must not call the model")

    monkeypatch.setattr(courses, "generate_questions", unavailable)
    assert client.post(path, json={"regenerate": False}).json()["quiz_id"] == quiz_id
    assert client.post(path, json={"regenerate": True, "expected_quiz_id": quiz_id}).status_code == 422


def test_exercise_rejects_insufficient_questions(client, document, monkeypatch):
    data = generate_course(client, document)
    original = courses.generate_questions
    monkeypatch.setattr(courses, "generate_questions", lambda *args: original(*args)[:1])
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}/exercise"
    assert client.post(path).status_code == 502
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Quiz)) == 0


def test_regenerate_concurrent_requests_do_not_overwrite_winner(client, document, monkeypatch):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}/exercise"
    old = client.post(path).json()["quiz_id"]
    barrier = Barrier(2)
    original = courses.generate_questions

    def synchronized(*args):
        barrier.wait(timeout=10)
        return original(*args)

    monkeypatch.setattr(courses, "generate_questions", synchronized)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post(path, json={"regenerate": True, "expected_quiz_id": old}), range(2)))
    assert sorted(result.status_code for result in results) == [200, 409]
    winner = next(result.json()["quiz_id"] for result in results if result.status_code == 200)
    detail = client.get(f"/api/courses/{data['id']}").json()
    assert detail["lessons"][0]["quiz_id"] == winner
    assert client.get(f"/api/quizzes/{old}").status_code == 200
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Quiz)) == 2


@pytest.mark.parametrize("failure", ["llm", "unexpected", "empty"])
def test_tutor_stream_failure_closes_model_and_session(client, document, monkeypatch, failure):
    data = generate_course(client, document)
    closed = []
    sessions = []

    class TrackingSession(Session):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            sessions.append(self)

        def close(self):
            super().close()
            closed.append("session")

    class FailingLLM:
        def chat_stream(self, *args, **kwargs):
            try:
                assert not sessions[0].in_transaction()
                if failure == "empty":
                    return
                yield "Partial answer"
                if failure == "llm":
                    raise LLMError("Model interrupted")
                raise RuntimeError("Internal secret")
            finally:
                closed.append("model")

    monkeypatch.setattr(router_courses, "Session", TrackingSession)
    monkeypatch.setattr(research, "get_llm", FailingLLM)
    events = parse_events(client.post(f"/api/courses/{data['id']}/tutor", json={
        "lesson_id": data["lessons"][0]["id"], "question": "Explain",
    }))
    assert events[-1][0] == "error"
    assert not any(name == "done" for name, _ in events)
    assert "Internal secret" not in json.dumps(events)
    assert closed == ["model", "session"]
    assert not sessions[0].in_transaction()


@pytest.mark.parametrize("ending", ["disconnect", "cancel", "close"])
def test_tutor_interruption_closes_nested_generators(client, document, monkeypatch, ending):
    data = generate_course(client, document)
    closed = []
    sessions = []

    class TrackingSession(Session):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            sessions.append(self)

        def close(self):
            super().close()
            closed.append("session")

    class TutorLLM:
        def chat_stream(self, *args, **kwargs):
            try:
                assert not sessions[0].in_transaction()
                yield "First"
                yield "Second"
            finally:
                closed.append("model")

    class Connection:
        disconnected = False

        async def is_disconnected(self):
            return self.disconnected

    monkeypatch.setattr(router_courses, "Session", TrackingSession)
    monkeypatch.setattr(research, "get_llm", TutorLLM)
    connection = Connection()
    with db.SessionLocal() as session:
        response = router_courses.course_tutor(data["id"], CourseTutorIn(
            lesson_id=data["lessons"][0]["id"], question="Explain",
        ), connection, session)
        assert not session.in_transaction()

        async def consume():
            with anyio.CancelScope() as scope:
                async for message in response.body_iterator:
                    if "event: delta" in message:
                        if ending == "disconnect":
                            connection.disconnected = True
                        elif ending == "cancel":
                            scope.cancel()
                        else:
                            await response.body_iterator.aclose()
                            break

        anyio.run(consume)
    assert closed == ["model", "session"]
    assert not sessions[0].in_transaction()


def test_tutor_stage_failure_closes_preparation(client, document, monkeypatch):
    data = generate_course(client, document)
    closed = []

    def stages(session, plan):
        try:
            yield {"stage": "local_search"}
            raise RuntimeError("Stage failure")
        finally:
            closed.append(True)

    monkeypatch.setattr(research, "run", stages)
    events = parse_events(client.post(f"/api/courses/{data['id']}/tutor", json={
        "lesson_id": data["lessons"][0]["id"], "question": "Explain",
    }))
    assert [name for name, _ in events] == ["stage", "error"]
    assert closed == [True]


def test_tutor_non_stream_closes_model_without_transaction(client, document, monkeypatch):
    data = generate_course(client, document)
    closed = []
    statements = []

    def record_statement(connection, cursor, statement, *args):
        statements.append(statement)

    class TutorLLM:
        def chat_stream(self, *args, **kwargs):
            try:
                before = len(statements)
                yield "Answer [1]"
                # 回答与引用序列化都不应重新访问 ORM。
                assert len(statements) == before
            finally:
                closed.append(True)

    monkeypatch.setattr(research, "get_llm", TutorLLM)
    event.listen(db.engine, "before_cursor_execute", record_statement)
    try:
        result = client.post(f"/api/courses/{data['id']}/tutor", json={
            "lesson_id": data["lessons"][0]["id"], "question": "应力集中", "stream": False,
        })
    finally:
        event.remove(db.engine, "before_cursor_execute", record_statement)
    assert result.status_code == 200
    assert result.json()["stable_version"] == result.json()["progress"]["stable_version"] == 1
    assert result.json()["citations"]
    assert closed == [True]
