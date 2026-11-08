"""T32 S2 课程生成：大纲/课时、CRUD、练习判分、进度、级联、隔离与 tutor 上下文。"""
import json

from sqlalchemy import select

from app import db
from app.config import get_settings
from app.llm import FakeLLM, LLMError
from app.models import Course, CourseLesson
from app.services import research

TUTOR_ANSWER = """## 审题
本题要求解释本课核心公式的适用条件。

## 思路
先回顾定义，再代入条件。

## 分步解答
1. 写出公式 $a^2+b^2=c^2$。
2. 对照本课目标检查适用条件。

## 答案
公式在直角三角形中成立。[通用]

## 易错点
忽略适用条件。

## 涉及知识点
- 本课核心概念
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
                            json={"score": 92}).json()
    assert completed["lesson"]["status"] == "completed"
    assert completed["progress"]["completed"] == 1
    assert completed["progress"]["total"] == len(lessons)
    assert completed["progress"]["percent"] == round(100 / len(lessons), 1)
    assert completed["progress"]["next_lesson"]["id"] == lessons[1]["id"]
    assert client.get("/api/courses").json()[0]["completed_lessons"] == 1

    for lesson in lessons[1:]:
        response = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/complete")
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
    result = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/complete",
                         json={"score": 40}).json()
    assert result["lesson"]["status"] == "needs_review"
    assert result["progress"]["needs_review"] == 1
    assert result["progress"]["completed"] == 0
    assert result["progress"]["percent"] == 0
    # 下一课建议先回到需复习的课时。
    assert result["progress"]["next_lesson"]["id"] == lesson["id"]
    passed = client.post(f"/api/courses/{course_id}/lessons/{lesson['id']}/complete",
                         json={"score": 85}).json()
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
    assert again.json()["quiz_id"] != quiz["id"]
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
