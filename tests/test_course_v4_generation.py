import json
import socket
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from threading import Event, Thread
from time import monotonic, sleep
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
import uvicorn
from PIL import Image
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app import db
from app.config import get_settings
from app.llm import FakeLLM, LLMClient
from app.main import app
from app.models import (
    Chapter, Course, CourseLesson, Document, KnowledgeEvidence, KnowledgePoint, LectureBlock, LessonPoint, now,
)
from app.models.auth_models import AuthAccount
from app.routers.materials import ocr as ocr_router
from app.services.materials import documents
from app.services.platform import auth_service
from app.services.platform.auth_context import bound_user_llm_override, current_user_id, current_user_role
from app.services.platform.user_llm_secrets import UserLLMOverride
from app.services.teaching import course_creation, course_evidence, course_lesson_jobs as jobs
from app.services.teaching import course_lesson_writer as writer
from app.services.teaching import lesson_refiner


@pytest.fixture
def manual_client(monkeypatch, request):
    async def keep_queue_still(stop):
        await stop.wait()

    monkeypatch.setattr(jobs, "worker_loop", keep_queue_still)
    return request.getfixturevalue("client")


def _post_course(client, **fields):
    response = client.post("/api/courses/generate", json={"engine_version": 4, "title": "演示课程", **fields})
    assert response.status_code == 200, response.text
    return response.json()


def _generation(client, course):
    response = client.get(f"/api/courses/{course['id']}/generation")
    assert response.status_code == 200, response.text
    return response.json()


def _lesson_path(course, index=0):
    return f"/api/courses/{course['id']}/lessons/{course['lessons'][index]['id']}"


def _provider(monkeypatch, result):
    class LocalProvider:
        def __init__(self, model):
            self.model = model

        def chat_with_usage(self, messages, *, json_mode, max_tokens, timeout, include_finish_reason):
            assert not json_mode and include_finish_reason and max_tokens <= 4400 and timeout > 0
            return result(self.model, json.loads(messages[1]["content"]))

    monkeypatch.setattr(writer, "get_llm", lambda: LocalProvider("primary"))
    monkeypatch.setattr(writer, "get_course_writer", lambda: LocalProvider("fast"))


def _valid(payload):
    return {"content": writer.fake_lesson_markdown(payload), "finish_reason": "stop"}


def test_opt_in_default_spec_replay_and_legacy_http(manual_client):
    old = manual_client.post("/api/courses/generate", json={"title": "旧练习课"}).json()
    assert old["lessons"][0]["content_md"]
    assert "engine_version" not in old and "generation" not in old["lessons"][0]
    assert _generation(manual_client, old)["engine_version"] == 3
    assert manual_client.get(_lesson_path(old)).json()["generation"]["status"] == "ready"

    created = _post_course(manual_client, request_id="spec-default", learner_level=" 已会基本概念 ")
    assert created["engine_version"] == 4
    assert created["generation_version"] == 1
    assert created["course_spec"] == {
        "learner_level": "已会基本概念", "goal_type": "快速上手实操", "teaching_style": "实战带练",
        "pace": "standard", "target_lessons": 6, "duration_hours": 8,
        "focus_constraints": {"tags": [], "notes": "", "chapter_ids": []},
    }
    assert created["progress"]["next_lesson"] is None
    assert all(row["content_md"] == "" and row["generation"]["status"] == "pending"
               for row in created["lessons"])
    assert manual_client.get("/api/courses/generation/spec-default").json() == created
    assert _post_course(manual_client, request_id="spec-default", title="重放") == created
    assert _generation(manual_client, created)["counts"] == {
        "pending": 6, "researching": 0, "generating": 0, "ready": 0, "failed": 0,
    }
    listed = manual_client.get("/api/courses").json()
    assert next(row for row in listed if row["id"] == created["id"])["engine_version"] == 4
    assert "engine_version" not in next(row for row in listed if row["id"] == old["id"])
    assert manual_client.get("/openapi.json").status_code == 200


@pytest.mark.parametrize(("pace", "target"), [("quick", 4), ("deep", 8), ("custom", 5)])
def test_course_spec_preferences(manual_client, pace, target):
    spec = {"pace": pace, "target_lessons": target, "duration_hours": 3,
            "learner_level": "已能说明核心定义", "goal_type": "完善数值项目",
            "teaching_style": " 用反例引导 ", "focus_constraints": {"tags": ["Python", "Python"], "notes": " 只用标准库 "}}
    course = _post_course(manual_client, course_spec=spec, duration_hours=8, learner_level="初学")
    assert len(course["lessons"]) == target
    assert course["course_spec"]["duration_hours"] == 3
    assert course["course_spec"]["learner_level"] == "已能说明核心定义"
    assert course["course_spec"]["teaching_style"] == "用反例引导"
    assert course["course_spec"]["focus_constraints"] == {"tags": ["Python"], "notes": "只用标准库", "chapter_ids": []}


def test_selected_teaching_excerpt_can_reduce_coverage(manual_client, document):
    course = _post_course(manual_client, title=None, document_ids=[document["id"]],
                          course_spec={"pace": "deep"})
    assert 1 <= len(course["lessons"]) < course["course_spec"]["target_lessons"] == 8
    assert course["source_document_ids"] == [document["id"]]
    assert "资料覆盖" in course["bootstrap_meta"]["coverage_gaps"][0]
    with db.SessionLocal() as session:
        lesson = session.get(CourseLesson, course["lessons"][0]["id"])
        assert lesson.gen_plan["evidence"][0]["document_id"] == document["id"]
    assert jobs.run_one()
    lesson = manual_client.get(_lesson_path(course)).json()
    assert lesson["generation"]["status"] == "ready"
    assert "[L1]" in lesson["content_md"]


def test_chapter_selection_is_validated_and_can_supply_documents(manual_client, document):
    subject_id = manual_client.post("/api/subjects", json={"name": "范围测试"}).json()["id"]
    with db.SessionLocal() as session:
        chapter = Chapter(user_id="local", subject_id=subject_id, name="材料基础")
        foreign = Chapter(user_id="other", subject_id=subject_id, name="别人的章节")
        session.add_all([chapter, foreign])
        session.flush()
        session.get(Document, document["id"]).chapter_id = chapter.id
        session.commit()
        chapter_id, foreign_id = chapter.id, foreign.id
    scoped = _post_course(manual_client, subject_id=subject_id,
                          course_spec={"focus_constraints": {"chapter_ids": [chapter_id]}})
    assert scoped["source_document_ids"] == [document["id"]]
    wrong = manual_client.post("/api/courses/generate", json={
        "engine_version": 4, "title": "无权限",
        "course_spec": {"focus_constraints": {"chapter_ids": [foreign_id]}},
    })
    assert wrong.status_code == 404


def test_pending_guards_and_full_owner_chain(manual_client, monkeypatch):
    subject_id = manual_client.post("/api/subjects", json={"name": "临时学科"}).json()["id"]
    course = _post_course(manual_client, subject_id=subject_id)
    other = _post_course(manual_client)
    base = _lesson_path(course)
    lesson_id = course["lessons"][0]["id"]
    with db.SessionLocal() as session:
        foreign_block = LectureBlock(course_id=other["id"], lesson_id=lesson_id, order_index=0,
                                     title="错误归属", content_md="无权读取")
        session.add(foreign_block)
        session.commit()
        fake_block_id = foreign_block.id
    assert manual_client.get(f"/api/learning/blocks/{fake_block_id}").status_code == 404
    assert manual_client.get(f"/api/courses/{other['id']}/lessons/{lesson_id}").status_code == 404
    assert manual_client.post(f"/api/courses/{other['id']}/lessons/{lesson_id}/generation/retry",
                              json={"expected_attempt": 0}).status_code == 404
    assert manual_client.patch(base, json={"content_md": "冒充已生成"}).status_code == 409
    for action, payload in (
        ("start", {}), ("complete", {"self_completed": True}), ("master", {}), ("exercise", {}),
        ("blocks", {}), ("regenerate", {}),
        ("micro-check", {"question": "如何区别适用条件？", "answer": "尚不确定"}),
    ):
        response = manual_client.post(f"{base}/{action}", json=payload)
        assert response.status_code == 409, (action, response.text)
    assert manual_client.post(f"/api/courses/{course['id']}/tutor",
                              json={"lesson_id": lesson_id, "question": "怎么做"}).status_code == 409
    assert manual_client.get(f"/api/learning/start?subject_id={subject_id}&lesson_id={lesson_id}").status_code == 409

    assert jobs.run_one()
    result = manual_client.get(base).json()
    assert result["generation"]["status"] == "ready"
    assert manual_client.post(f"{base}/start").status_code == 200
    grade = lesson_refiner._MicroCheckGrade(
        passed=True, score=1, feedback="答对", key_points_covered=["目标"], missing_points=[],
    )
    monkeypatch.setattr(lesson_refiner, "_judge_micro_check", lambda *_: grade)
    with db.SessionLocal() as session:
        point = KnowledgePoint(user_id="local", name="临时要点", subject_id=subject_id)
        session.add(point)
        session.flush()
        session.add(LessonPoint(lesson_id=lesson_id, point_id=point.id, order_index=0))
        session.commit()
    response = manual_client.post(f"{base}/micro-check", json={"question": "任意题目", "answer": "任意答案"})
    assert response.status_code == 200, response.text
    assert response.json()["evidence_recorded"] == 0
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(KnowledgeEvidence)) == 0


def test_first_readable_course_priority_and_retry_reuses_checkpoint(manual_client, monkeypatch):
    first = _post_course(manual_client, course_spec={"pace": "quick"})
    second = _post_course(manual_client, course_spec={"pace": "quick"})
    bad_title = first["lessons"][1]["title"]
    state = {"break_second": False}
    calls, researched = [], []
    actual = course_evidence.v4_lesson_sources

    def research(session, user, documents, plan):
        researched.append(plan["title"])
        return actual(session, user, documents, plan)

    monkeypatch.setattr(course_evidence, "v4_lesson_sources", research)

    def respond(model, payload):
        title = payload["title"]
        calls.append((model, title))
        if state["break_second"] and title == bad_title:
            return {**_valid(payload), "finish_reason": "length"}
        return _valid(payload)

    _provider(monkeypatch, respond)
    assert jobs.run_one() and jobs.run_one()
    assert _generation(manual_client, first)["counts"]["ready"] == 1
    assert _generation(manual_client, second)["counts"]["ready"] == 1
    state["break_second"] = True
    assert jobs.run_one()
    failed = _generation(manual_client, first)
    assert failed["lessons"][1] == {
        "lesson_id": first["lessons"][1]["id"], "order_index": 2, "status": "failed", "attempt": 0,
        "error": {"code": "incomplete", "message": "模型未完整生成讲义，请重试", "retryable": True},
        "notice": None, "retryable": True,
    }
    assert calls[-2:] == [("primary", bad_title), ("fast", bad_title)]
    assert manual_client.get(_lesson_path(first)).json()["content_md"]
    assert manual_client.get(_lesson_path(first, 1)).json()["content_md"] == ""
    endpoint = f"{_lesson_path(first, 1)}/generation/retry"
    with ThreadPoolExecutor(max_workers=2) as executor:
        answers = list(executor.map(lambda _: manual_client.post(endpoint, json={"expected_attempt": 0}), range(2)))
    assert [response.status_code for response in answers] == [202, 202]
    assert answers[0].json() == answers[1].json()
    assert answers[0].json()["generation_version"] == failed["generation_version"] + 1
    assert answers[0].json()["lesson"]["attempt"] == 1
    assert manual_client.post(endpoint, json={"expected_attempt": 1}).status_code == 409
    state["break_second"] = False
    assert jobs.run_one()
    assert _generation(manual_client, first)["lessons"][1]["status"] == "ready"
    assert researched.count(bad_title) == 1
    assert manual_client.post(endpoint, json={"expected_attempt": 0}).status_code == 409


def test_expired_jobs_restart_and_fence_out_late_results(manual_client):
    course = _post_course(manual_client)
    identifier = course["lessons"][0]["id"]
    with db.SessionLocal() as session:
        old_job = jobs.claim_next(session)
        assert _generation(manual_client, course)["counts"]["researching"] == 1
        old_prepared = jobs.prepare_job(session, old_job)
    restarted_engine = db.make_engine(str(db.engine.url))
    restarted_sessions = sessionmaker(bind=restarted_engine)
    try:
        for expected in (1, None):
            with db.SessionLocal() as session:
                row = session.get(CourseLesson, identifier)
                row.gen_lease_expires_at = now() - timedelta(seconds=1)
                session.commit()
            with restarted_sessions() as session:
                claimed = jobs.claim_next(session)
            if expected is not None:
                assert claimed.lesson_id == identifier and claimed.attempt == expected and claimed.token != old_job.token
            else:
                assert claimed.lesson_id != identifier
    finally:
        restarted_engine.dispose()
    snapshot = _generation(manual_client, course)
    assert snapshot["lessons"][0]["status"] == "failed"
    assert snapshot["lessons"][0]["error"]["code"] == "lease_expired"
    with db.SessionLocal() as session:
        assert not jobs.publish_job(session, old_job, old_prepared, writer.LessonMarkdown("迟到结果", None))
    with db.SessionLocal() as session:
        second_prepared = jobs.prepare_job(session, claimed)
        assert second_prepared is not None
    assert manual_client.delete(f"/api/courses/{course['id']}").status_code == 200
    with db.SessionLocal() as session:
        assert not jobs.publish_job(session, claimed, second_prepared, writer.LessonMarkdown("删除后返回", None))
        assert session.get(CourseLesson, identifier) is None


def test_ocr_admission_keeps_background_work_pending(manual_client, monkeypatch):
    course = _post_course(manual_client)
    entered, release = Event(), Event()
    upload = BytesIO()
    Image.new("RGB", (10, 10), "white").save(upload, format="PNG")
    image = upload.getvalue()

    def preview(*args):
        entered.set()
        assert release.wait(5)
        return {"text": "合成 OCR"}

    def post(mode):
        return manual_client.post(f"/api/ocr/preview?mode={mode}", files={"file": ("demo.png", image, "image/png")})

    monkeypatch.setattr(ocr_router, "_fast_preview", preview)
    monkeypatch.setattr(ocr_router, "_vision_preview", lambda *_: {"text": "合成视觉 OCR"})
    monkeypatch.setattr(ocr_router.ocr_vision, "vision_available", lambda *_: True)
    with ThreadPoolExecutor(max_workers=1) as executor:
        running = executor.submit(post, "fast")
        try:
            assert entered.wait(5)
            assert not jobs.run_one()
            assert _generation(manual_client, course)["counts"]["pending"] == 6
            for mode in ("fast", "vision"):
                busy = post(mode)
                assert busy.status_code == 503 and busy.headers["Retry-After"] == "2"
            assert manual_client.get("/api/ocr/capabilities").status_code == 200
        finally:
            release.set()
        assert running.result(timeout=5).json()["text"] == "合成 OCR"
    assert post("vision").json()["text"] == "合成视觉 OCR"
    assert jobs.run_one()
    assert _generation(manual_client, course)["counts"]["ready"] == 1


@pytest.mark.parametrize("kind", ["blank", "thin", "leak", "truncated"])
def test_invalid_markdown_fails_one_lesson_after_two_provider_requests(manual_client, monkeypatch, kind):
    course = _post_course(manual_client)
    attempts = []

    def bad(model, payload):
        attempts.append(model)
        response = _valid(payload)
        if kind == "blank":
            return {**response, "content": " "}
        if kind == "thin":
            return {**response, "content": "## 核心概念\n稍后补充"}
        if kind == "leak":
            return {**response, "content": response["content"] + "\n**参考答案：** 核对三角形的三条边。"}
        return {**response, "finish_reason": "length"}

    _provider(monkeypatch, bad)
    assert jobs.run_one()
    assert attempts == ["primary", "fast"]
    job = _generation(manual_client, course)
    assert job["counts"] == {"pending": 5, "researching": 0, "generating": 0, "ready": 0, "failed": 1}
    assert job["lessons"][0]["error"]["code"] == ("incomplete" if kind == "truncated" else "invalid_markdown")
    assert manual_client.get(_lesson_path(course)).json()["content_md"] == ""


def test_unverified_companion_references_are_removed(manual_client, document, monkeypatch):
    with db.SessionLocal() as session:
        session.get(Document, document["id"]).title = "材料 ![外部图](https://image.example/demo)"
        session.commit()
    course = _post_course(manual_client, document_ids=[document["id"]])

    def references(model, payload):
        assert model == "primary"
        result = _valid(payload)
        result["content"] = result["content"].replace("## 完整示例", (
            "伪造结论称任何孔径都会产生十倍应力 [L1]。\n"
            "另一个例子并不适用于所有材料 [L99](https://invalid.example/fixture)。\n\n"
            "> [L99] 假来源条目\n\n## 完整示例"
        ))
        return result

    _provider(monkeypatch, references)
    assert jobs.run_one()
    lesson = manual_client.get(_lesson_path(course)).json()
    assert lesson["generation"]["status"] == "ready"
    assert "已移除未核验" in lesson["generation"]["notice"]
    assert "[L1]" in lesson["content_md"] and "[L99]" not in lesson["content_md"]
    assert "invalid.example" not in lesson["content_md"] and "假来源条目" not in lesson["content_md"]
    assert "![外部图](" not in lesson["content_md"]
    assert "十倍应力 [L1]" not in lesson["content_md"]


def test_scope_changed_during_generation_is_rechecked_before_publish(manual_client, document, monkeypatch):
    course = _post_course(manual_client, document_ids=[document["id"]])

    def archive_document(model, payload):
        assert model == "primary" and payload["sources"]
        with db.SessionLocal() as session:
            session.get(Document, document["id"]).doc_role = "answer"
            session.commit()
        return _valid(payload)

    _provider(monkeypatch, archive_document)
    assert jobs.run_one()
    assert _generation(manual_client, course)["lessons"][0]["error"]["code"] == "sources_changed"
    assert manual_client.get(_lesson_path(course)).json()["content_md"] == ""
    assert manual_client.post(f"{_lesson_path(course)}/generation/retry",
                              json={"expected_attempt": 0}).status_code == 202
    assert jobs.run_one()
    assert _generation(manual_client, course)["lessons"][0]["error"]["code"] == "sources_changed"


def test_current_owner_role_and_models_are_bound_and_other_users_get_404(manual_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_enabled", True)
    monkeypatch.setattr(auth_service, "_request_identity",
                        lambda token: (token, "member", None, None) if token in {"alice", "bob"} else None)
    for name in ("alice", "bob"):
        with db.SessionLocal() as session:
            session.add(AuthAccount(user_id=name, username=name, display_name=name, password_hash="synthetic"))
            session.commit()
    alice = {"Origin": "http://testserver", "Cookie": "mn_session=alice"}
    bob = {"Origin": "http://testserver", "Cookie": "mn_session=bob"}
    payload = {"engine_version": 4, "title": "角色配置验证", "request_id": "tenant-local"}
    created = manual_client.post("/api/courses/generate", json=payload, headers=alice)
    assert created.status_code == 200, created.text
    course = created.json()
    for path in (f"/api/courses/{course['id']}/generation", _lesson_path(course),
                 "/api/courses/generation/tenant-local"):
        assert manual_client.get(path, headers=bob).status_code == 404
    assert manual_client.post(f"{_lesson_path(course)}/generation/retry", json={"expected_attempt": 0},
                              headers=bob).status_code == 404
    with db.SessionLocal() as session:
        session.get(AuthAccount, "alice").role = "admin"
        session.commit()
    monkeypatch.setattr(jobs, "build_user_llm_override",
                        lambda session, owner: UserLLMOverride(model=f"{owner}-current-model"))

    def observe(model, payload):
        assert current_user_id() == "alice" and current_user_role() == "admin"
        assert bound_user_llm_override().model == "alice-current-model"
        return _valid(payload)

    _provider(monkeypatch, observe)
    assert jobs.run_one()
    assert manual_client.get(_lesson_path(course), headers=alice).json()["generation"]["status"] == "ready"


def test_provider_metadata_uses_same_request_and_preserves_legacy_shape():
    requests = []

    def complete(**options):
        requests.append(options)
        return SimpleNamespace(choices=[SimpleNamespace(
            message=SimpleNamespace(content="同一次响应"), finish_reason="length",
        )], usage=None)

    llm = LLMClient.__new__(LLMClient)
    llm.model, llm.disable_thinking = "synthetic", False
    llm.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete)))
    assert llm.chat_with_usage([], include_finish_reason=True) == {
        "content": "同一次响应", "usage": None, "finish_reason": "length",
    }
    assert len(requests) == 1
    assert llm.chat_with_usage([]) == {"content": "同一次响应", "usage": None}
    assert llm.chat_once([]) == "同一次响应"


def test_outline_write_lock_is_inside_budget_and_leaves_no_courses(manual_client, monkeypatch):
    monkeypatch.setattr(course_creation, "OUTLINE_SECONDS", 0.8)
    payload = {"engine_version": 4, "title": "写锁预算", "request_id": "write-budget"}
    with db.engine.connect() as connection:
        connection.execute(text("BEGIN IMMEDIATE"))
        response = manual_client.post("/api/courses/generate", json=payload)
        assert response.status_code == 504, response.text
        connection.rollback()
    assert manual_client.get("/api/courses/generation/write-budget").status_code == 404
    assert manual_client.post("/api/courses/generate", json=payload).status_code == 200


def _wait_for(predicate, *, timeout=6):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        result = predicate()
        if result:
            return result
        sleep(0.02)
    pytest.fail("等待测试状态超时")


def test_real_http_wall_timeout_first_lesson_and_independent_failure(tmp_path, monkeypatch):
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'http-m1.db').as_posix()}")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
    monkeypatch.setattr(documents, "STORAGE_ROOT", tmp_path)
    release_outline, outline_exited = Event(), Event()
    second_entered, release_second = Event(), Event()

    monkeypatch.setattr(course_creation, 'OUTLINE_SECONDS', 10.0)

    class SlowOutline(FakeLLM):
        def chat_with_usage(self, messages, **options):
            if json.loads(messages[1]["content"])["title"] == "超时合成课程":
                try:
                    assert release_outline.wait(18)
                finally:
                    outline_exited.set()
            return super().chat_with_usage(messages, **options)

    monkeypatch.setattr(course_creation, "get_course_writer", SlowOutline)

    def lesson_response(model, payload):
        if payload["title"].startswith("第 2 课"):
            second_entered.set()
            assert release_second.wait(7)
            return {**_valid(payload), "finish_reason": "length"}
        return _valid(payload)

    _provider(monkeypatch, lesson_response)
    transport = socket.socket()
    transport.bind(("127.0.0.1", 0))
    port = transport.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, lifespan="on", ws="none"))
    thread = Thread(target=server.run, kwargs={"sockets": [transport]}, daemon=True)
    thread.start()

    def http(path, body=None):
        request = Request(f"http://127.0.0.1:{port}/api{path}",
                          data=json.dumps(body).encode() if body is not None else None,
                          headers={"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=14) as response:
                return response.status, json.load(response)
        except HTTPError as response:
            with response:
                return response.code, json.load(response)

    try:
        _wait_for(lambda: server.started)
        started = monotonic()
        code, failure = http("/courses/generate", {
            "engine_version": 4, "title": "超时合成课程", "request_id": "wall-timeout",
        })
        elapsed = monotonic() - started
        assert code == 504 and 9.5 <= elapsed < 11.5, (code, elapsed, failure)
        release_outline.set()
        assert outline_exited.wait(3)
        assert http("/courses/generation/wall-timeout")[0] == 404
        with db.SessionLocal() as session:
            assert session.scalar(select(func.count()).select_from(Course)) == 0

        request = {"engine_version": 4, "title": "合成样例", "request_id": "m1-http", "course_spec": {"pace": "quick"}}
        started = monotonic()
        code, created = http("/courses/generate", request)
        outline_elapsed = monotonic() - started
        assert code == 200 and created["total_lessons"] == 4 and outline_elapsed < 10
        assert http("/courses/generation/wall-timeout")[0] == 404
        assert all(lesson["generation"]["status"] == "pending" for lesson in created["lessons"])
        course_id = created["id"]
        assert second_entered.wait(6)
        code, status = http(f"/courses/{course_id}/generation")
        assert code == 200 and status["counts"] == {
            "pending": 2, "researching": 0, "generating": 1, "ready": 1, "failed": 0,
        }
        code, first = http(f"/courses/{course_id}/lessons/{created['lessons'][0]['id']}")
        assert code == 200 and first["content_md"] and first["generation"]["status"] == "ready"
        assert [block["block_kind"] for block in first["lecture_blocks"]] == [
            "concept_explain", "worked_example", "pitfall_warning", "micro_check",
        ]
        release_second.set()

        def failed_second():
            _, current = http(f"/courses/{course_id}/generation")
            return current if current["lessons"][1]["status"] == "failed" else None

        failed = _wait_for(failed_second)["lessons"][1]
        retry_http, receipt = http(
            f"/courses/{course_id}/lessons/{created['lessons'][1]['id']}/generation/retry", {"expected_attempt": 0},
        )
        assert retry_http == 202 and receipt["lesson"]["attempt"] == 1
        assert http("/courses/generation/m1-http")[1]["id"] == course_id
        print(f"HTTP fixture outline={outline_elapsed:.3f}s timeout={elapsed:.3f}s "
              f"poll={status['counts']} first={first['generation']['status']} "
              f"failure={failed['error']['code']} retry={receipt['lesson']['status']}")
        def redact(value):
            if isinstance(value, dict):
                return {key: redact(item) for key, item in value.items()}
            if isinstance(value, list):
                return [redact(item) for item in value]
            ids = {course_id: "course-id"} | {
                item["id"]: f"lesson-{index}" for index, item in enumerate(created["lessons"], 1)
            }
            return ids.get(value, value) if isinstance(value, str) else value

        examples = {
            "created": {key: created[key] for key in ("engine_version", "generation_version", "course_spec")},
            "poll": status,
            "first": {"id": first["id"], "generation": first["generation"],
                      "content_md": first["content_md"].splitlines()[0]},
            "failure": failed,
            "retry": receipt,
        }
        print("HTTP examples " + json.dumps(redact(examples), ensure_ascii=False))
    finally:
        release_outline.set()
        release_second.set()
        server.should_exit = True
        thread.join(9)
        engine.dispose()
        assert not thread.is_alive()
