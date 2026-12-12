"""Test course generation, management, migration, and tutoring."""
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BoundedSemaphore

import anyio
import pytest
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import db
from app.routers.teaching import courses as router_courses
from app.config import get_settings
from app.llm import FakeLLM, LLMError
from app.models import Chunk, Course, CourseLesson
from app.schemas import CourseTutorIn
from app.services.teaching import courses
from app.services.agent import research
from app.services.platform import heavy_work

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
        citations = data["bootstrap_meta"]["lesson_evidence"][index - 1]
        assert citations[0]["document_id"] == document["id"]
        assert citations[0]["chunk_id"] and citations[0]["locator"] and citations[0]["quote"]
        assert f"[L{citations[0]['source_id']}]" in lesson["content_md"]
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
    assert len(calls) == 1  # 大纲失败后直接结束，未调用讲义模型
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


def test_generate_opt_in_material_batches_keep_global_lesson_order(client, document):
    response = client.post("/api/courses/generate", json={
        "document_ids": [document["id"]],
        "goal": "掌握应力集中",
        "duration_hours": 8,
        "allow_reading_draft": True,
    })
    assert response.status_code == 200, response.text
    course = response.json()
    assert [lesson["order_index"] for lesson in course["lessons"]] == list(range(1, 7))
    assert not course["bootstrap_meta"].get("degraded")
    assert all(citations for citations in course["bootstrap_meta"]["lesson_evidence"])


def test_generate_opt_in_material_batches_degrade_placeholder_lectures(client, document, monkeypatch):
    original = FakeLLM.chat
    cover = "封面导览：本课按教材顺序安排学习计划，先浏览资料目录，再确认课堂进度。阅读前请准备记录本，以便整理复习计划。"
    placeholder = (
        f"# 课程封面\n\n{cover}\n\n"
        "## 核心概念\n\n待补。\n\n"
        "## 完整示例\n\n待补。\n\n"
        "## 易错点\n\n待补。\n\n"
        "## 独立练习\n\n待补。"
    )

    def placeholder_content(self, messages, **kwargs):
        result = original(self, messages, **kwargs)
        if "任务：课时内容" not in messages[0]["content"]:
            return result
        payload = json.loads(result)
        for lesson in payload["lessons"]:
            lesson["content_md"] = placeholder
        return json.dumps(payload, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", placeholder_content)
    course = generate_course(client, document, allow_reading_draft=True)
    assert course["bootstrap_meta"]["degraded"] is True
    assert course["bootstrap_meta"]["partial_fallback"] is True
    assert all("草稿" in lesson["content_md"] and cover not in lesson["content_md"]
               for lesson in course["lessons"])
    assert all(citations for citations in course["bootstrap_meta"]["lesson_evidence"])


@pytest.mark.parametrize("failed_stage", ["任务：课程大纲", "任务：课时内容"])
def test_generate_opt_in_reading_draft_uses_selected_material(client, document, monkeypatch, failed_stage):
    unrelated = client.post("/api/documents/text", json={
        "title": "与本课无关的资料", "text": "这份材料没有被选中。" * 50,
    })
    assert unrelated.status_code == 200, unrelated.text
    original = FakeLLM.chat

    def broken(self, messages, **kwargs):
        if failed_stage in messages[0]["content"]:
            raise LLMError("模拟模型服务失败")
        return original(self, messages, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", broken)
    payload = {
        "document_ids": [document["id"]],
        "goal": "掌握应力集中",
        "request_id": "reading-draft",
        "allow_reading_draft": True,
    }
    response = client.post("/api/courses/generate", json=payload)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["source_document_ids"] == [document["id"]]
    assert data["status"] == "draft"
    assert data["total_lessons"] == len(data["lessons"]) > 0
    assert data["bootstrap_meta"]["degraded"] is True
    assert data["bootstrap_meta"]["partial_fallback"] is True
    assert "草稿" in data["description"]
    with db.SessionLocal() as session:
        for lesson, citations in zip(data["lessons"], data["bootstrap_meta"]["lesson_evidence"], strict=True):
            assert citations
            assert "草稿" in lesson["content_md"]
            for citation in citations:
                assert citation["document_id"] == document["id"]
                chunk = session.get(Chunk, citation["chunk_id"])
                assert chunk.document_id == document["id"]
                assert citation["locator"] == chunk.locator
                assert citation["quote"] in " ".join(chunk.text.split())
                assert f"[L{citation['source_id']}]" in lesson["content_md"]
    replay = client.post("/api/courses/generate", json=payload)
    assert replay.status_code == 200 and replay.json()["id"] == data["id"]
    assert len(client.get("/api/courses").json()) == 1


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


@pytest.mark.parametrize("defect", ["order", "placeholder"])
def test_generate_rejects_unusable_lesson_content(client, document, monkeypatch, defect):
    original = FakeLLM.chat
    stages = []

    def inconsistent(self, messages, **kwargs):
        stages.append(messages[0]["content"])
        result = original(self, messages, **kwargs)
        if "任务：课时内容" not in messages[0]["content"]:
            return result
        data = json.loads(result)
        lesson = data["lessons"][0]
        if defect == "order":
            lesson["order_index"] = 2
        else:
            lesson["content_md"] = "讲义尚未生成。"
        return json.dumps(data, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", inconsistent)
    response = client.post("/api/courses/generate", json={"document_ids": [document["id"]]})
    assert response.status_code == 502 and "重试" in response.json()["detail"]
    assert len(stages) == 2
    assert "任务：课程大纲" in stages[0] and "任务：课时内容" in stages[1]
    assert client.get("/api/courses").json() == []


@pytest.mark.parametrize("defect", ["quote", "title", "source"])
def test_generate_repairs_lesson_metadata_from_verified_sources(client, document, monkeypatch, defect):
    original = FakeLLM.chat
    invalid_quote = "资料中不存在的引用内容。"
    invalid_title = " 与大纲不同"
    plan_titles = []

    def inconsistent(self, messages, **kwargs):
        data = json.loads(original(self, messages, **kwargs))
        if "任务：课程大纲" in messages[0]["content"]:
            plan_titles.extend(item["title"] for item in data["lessons"])
        if "任务：课时内容" in messages[0]["content"]:
            lesson = data["lessons"][0]
            if defect == "quote":
                lesson["evidence"][0]["quote"] = invalid_quote
            elif defect == "title":
                lesson["title"] += invalid_title
            else:
                lesson["evidence"][0]["source_id"] = 999
        return json.dumps(data, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", inconsistent)
    data = generate_course(client, document)
    assert [lesson["title"] for lesson in data["lessons"]] == plan_titles
    with db.SessionLocal() as session:
        for citation in data["bootstrap_meta"]["lesson_evidence"][0]:
            assert citation["document_id"] == document["id"]
            assert citation["source_id"] != 999
            assert citation["quote"] != invalid_quote
            chunk = session.get(Chunk, citation["chunk_id"])
            assert citation["quote"] in " ".join(chunk.text.split())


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
    # Exercise the database race independently of single-worker admission.
    monkeypatch.setattr(heavy_work, "_slots", BoundedSemaphore(2))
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
