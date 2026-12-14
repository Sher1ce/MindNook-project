import json

import pytest
from sqlalchemy import select

from app import db
from app.models import CourseDiscussion, CourseLesson
from app.services.agent import harness_graph, research
from app.services.teaching import course_block_edit, course_feedback, course_lesson_jobs as jobs
from test_course_v4_generation import _lesson_path, _post_course, _provider, _valid
from test_course_v4_generation import manual_client as isolated_client
from test_courses import RecordingTutorLLM

manual_client = isolated_client


@pytest.mark.parametrize("fallback", [False, True])
def test_course_graph_short_circuits_and_does_not_publish_on_lost_lease(fallback, monkeypatch):
    if fallback:
        monkeypatch.setattr(harness_graph, "_installed_graph", lambda: None)
    else:
        pytest.importorskip("langgraph")
        assert harness_graph._installed_graph() is not None
    seen = []

    def stage(name):
        def call():
            seen.append(name)
            return name != "write"
        return call

    result = harness_graph.run_course_flow(stage("prepare"), stage("write"), stage("publish"))
    assert seen == ["prepare", "write"]
    assert "course_handlers" not in result


def ready(client):
    course = _post_course(client)
    assert jobs.run_one()
    lesson = client.get(_lesson_path(course)).json()
    assert lesson["generation"]["status"] == "ready", lesson["generation"]
    return course, lesson


def test_worker_feedback_ephemeral(manual_client, monkeypatch):
    requests = []
    monkeypatch.setattr(course_feedback, "teaching_context", lambda *_: {
        "weak_points": [{"topic": "隔离测试学情", "suggestion": "先讲边界"}],
    })
    _provider(monkeypatch, lambda model, payload: requests.append(payload) or _valid(payload))
    _, lesson = ready(manual_client)
    assert "隔离测试学情" in json.dumps(requests, ensure_ascii=False)
    with db.SessionLocal() as session:
        row = session.get(CourseLesson, lesson["id"])
        assert "隔离测试学情" not in str((row.gen_plan, row.gen_checkpoint, lesson))


def test_edit_one_block_and_reject_stale_or_invalid(manual_client, monkeypatch):
    client = manual_client
    course, lesson = ready(client)
    blocks = lesson["lecture_blocks"]
    target = blocks[2]
    path = _lesson_path(course) + "/blocks/" + target["id"] + "/regenerate"
    body = {"expected_version": target["version"], "mode": "expand"}
    new = "直接套用规则常常遗漏适用前提，导致推断出错。先逐条对照输入条件，再换一个边界值核验。"
    monkeypatch.setattr(course_block_edit, "complete_course_text", lambda *a, **kw: new)
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    revised = response.json()
    assert new in revised["content_md"]
    items = revised["lecture_blocks"]
    assert items[:2] == blocks[:2] and items[3:] == blocks[3:]
    assert items[2]["version"] == target["version"] + 1
    assert client.post(path, json=body).status_code == 409
    monkeypatch.setattr(course_block_edit, "complete_course_text", lambda *a, **kw: new + "[L998]")
    body["expected_version"] += 1
    assert client.post(path, json=body).status_code == 502
    assert client.get(_lesson_path(course)).json()["lecture_blocks"] == items


def test_scoped_discussions_stream_history_and_delete(manual_client, monkeypatch):
    client = manual_client
    course, lesson = ready(client)
    prefix = "/api/courses/" + course["id"]
    stub = RecordingTutorLLM()
    monkeypatch.setattr(research, "get_llm", lambda: stub)
    first, second = lesson["lecture_blocks"][:2]
    body = {"lesson_id": lesson["id"], "block_id": first["id"], "question": "专属历史标记甲", "stream": False}
    assert client.post(prefix + "/tutor", json=body).status_code == 200
    assert first["title"] in str(stub.messages)
    body.update(question="再解释一遍", stream=True)
    assert client.post(prefix + "/tutor", json=body).status_code == 200
    assert "专属历史标记甲" in str(stub.messages)
    body.update(block_id=second["id"], stream=False)
    assert client.post(prefix + "/tutor", json=body).status_code == 200
    assert "专属历史标记甲" not in str(stub.messages)
    body.update(block_id="unknown")
    assert client.post(prefix + "/tutor", json=body).status_code == 404
    rows = client.get(prefix + "/discussions", params={"lesson_id": lesson["id"]}).json()["items"]
    assert len(rows) == 3 and rows[0]["block_id"] == second["id"]
    assert client.get(prefix + "/discussions?lesson_id=unknown").status_code == 404
    assert client.delete(prefix).is_success
    with db.SessionLocal() as session:
        assert session.scalar(select(CourseDiscussion)) is None

def test_submission_reaches_worker_and_tutor_without_leaking_answers(manual_client, db_session, monkeypatch):
    from test_v41_feedback import PRIVATE, TOPIC, _course, _lesson, _submit

    client = manual_client
    source = _course(db_session, "local", "检索系统")
    _, question = _lesson(db_session, source, TOPIC, [TOPIC], practice=True)
    db_session.commit()
    _submit(client, question, "B", "integrated-feedback")
    course = _post_course(client, subject_id=source.subject_id)
    target = db_session.get(CourseLesson, course["lessons"][0]["id"])
    target.gen_plan = {**target.gen_plan, "knowledge_points": [TOPIC]}
    db_session.commit()
    requests = []
    _provider(monkeypatch, lambda model, payload: requests.append(payload) or _valid(payload))
    assert jobs.run_one()
    lesson = client.get(_lesson_path(course)).json()
    assert lesson["generation"]["status"] == "ready"
    stub = RecordingTutorLLM()
    monkeypatch.setattr(research, "get_llm", lambda: stub)
    res = client.post(f"/api/courses/{course['id']}/tutor", json={
        "lesson_id": target.id, "question": "可以举个例子吗", "stream": False,
    })
    assert res.status_code == 200
    for payload in [requests, stub.messages]:
        text = json.dumps(payload, ensure_ascii=False)
        assert "weak_points" in text and TOPIC in text
        assert not any(value in text for value in PRIVATE)


def test_block_update_preserves_verified_material_labels(manual_client, document, monkeypatch):
    client = manual_client
    course = _post_course(client, document_ids=[document["id"]])
    assert jobs.run_one()
    lesson = client.get(_lesson_path(course)).json()
    block = lesson["lecture_blocks"][0]
    path = _lesson_path(course) + "/blocks/" + block["id"] + "/regenerate"
    revised = "先看边界条件并推演该机制为何适用，再用一组不同的输入验证条件变化带来的影响。" + block["content_md"].split("[通用]")[-1]
    monkeypatch.setattr(course_block_edit, "complete_course_text", lambda *a, **kw: revised)
    response = client.post(path, json={"expected_version": block["version"], "mode": "rewrite"})
    assert response.status_code == 200, response.text
    labels = [line for line in lesson["content_md"].splitlines() if "[L" in line]
    assert labels and labels == [line for line in response.json()["content_md"].splitlines() if "[L" in line]


def test_legacy_v4_quiz_stays_formative_after_course_delete(client, db_session):
    from app.models import Quiz
    from test_v41_feedback import TOPIC, _course, _lesson

    course = _course(db_session, "local", "检索系统")
    _, question = _lesson(db_session, course, TOPIC, [TOPIC], practice=True)
    db_session.commit()
    quiz_id = question.quiz_id
    assert client.delete("/api/courses/" + course.id).is_success
    db_session.expire_all()
    assert db_session.get(Quiz, quiz_id).activity_kind == "formative"


def test_concurrent_change_prevents_late_block_write(manual_client, monkeypatch):
    from app.models import Course

    client = manual_client
    course, lesson = ready(client)
    target = lesson["lecture_blocks"][2]
    path = _lesson_path(course) + "/blocks/" + target["id"] + "/regenerate"

    def concurrent(*args, **kwargs):
        with db.SessionLocal() as session:
            session.get(Course, course["id"]).stable_version += 1
            session.commit()
        return "只看标题会漏掉关键条件。先列出已知条件，再换一个边界值检查结论。"

    monkeypatch.setattr(course_block_edit, "complete_course_text", concurrent)
    response = client.post(path, json={"expected_version": target["version"], "mode": "rewrite"})
    assert response.status_code == 409
    assert client.get(_lesson_path(course)).json()["lecture_blocks"] == lesson["lecture_blocks"]


def test_foreign_discussions_and_blocks_denied_before_model(manual_client, monkeypatch):
    from app.config import get_settings
    from app.services.platform import auth_service

    client = manual_client
    course, lesson = ready(client)
    prefix = "/api/courses/" + course["id"]
    block = lesson["lecture_blocks"][0]
    monkeypatch.setattr(get_settings(), "auth_enabled", True)
    monkeypatch.setattr(auth_service, "_request_identity", lambda _: ("foreign", "member", None, None))
    headers = {"Origin": "http://testserver", "Cookie": "mn_session=foreign"}
    assert client.get(prefix + "/discussions", headers=headers).status_code == 404
    assert client.post(prefix + "/tutor", headers=headers, json={
        "lesson_id": lesson["id"], "block_id": block["id"], "question": "测试归属", "stream": False,
    }).status_code == 404
    path = _lesson_path(course) + "/blocks/" + block["id"] + "/regenerate"
    assert client.post(path, headers=headers, json={
        "expected_version": block["version"], "mode": "rewrite",
    }).status_code == 404


@pytest.mark.parametrize(("text", "verify"), [
    ("我总是不会算隐函数求导", False), ("我一直不懂复合函数求导。", False),
    ("我不会对 x^2 求导", True), ("求导", True), ("我不会，请帮我求导", True),
    ("我不会算隐函数求导，帮我对 x^2 求导", True),
])
def test_topic_difficulty_does_not_swallow_math_requests(text, verify):
    from app.services.agent.math_problem import needs_math_verification

    assert needs_math_verification(text) is verify
