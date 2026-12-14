"""V4 planner coverage and deadline checks against the isolated course API."""

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select
from test_course_planning import _document
from test_course_v4_generation import manual_client as isolated_course_client

from app.llm import FakeLLM
from app.models import Course, CourseLesson
from app.routers.teaching import courses as course_routes
from app.services.teaching import course_bootstrap, course_creation, course_generation, courses

manual_client = isolated_course_client


@pytest.fixture
def clock(monkeypatch):
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(course_routes, "monotonic", lambda: clock.now)
    monkeypatch.setattr(course_generation, "monotonic", lambda: clock.now)
    monkeypatch.setattr(course_bootstrap, "monotonic", lambda: clock.now)
    return clock


def test_v4_outline_balances_sources_and_reports_unanchored_documents(manual_client, db_session, monkeypatch):
    def section(topic):
        return topic, topic, f"{topic} " * 30

    dominant_topics = [f"primary{index}" for index in range(12)]
    materials = [_document(db_session, "Private dominant title", list(map(section, dominant_topics)))]
    materials.extend(_document(db_session, f"Private title {index}", [section(f"secondary{index}")])
                     for index in range(6))
    document_ids = [document_id for document_id, _ in materials]
    captured = []

    class RecordingPlanner(FakeLLM):
        def chat_with_usage(self, messages, **options):
            captured.append(messages[1]["content"])
            return super().chat_with_usage(messages, **options)

    monkeypatch.setattr(course_creation, "get_course_writer", RecordingPlanner)
    response = manual_client.post("/api/courses/generate", json={
        "engine_version": 4, "title": "多资料课程", "goal": " ".join(dominant_topics),
        "document_ids": document_ids, "course_spec": {"pace": "quick"},
    })
    assert response.status_code == 200, response.text
    payload, = captured
    sources = json.loads(payload)["sources"]
    first_sources = sources[:len(materials)]
    assert {source["document_number"] for source in first_sources} == set(range(1, len(materials) + 1)), [
        (source["document_number"], source["heading"]) for source in sources
    ]
    assert {source["heading"] for source in first_sources} >= {f"secondary{index}" for index in range(6)}
    assert all(set(source) == {"topic_id", "document_number", "heading", "text"} for source in sources)
    for document_id, chunks in materials:
        assert document_id not in payload
        assert all(chunk.id not in payload and chunk.locator not in payload for chunk in chunks)

    course = response.json()
    lessons = db_session.scalars(select(CourseLesson).where(CourseLesson.course_id == course["id"]))
    anchored_ids = {source["document_id"] for lesson in lessons for source in lesson.gen_plan["evidence"]}
    assert course["total_lessons"] == 4
    assert len(anchored_ids) == 4 and anchored_ids < set(document_ids)
    assert f"大纲直接选用 4/{len(materials)} 份资料" in course["bootstrap_meta"]["coverage_gaps"][0]


def test_v4_outline_accepts_a_model_response_after_ten_seconds(manual_client, clock, monkeypatch):
    budgets = []

    class SlowPlanner(FakeLLM):
        def chat_with_usage(self, messages, **options):
            budgets.append(options["timeout"])
            clock.now += 11.0
            return super().chat_with_usage(messages, **options)

    monkeypatch.setattr(course_creation, "get_course_writer", SlowPlanner)
    response = manual_client.post("/api/courses/generate", json={"engine_version": 4, "title": "合成课程"})

    assert course_creation.OUTLINE_SECONDS == 25.0
    assert len(budgets) == 1 and 11.0 < budgets[0] <= 25.0
    assert response.status_code == 200, response.text
    assert response.json()["engine_version"] == 4


def test_v4_outline_expiry_rolls_back_flushed_rows_and_same_request_recovers(
    manual_client, db_session, clock, monkeypatch,
):
    original = courses.course_detail
    flushed = []

    def expire_first_write(session, course):
        detail = original(session, course)
        if not flushed:
            flushed.append(len(detail.lessons))
            clock.now += 26.0
        return detail

    monkeypatch.setattr(courses, "course_detail", expire_first_write)
    request = {"engine_version": 4, "title": "回滚样例", "request_id": "outline-retry",
               "course_spec": {"pace": "quick"}}
    replay_path = f"/api/courses/generation/{request['request_id']}"

    expired = manual_client.post("/api/courses/generate", json=request)
    assert expired.status_code == 504, expired.text
    assert flushed == [4]
    assert manual_client.get(replay_path).status_code == 404
    assert db_session.scalar(select(func.count()).select_from(Course)) == 0
    assert db_session.scalar(select(func.count()).select_from(CourseLesson)) == 0
    db_session.rollback()

    recovered = manual_client.post("/api/courses/generate", json=request)
    assert recovered.status_code == 200, recovered.text
    assert recovered.json() == manual_client.get(replay_path).json()
    assert db_session.scalar(select(func.count()).select_from(Course)) == 1
    assert db_session.scalar(select(func.count()).select_from(CourseLesson)) == 4


def test_same_generic_heading_in_unrelated_documents_does_not_merge(db_session):
    from app.services.teaching.course_evidence import course_topics, outline_sources

    docs = [_document(db_session, title, [("核心概念", title, text * 6)])[0] for title, text in (
        ("计算机", "哈希表的冲突通过开放寻址来处理。"),
        ("微积分", "导数表示函数在给定点的瞬时变化率。"),
        ("经济学", "需求弹性用于衡量商品价格改变对销量的影响。"),
    )]
    topics, _ = course_topics(db_session, "local", docs, "", rank=False, diversify=True)
    sources, _ = outline_sources(topics, compact=True)
    assert len(topics) == 3
    assert {s["document_id"] for s in sources} == set(docs)


def test_v4_planner_uses_only_scoped_topic_for_evidence(monkeypatch):
    import time

    from app.schemas.course_spec import normalize_spec
    from app.services.teaching import course_planning

    sources = [{"topic_id": 17, "source_id": 4, "heading": "求导", "text": "导数表示函数在给定点的瞬时变化率。",
                "document_id": "selected", "chunk_id": "local", "locator": "p.1"}]

    def respond(model, messages, **kwargs):
        assert "source_id" not in messages[1]["content"]
        return json.dumps({"title": "微积分", "lessons": [
            {"title": "理解导数", "objectives": ["解释导数"], "assessment_focus": "瞬时变化率",
             "topic_id": 17, "source_ids": [999], "evidence": [{"document_id": "foreign"}]},
        ]})

    monkeypatch.setattr(course_planning, "complete_course_text", respond)
    plan = course_planning.outline_v4(
        title="微积分", goal="", spec=normalize_spec(None, learner_level=None, duration_hours=4),
        subject=None, sources=sources, introductions=[], model=None, deadline=time.monotonic() + 25,
    )
    assert plan.lessons[0].source_ids == []
    anchor, = plan.lessons[0].evidence
    assert anchor["document_id"] == "selected" and anchor["quote"] == sources[0]["text"]
    sources[0]["topic_id"] = 18
    with pytest.raises(ValueError, match="独立主题"):
        course_planning.outline_v4(
            title="微积分", goal="", spec=normalize_spec(None, learner_level=None, duration_hours=4),
            subject=None, sources=sources, introductions=[], model=None, deadline=time.monotonic() + 25,
        )


@pytest.mark.parametrize("version", [3, 4])
@pytest.mark.parametrize("field", ["title", "goal"])
def test_topic_timeout_saves_one_general_draft(manual_client, clock, monkeypatch, version, field):
    calls = []

    class TimeoutModel:
        def chat_with_usage(self, messages, *, timeout, **kwargs):
            calls.append(timeout)
            clock.now += timeout
            raise TimeoutError

        chat_once = chat_with_usage

    monkeypatch.setattr(course_creation, "get_course_writer", TimeoutModel)
    monkeypatch.setattr(course_bootstrap, "get_fast_llm", TimeoutModel)
    payload = {"engine_version": version, field: "线性代数", "document_ids": [], "request_id": "topic-timeout"}
    if version == 4:
        payload["course_spec"] = {"pace": "custom", "target_lessons": 24}
    response = manual_client.post("/api/courses/generate", json=payload)
    assert response.status_code == 200, response.text
    course = response.json()
    assert course["bootstrap_meta"]["degraded"] and course["bootstrap_meta"]["partial_fallback"]
    assert not course["source_document_ids"] and "[通用]" in course["description"]
    assert len({lesson["title"] for lesson in course["lessons"]}) == (24 if version == 4 else 6)
    if version == 4:
        assert all(lesson["generation"]["status"] == "pending" for lesson in course["lessons"])
    else:
        assert all("[通用]" in lesson["content_md"] for lesson in course["lessons"])
    replay = manual_client.post("/api/courses/generate", json=payload)
    assert replay.json()["id"] == course["id"]
    assert len(calls) == (1 if version == 4 else 2)
    assert sum(calls) < (25 if version == 4 else 45)


def test_legacy_content_timeout_preserves_valid_outline(manual_client, monkeypatch):
    class SlowWriter(FakeLLM):
        def chat_once(self, messages, **kwargs):
            if "任务：课时内容" in messages[0]["content"]:
                raise TimeoutError
            return super().chat_once(messages, **kwargs)

    monkeypatch.setattr(course_bootstrap, "get_fast_llm", SlowWriter)
    response = manual_client.post("/api/courses/generate", json={"title": "函数极限"})
    assert response.status_code == 200, response.text
    course = response.json()
    assert course["bootstrap_meta"]["degraded"]
    assert all("讲义暂未生成" in lesson["content_md"] for lesson in course["lessons"])
    assert "基本对象" in course["lessons"][0]["title"]


def test_grounded_timeout_never_substitutes_topic_draft(manual_client, document, monkeypatch):
    class SlowPlanner:
        def chat_with_usage(self, *args, **kwargs):
            raise TimeoutError

    monkeypatch.setattr(course_creation, "get_course_writer", SlowPlanner)
    response = manual_client.post("/api/courses/generate", json={
        "engine_version": 4, "title": "测试", "document_ids": [document["id"]], "request_id": "grounded-timeout",
    })
    assert response.status_code == 504, response.text
    assert manual_client.get("/api/courses/generation/grounded-timeout").status_code == 404
