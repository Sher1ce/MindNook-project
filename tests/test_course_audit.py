"""Regression coverage for S2 P1/P2; isolated databases and fake model only."""
import json

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm.exc import StaleDataError

from app import db
from app.config import get_settings
from app.llm import FakeLLM
from app.models import Course, CourseLesson, Quiz, QuizAttempt
from app.services.teaching import courses
from test_courses import generate_course


def lesson_path(data):
    return f"/api/courses/{data['id']}/lessons/{data['lessons'][0]['id']}"


@pytest.mark.parametrize("body", [None, {}, {"score": 100}, {"score": 0}])
@pytest.mark.parametrize("exercise", [False, True])
def test_p1_01_unsubmitted_cannot_complete(client, document, body, exercise):
    data = generate_course(client, document)
    path = lesson_path(data)
    if exercise:
        assert client.post(f"{path}/exercise").status_code == 200
    before = client.get(f"/api/courses/{data['id']}").json()
    response = client.post(f"{path}/complete", json=body)
    assert response.status_code == 409
    after = client.get(f"/api/courses/{data['id']}").json()
    assert after == before


@pytest.mark.parametrize("grade_source", ["old", "foreign"])
def test_p1_01_unrelated_passing_grade_is_not_evidence(client, document, grade_source):
    data = generate_course(client, document)
    path = lesson_path(data)
    old = client.post(f"{path}/exercise").json()["quiz_id"]
    current = client.post(f"{path}/exercise", json={
        "regenerate": True, "expected_quiz_id": old}).json()["quiz_id"]
    with db.SessionLocal() as session:
        session.add(QuizAttempt(quiz_id=old if grade_source == "old" else current,
                                user_id="local" if grade_source == "old" else "other", score=100))
        session.commit()
    assert client.post(f"{path}/complete", json={"score": 100}).status_code == 409


def test_p1_01_explicit_self_completion_and_server_priority(client, document):
    data = generate_course(client, document)
    path = lesson_path(data)
    quiz = client.post(f"{path}/exercise").json()["quiz_id"]
    assert client.post(f"{path}/complete", json={"self_completed": True}).json()["lesson"]["status"] == "completed"
    client.post(f"/api/quizzes/{quiz}/submit", json={"answers": []})
    result = client.post(f"{path}/complete", json={"self_completed": True, "score": 100}).json()
    assert result["lesson"]["status"] == "needs_review"
    # The separate, explicit mastery action is still a self assessment.
    assert client.post(f"{path}/master").json()["lesson"]["status"] == "completed"


@pytest.mark.parametrize("status", ["in_progress", "needs_review", "completed"])
def test_p1_02_late_start_is_idempotent(client, document, status):
    data = generate_course(client, document)
    with db.SessionLocal() as session:
        session.get(CourseLesson, data["lessons"][0]["id"]).status = status
        session.commit()
    path = lesson_path(data)
    before = client.get(f"/api/courses/{data['id']}").json()
    for _ in range(2):
        result = client.post(f"{path}/start").json()
        assert result["lesson"]["status"] == status
        assert result["stable_version"] == before["stable_version"]
        assert result["progress"] == before["progress"]


def test_p1_02_cross_tab_stale_start_and_complete(client, document):
    data = generate_course(client, document)
    path = lesson_path(data)
    version = data["stable_version"]
    result = client.post(f"{path}/complete", json={"self_completed": True, "expected_version": version})
    assert result.status_code == 200
    assert client.post(f"{path}/start", json={"expected_version": version}).status_code == 409
    assert client.post(f"{path}/complete", json={"expected_version": version, "self_completed": True}).status_code == 409
    assert client.post(f"{path}/start").json()["lesson"]["status"] == "completed"


def test_p1_02_inflight_old_session_cannot_undo_completion(client, document):
    data = generate_course(client, document)
    with db.SessionLocal() as stale:
        course = stale.get(Course, data["id"])
        lesson = courses.lesson_for(stale, course, data["lessons"][0]["id"])
        assert client.post(f"{lesson_path(data)}/complete", json={"self_completed": True}).status_code == 200
        with pytest.raises(StaleDataError):
            courses.start_lesson(stale, course, lesson)
        stale.rollback()
    assert client.get(f"/api/courses/{data['id']}").json()["progress"]["completed"] == 1


def test_p1_04_lost_response_retry_does_not_generate_again(client, document, monkeypatch):
    data = generate_course(client, document)
    path = lesson_path(data)
    old = client.post(f"{path}/exercise").json()["quiz_id"]
    body = {"regenerate": True, "expected_quiz_id": old}
    new = client.post(f"{path}/exercise", json=body).json()["quiz_id"]
    monkeypatch.setattr(courses, "generate_questions", lambda *a: pytest.fail("Retry must not call model"))
    assert client.post(f"{path}/exercise", json=body).status_code == 409
    assert client.post(f"{path}/exercise", json={"regenerate": True}).status_code == 422
    detail = client.get(f"/api/courses/{data['id']}").json()
    assert detail["lessons"][0]["quiz_id"] == new
    assert client.post(f"{path}/exercise").json()["quiz_id"] == new
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Quiz)) == 2


def test_p1_05_generation_result_lookup_and_original_request_recovery(client, document, monkeypatch):
    key = "lost-response-course"
    assert client.get(f"/api/courses/generation/{key}").status_code == 404
    saved = generate_course(client, document, request_id=key)
    monkeypatch.setattr(FakeLLM, "chat", lambda *a, **kw: pytest.fail("Recovery must reuse saved course"))
    assert client.get(f"/api/courses/generation/{key}").json()["id"] == saved["id"]
    assert generate_course(client, document, request_id=key)["id"] == saved["id"]
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get(f"/api/courses/generation/{key}").status_code == 404


@pytest.mark.parametrize("defect", ["outline_count", "duplicate", "missing", "gap", "title"])
def test_p2_01_invalid_model_mapping_retries_without_saving(client, document, monkeypatch, defect):
    original = FakeLLM.chat
    calls = []
    def broken(self, messages, **kwargs):
        value = json.loads(original(self, messages, **kwargs))
        if (defect == "outline_count" and "任务：课程大纲" in messages[0]["content"]):
            value["lessons"] = value["lessons"][:4]
            calls.append(1)
        elif defect != "outline_count" and "任务：课时内容" in messages[0]["content"]:
            if defect == "duplicate":
                value["lessons"][1]["order_index"] = 1
            elif defect == "missing":
                del value["lessons"][1]["order_index"]
            elif defect == "gap":
                value["lessons"][-1]["order_index"] = 99
            else:
                value["lessons"][0]["title"] = "不属于本大纲"
            calls.append(1)
        return json.dumps(value, ensure_ascii=False)
    monkeypatch.setattr(FakeLLM, "chat", broken)
    response = client.post("/api/courses/generate", json={"document_ids": [document["id"]], "duration_hours": 12})
    assert response.status_code == 502
    assert len(calls) == 2
    assert client.get("/api/courses").json() == []


def test_p2_01_retry_recovers_valid_mapping_and_sorts(client, document, monkeypatch):
    original = FakeLLM.chat
    calls = []
    def corrected(self, messages, **kwargs):
        value = json.loads(original(self, messages, **kwargs))
        if "任务：课时内容" in messages[0]["content"]:
            calls.append(1)
            if len(calls) == 1:
                value["lessons"][0]["order_index"] = 99
            else:
                value["lessons"].reverse()
        return json.dumps(value, ensure_ascii=False)
    monkeypatch.setattr(FakeLLM, "chat", corrected)
    data = generate_course(client, document)
    assert [item["order_index"] for item in data["lessons"]] == list(range(1, 7))
    assert len(calls) == 2


@pytest.mark.parametrize("fallback", [False, True])
def test_p2_02_exercise_contains_edited_teaching_scope(client, document, monkeypatch, fallback):
    data = generate_course(client, document)
    path = lesson_path(data)
    old = client.post(f"{path}/exercise").json()["quiz_id"]
    edited = client.patch(path, json={"title": "唯一课名", "objectives": ["唯一目标"], "content_md": "唯一讲义"})
    assert edited.json()["quiz_id"] is None
    assert client.get(f"/api/quizzes/{old}").status_code == 200
    original_retrieve = courses.retrieve
    if fallback:
        monkeypatch.setattr(courses, "retrieve", lambda db, query, *args, **kw: [] if query else original_retrieve(db, query, *args, **kw))
    else:
        monkeypatch.setattr(courses, "retrieve", lambda db, query, *args, **kw: original_retrieve(db, "", *args, **kw))
    original = FakeLLM.chat
    prompts = []
    def capture(self, messages, **kwargs):
        prompts.append(messages[1]["content"])
        return original(self, messages, **kwargs)
    monkeypatch.setattr(FakeLLM, "chat", capture)
    assert client.post(f"{path}/exercise").status_code == 200
    payload = json.loads(prompts[0])
    assert payload["course_goal"] == data["goal"]
    assert payload["lesson_title"] == "唯一课名"
    assert payload["lesson_objectives"] == ["唯一目标"]
    assert payload["lesson_content_md"] == "唯一讲义"
    assert payload["retrieval_fallback"] is fallback
    assert payload["sources"]


def test_p2_05_all_204_courses_are_reachable_with_stable_paging(client):
    with db.SessionLocal() as session:
        session.add_all([Course(user_id="local", title=f"Course {i}") for i in range(204)])
        session.add(Course(user_id="other", title="hidden"))
        session.commit()
    seen = []
    cursor = None
    while True:
        page = client.get("/api/courses/page", params={"limit": 50, **({"after": cursor} if cursor else {})}).json()
        assert page["total"] == 204
        assert len(page["items"]) <= 50
        seen.extend(item["id"] for item in page["items"])
        if not cursor:
            # Editing the first page must not move courses between pages.
            client.patch(f"/api/courses/{seen[0]}", json={"title": "Edited"})
        cursor = page["next_cursor"]
        if not page["has_more"]:
            assert cursor is None
            break
    assert len(seen) == len(set(seen)) == 204
    assert client.get("/api/courses/page", params={"after": "missing"}).status_code == 409
    assert client.get("/api/courses/page", params={"limit": 201}).status_code == 422
