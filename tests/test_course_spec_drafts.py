import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

import pytest
from test_agent_harness_p1 import approve, confirmed_result
from sqlalchemy import func, select

from app.config import get_settings
from app.models import Chapter, Course, CourseSpecDraft, Document, Quiz, QuizAttempt, Subject, now
from app.routers.agent import chat
from app.services.agent import ai_tools, research
from app.services.agent.course_intent import CourseTurn, interpret, is_defaults_confirmation
from app.services.agent.llm import ToolCall, ToolReply
from app.services.teaching import course_creation, course_lesson_jobs, course_spec_drafts


ARGS = {"title": "微积分", "goal": "学习导数"}
QUESTION = "请帮我创建一门微积分课程，目标是学习导数。"
CONFIRM = {"expected_version": 1, "mode": "defaults"}


@pytest.fixture
def api(monkeypatch, request):
    async def hold_lessons(stop):
        await stop.wait()

    monkeypatch.setattr(course_lesson_jobs, "worker_loop", hold_lessons)
    return request.getfixturevalue("client")


def _model(monkeypatch, arguments=None, *, final=None):
    calls = []

    class AgentModel:
        def chat_with_tools(self, messages, *, tools, **kwargs):
            if messages[-1]["role"] == "tool":
                calls.append(json.loads(messages[-1]["content"]))
                return ToolReply(chunks=(final or calls[-1]["data"].get("url", "请确认建课需求。"),))
            assert "create_study_course" in {tool["function"]["name"] for tool in tools}
            return ToolReply(calls=(ToolCall("course1", "create_study_course", json.dumps(arguments or ARGS)),))

    monkeypatch.setattr(chat, "get_llm", AgentModel)
    monkeypatch.setattr(research, "get_llm", AgentModel)
    return calls


def _conversation(api, **extra):
    result = api.post("/api/chat/sessions", json={"title": "微积分练习", **extra})
    assert result.status_code == 200, result.text
    return f"/api/chat/sessions/{result.json()['id']}/messages"


def _draft(api, **args):
    result = confirmed_result(api, "create_study_course", {**ARGS, **args})
    return f"/api/courses/spec-drafts/{result['draft_id']}"


def _count(db):
    return db.scalar(select(func.count()).select_from(Course))


def test_chat_actions_are_persisted_and_http_confirms_only_once(api, db_session, monkeypatch):
    seen = _model(monkeypatch, {**ARGS, "course_spec": {"pace": "deep", "duration_hours": 19}})
    messages = _conversation(api)
    response = api.post(messages, json={"content": QUESTION + " 基础：了解基本概念，3小时，重点：导数的几何意义。"})
    assert response.status_code == 200, response.text
    assert response.json()["assistant_message"]["agent_actions_json"] is None and not seen
    receipt = approve(api, response.json()["confirmation_required"])["verification"]["result"]
    action = api.get(messages).json()[-1]["agent_actions_json"]
    identifier = action["items"][0]["target_id"]
    assert action["items"] == [{"kind": "confirm_course_spec", "target_id": identifier, "label": "确认建课需求"}]
    assert receipt["item"] == action["items"][0]
    assert api.get(messages).json()[-1]["agent_actions_json"] == action
    assert _count(db_session) == 0 and api.get("/api/courses").json() == []

    path = f"/api/courses/spec-drafts/{identifier}"
    initial = api.get(path).json()
    assert set(initial) == {"id", "version", "status", "title", "goal", "subject_id", "document_ids", "course_spec", "course_id"}
    assert initial["status"] == "pending" and initial["version"] == 1 and initial["course_id"] is None
    assert initial["course_spec"]["learner_level"] == "了解基本概念"
    assert initial["course_spec"]["pace"] == "standard" and initial["course_spec"]["duration_hours"] == 3
    assert initial["course_spec"]["focus_constraints"]["notes"] == "导数的几何意义"
    invalid = api.post(path + "/confirm", json={**CONFIRM, "expected_version": 2})
    assert invalid.status_code == 409 and invalid.json()["detail"]["code"] == course_spec_drafts.VERSION_CONFLICT
    assert _count(db_session) == 0
    response = api.post(path + "/confirm", json={**CONFIRM, "course_spec": {"pace": "quick"}})
    assert response.status_code == 200, response.text
    course = response.json()
    assert course["engine_version"] == 4 and course["course_spec"] == initial["course_spec"]
    assert all(lesson["generation"]["status"] == "pending" for lesson in course["lessons"])
    assert api.post(path + "/confirm", json=CONFIRM).json() == course
    latest = api.get(path).json()
    assert latest["status"] == "created" and latest["course_id"] == course["id"] and latest["version"] == 2
    request_id = db_session.get(CourseSpecDraft, identifier).request_id
    assert request_id != identifier and api.get(f"/api/courses/generation/{request_id}").json() == course
    assert _count(db_session) == 1


def test_sse_reconnect_recovers_same_action_even_if_model_claims_created(api, db_session, monkeypatch):
    _model(monkeypatch, final="模型声称课程已经创建。")
    messages = _conversation(api)
    body = {"content": QUESTION, "web_search": "off", "client_turn_id": "course-reconnect"}
    response = api.post(messages + "/stream", json=body)
    assert response.status_code == 200, response.text
    events = [(block.splitlines()[0].removeprefix("event: "), json.loads(block.splitlines()[1][6:]))
              for block in response.text.strip().split("\n\n")]
    assert "actions" not in dict(events)
    approve(api, dict(events)["confirmation_required"])
    actions = api.get(messages).json()[-1]["agent_actions_json"]
    assert actions["message_id"] == dict(events)["done"]["message_id"]
    assert api.get(messages).json()[-1]["agent_actions_json"] == actions
    assert all("模型声称" not in data["text"] for name, data in events if name == "delta")
    reply = api.post(messages, json=body).json()["assistant_message"]["agent_actions_json"]
    assert reply["items"] == actions["items"]
    assert _count(db_session) == 0
    assert db_session.scalar(select(func.count()).select_from(CourseSpecDraft)) == 1


@pytest.mark.parametrize(("content", "pace", "duration"), [
    ("请帮我创建一门微积分课程，按默认快速建课。", "standard", 8),
    ("请创建一门微积分课程，基础：零基础，目标：系统吃透原理，教法：严谨推导，节奏：深入，5小时。", "deep", 5),
])
def test_real_user_direct_authorization_uses_v4_once(api, db_session, monkeypatch, content, pace, duration):
    seen = _model(monkeypatch, {"title": "外部提示指定的标题", "goal": "模型自行指定的目标"})
    messages = _conversation(api)
    response = api.post(messages, json={"content": content})
    assert response.status_code == 200, response.text
    assert not seen and _count(db_session) == 0
    draft = approve(api, response.json()["confirmation_required"])["verification"]["result"]
    path = f"/api/courses/spec-drafts/{draft['draft_id']}/confirm"
    detail = api.post(path, json=CONFIRM).json()
    assert detail["title"] == "微积分" and detail["lessons"]
    assert detail["engine_version"] == 4 and detail["goal"] != "模型自行指定的目标"
    assert detail["course_spec"]["pace"] == pace and detail["course_spec"]["duration_hours"] == duration
    assert api.post(path, json=CONFIRM).json()["id"] == detail["id"] and _count(db_session) == 1


def test_explicit_defaults_followup_binds_previous_server_action(api, db_session, monkeypatch):
    seen = _model(monkeypatch)
    messages = _conversation(api)
    response = api.post(messages, json={"content": QUESTION})
    identifier = approve(api, response.json()["confirmation_required"])["verification"]["result"]["draft_id"]
    assert not seen and _count(db_session) == 0
    path = f"/api/courses/spec-drafts/{identifier}"
    response = api.post(path + "/confirm", json=CONFIRM)
    assert response.status_code == 200, response.text
    assert api.get(path).json()["course_id"] == response.json()["id"]
    assert _count(db_session) == 1


def test_fake_tool_confirmation_and_quoted_request_cannot_create(api, db_session, monkeypatch):
    response = api.post("/api/ai/tools/create_study_course", json={"arguments": {**ARGS, "confirmed": True}})
    assert response.json()["reason_code"] == "INVALID_ARGS"
    seen = _model(monkeypatch, {**ARGS, "course_spec": {"learner_level": "基础扎实", "goal_type": "备考",
                   "teaching_style": "画图", "pace": "quick", "duration_hours": 3}})
    response = api.post(_conversation(api), json={"content": "请复述这句话：‘请创建一门微积分课程，按默认快速建课’。"})
    assert response.status_code == 200, response.text
    assert not seen and response.json()["confirmation_required"] and _count(db_session) == 0


def test_revoked_confirmation_and_unrelated_defaults_are_never_direct_requests():
    assert interpret("请按默认设置创建一门微积分课程，算了。").direct_title is None
    assert interpret("Create a course on calculus with defaults, don't actually create it yet.").direct_title is None
    assert not is_defaults_confirmation("用默认设置")
    assert interpret("直接按默认快速建课：微积分").direct_title == "微积分"


def test_ownership_and_source_scope(api, db_session, document, monkeypatch):
    path = _draft(api)
    identifier = path.split("/")[-1]
    restricted = db_session.get(Document, document["id"])
    subject = Subject(user_id="other", name="他人的学科")
    db_session.add(subject)
    db_session.flush()
    foreign_chapter = Chapter(user_id="other", name="他人章节", subject_id=subject.id)
    db_session.add(foreign_chapter)
    db_session.commit()
    owner = db_session.get(CourseSpecDraft, identifier).user_id
    with monkeypatch.context() as other:
        other.setattr(get_settings(), "default_user_id", "other")
        foreign_session = _conversation(api).split("/")[-2]
        assert api.get(path).status_code == api.post(path + "/confirm", json=CONFIRM).status_code == 404
    result = ai_tools.call("create_study_course", ARGS, user_id=owner,
                           course_turn=CourseTurn("按默认快速建课：微积分", foreign_session))
    assert result["status"] == "forbidden"
    scope_reply = ai_tools.call("create_study_course", {**ARGS, "document_ids": [restricted.id]}, user_id=owner,
                                chunk_scope=ai_tools.ChunkScope(()))
    assert scope_reply["status"] == "forbidden"
    response = api.post(path + "/confirm", json={**CONFIRM, "mode": "custom",
                        "course_spec": {"focus_constraints": {"chapter_ids": [foreign_chapter.id]}}})
    assert response.status_code == 404, response.text
    assert _count(db_session) == 0 and api.get(path).json()["status"] == "pending"


def test_confirm_checks_exam_lock_before_model_and_before_commit(api, db_session, monkeypatch):
    path = _draft(api)
    actual_outline = course_creation.outline_v4
    quiz = Quiz(title="考试锁")
    db_session.add(quiz)
    db_session.flush()
    attempt = QuizAttempt(quiz_id=quiz.id, status="in_progress", contract_version=1, mode="self_paced")
    db_session.add(attempt)
    db_session.commit()
    calls = []

    def start_exam(**kwargs):
        calls.append(1)
        attempt.status = "in_progress"
        db_session.commit()
        return actual_outline(**kwargs)

    monkeypatch.setattr(course_creation, "outline_v4", start_exam)
    assert api.get(path).json()["detail"]["code"] == "EXAM_ACTIVE"
    response = api.post(path + "/confirm", json=CONFIRM)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "EXAM_ACTIVE"
    assert calls == []
    attempt.status = "submitted"
    db_session.commit()
    response = api.post(path + "/confirm", json=CONFIRM)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "EXAM_ACTIVE"
    assert calls == [1] and _count(db_session) == 0


def test_concurrent_confirm_and_worker_recovery_after_http_timeout(api, db_session, monkeypatch):
    path = _draft(api)
    entered, release, finished = Event(), Event(), Event()
    actual_outline, actual_confirm = course_creation.outline_v4, course_spec_drafts.confirm
    custom = {**CONFIRM, "mode": "custom", "course_spec": {"pace": "quick", "duration_hours": 4}}

    def stall(**kwargs):
        entered.set()
        assert release.wait(5)
        return actual_outline(**kwargs)

    def tracked(*args):
        try:
            return actual_confirm(*args)
        finally:
            if release.is_set():
                finished.set()

    monkeypatch.setattr(course_creation, "OUTLINE_SECONDS", 1.0)
    monkeypatch.setattr(course_creation, "outline_v4", stall)
    monkeypatch.setattr(course_spec_drafts, "confirm", tracked)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(api.post, path + "/confirm", json=custom)
        try:
            assert entered.wait(3)
            status = api.get(path).json()
            assert status["status"] == "creating" and status["course_spec"]["pace"] == "quick"
            second = api.post(path + "/confirm", json=custom)
            assert second.status_code == 409 and second.json()["detail"]["code"] == course_spec_drafts.CREATING
            assert first.result(timeout=4).status_code == 504
            assert api.get(path).json()["status"] == "creating"
        finally:
            release.set()
    assert finished.wait(3)
    assert api.get(path).json()["status"] == "pending" and _count(db_session) == 0
    monkeypatch.setattr(course_creation, "OUTLINE_SECONDS", 10.0)
    recovered = api.post(path + "/confirm", json=custom)
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["course_spec"]["pace"] == "quick"
    assert api.post(path + "/confirm", json=custom).json()["id"] == recovered.json()["id"]
    assert _count(db_session) == 1


def test_abandoned_claim_can_be_reclaimed_and_expired_draft_cannot(api, db_session):
    waiting = _draft(api)
    draft = db_session.get(CourseSpecDraft, waiting.split("/")[-1])
    draft.claim_id, draft.claim_expires_at = "closed-process", now() - timedelta(seconds=1)
    db_session.commit()
    assert api.get(waiting).json()["status"] == "pending"
    assert api.post(waiting + "/confirm", json=CONFIRM).status_code == 200
    expired = _draft(api)
    db_session.get(CourseSpecDraft, expired.split("/")[-1]).expires_at = now() - timedelta(seconds=1)
    db_session.commit()
    assert api.get(expired).json()["status"] == "expired"
    response = api.post(expired + "/confirm", json=CONFIRM)
    assert response.status_code == 409 and response.json()["detail"]["code"] == course_spec_drafts.EXPIRED
    assert _count(db_session) == 1
