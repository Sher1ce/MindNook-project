"""Exercise the v4.1 course entry points against a temporary SQLite database."""

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select
from test_course_planning import _document
from test_course_spec_drafts import _conversation, _draft, _model
from test_course_v4_generation import manual_client as isolated_course_client

from app.llm import FakeLLM
from app.models import Course, CourseLesson, Document
from app.routers.teaching import courses as course_routes
from app.schemas.course_generation import lesson_plan_chapter
from app.services.teaching import course_creation, course_generation

manual_client = isolated_course_client


def _generate(client, course_spec, **fields):
    return client.post("/api/courses/generate", json={
        "engine_version": 4, "title": "课程规划验证", "course_spec": course_spec, **fields,
    })


@pytest.fixture
def recordings(monkeypatch):
    calls = []

    class Planner(FakeLLM):
        def chat_with_usage(self, messages, **options):
            calls.append((list(messages), options))
            return super().chat_with_usage(messages, **options)

    monkeypatch.setattr(course_creation, "get_course_writer", Planner)
    return calls


@pytest.mark.parametrize(("spec", "target", "unit_plan"), [
    ({"pace": "custom", "target_lessons": 3}, 3, False),
    ({"pace": "custom", "target_lessons": 12}, 12, True),
    ({"pace": "custom", "target_lessons": 24}, 24, True),
    ({"pace": "quick"}, 4, False),
    ({"pace": "standard"}, 6, False),
    ({"pace": "deep"}, 8, False),
    ({"pace": "adaptive", "target_lessons": 24}, 6, False),
])
def test_course_sizes_and_public_chapters(manual_client, recordings, spec, target, unit_plan):
    response = _generate(manual_client, spec)
    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["total_lessons"] == detail["course_spec"]["target_lessons"] == target
    assert [lesson["order_index"] for lesson in detail["lessons"]] == list(range(1, target + 1))
    assert all(lesson["content_md"] == "" and "gen_plan" not in lesson for lesson in detail["lessons"])
    lesson = detail["lessons"][0]
    single = manual_client.get(f"/api/courses/{detail['id']}/lessons/{lesson['id']}").json()
    assert "gen_plan" not in single and single["chapter"] == lesson["chapter"]
    assert bool(lesson["chapter"]) is unit_plan
    (messages, options), = recordings
    assert ("topic_cards" in json.loads(messages[1]["content"])) is unit_plan
    assert 0 < options["timeout"] <= 25


@pytest.mark.parametrize("target", [2, 25, 3.0, True, "12", None])
def test_custom_size_is_a_bounded_integer(manual_client, target):
    response = _generate(manual_client, {"pace": "custom", "target_lessons": target})
    assert response.status_code == 422


def _section(index):
    term = f"concept{index:02}"
    # Distinct material themes with excerpts long enough to exercise input compression.
    passage = f"{term} models{index} inputs{index} computes{index} outputs{index}. "
    return f"主题 {term}", term, passage * 12


def test_large_materials_global_coverage_and_scope(manual_client, db_session, recordings):
    materials = [_document(db_session, f"私有标题 {group}", [_section(i) for i in range(group, group + 6)])
                 for group in range(0, 36, 6)]
    ids = [doc_id for doc_id, _ in materials]
    foreign, _ = _document(db_session, "其他用户资料", [_section(80)], user="foreign")
    response = _generate(manual_client, {"pace": "adaptive"}, document_ids=ids, goal="全面学习所选主题")
    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["course_spec"]["target_lessons"] == detail["total_lessons"] == 24
    assert "36 个候选资料主题中，24 个" in detail["bootstrap_meta"]["coverage_gaps"][-1]
    (messages, options), = recordings
    raw = messages[1]["content"]
    cards = json.loads(raw)["topic_cards"]
    assert len(raw.encode()) <= 7680 and len(cards) == 36 and options["max_tokens"] <= 4100
    assert {number for _, numbers, _, _ in cards for number in numbers} == set(range(1, 7))
    assert all(doc_id not in raw and all(chunk.id not in raw and chunk.locator not in raw for chunk in chunks)
               for doc_id, chunks in materials)
    lessons = list(db_session.scalars(select(CourseLesson).where(CourseLesson.course_id == detail["id"])))
    anchors = [item for lesson in lessons for item in lesson.gen_plan["evidence"]]
    assert {item["document_id"] for item in anchors} == set(ids)
    chunks_by_id = {chunk.id: chunk for _, chunks in materials for chunk in chunks}
    assert all(item["quote"] in chunks_by_id[item["chunk_id"]].text for item in anchors)

    focused = _generate(manual_client, {"pace": "adaptive"}, document_ids=ids, goal="聚焦主要操作")
    assert focused.status_code == 200, focused.text
    assert focused.json()["total_lessons"] == focused.json()["course_spec"]["target_lessons"] == 8
    assert "sources" in json.loads(recordings[-1][0][1]["content"])

    denied = _generate(manual_client, {"pace": "custom", "target_lessons": 24}, document_ids=ids + [foreign])
    assert denied.status_code == 404 and len(recordings) == 2


def test_sparse_materials_do_not_fill_requested_slots(manual_client, db_session, recordings):
    owned, _ = _document(db_session, "学习材料", [_section(1), _section(2)])
    restricted, _ = _document(db_session, "考后资料", [_section(3)])
    db_session.get(Document, restricted).doc_role = "answer_key_locked"
    db_session.commit()
    response = _generate(manual_client, {"pace": "custom", "target_lessons": 24}, document_ids=[owned])
    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["total_lessons"] == 2 and detail["course_spec"]["target_lessons"] == 24
    assert "资料覆盖支持 2 课，原目标为 24 课。" in detail["bootstrap_meta"]["coverage_gaps"]
    assert _generate(manual_client, {"pace": "adaptive"}, document_ids=[owned, restricted]).status_code == 404
    assert len(recordings) == 1


def test_agent_adaptive_confirmation_replays_resolved_plan(manual_client, db_session, recordings):
    owned, _ = _document(db_session, "系统学习材料", [_section(i) for i in range(12)])
    path = _draft(manual_client, document_ids=[owned], goal="全面学习所选主题")
    body = {"mode": "custom", "expected_version": 1, "course_spec": {"pace": "adaptive"}}
    first = manual_client.post(path + "/confirm", json=body)
    assert first.status_code == 200, first.text
    detail = first.json()
    assert detail["total_lessons"] == detail["course_spec"]["target_lessons"] == 12
    assert manual_client.get(path).json()["course_spec"] == detail["course_spec"]
    assert manual_client.post(path + "/confirm", json=body).json() == detail
    changed = {**body, "course_spec": {"pace": "custom", "target_lessons": 12}}
    assert manual_client.post(path + "/confirm", json=changed).status_code == 409
    assert len(recordings) == 1


def test_agent_turn_authorizes_two_digit_custom_size(manual_client, recordings, monkeypatch):
    seen = _model(monkeypatch)
    path = _conversation(manual_client)
    response = manual_client.post(path, json={"content": "请创建一门微积分课程，基础：零基础，目标：系统吃透原理，"
                                                         "教法：严谨推导，12节课，5小时。"})
    assert response.status_code == 200, response.text
    from test_agent_harness_p1 import approve
    assert not seen and not recordings
    result = approve(manual_client, response.json()["confirmation_required"])["verification"]["result"]
    detail = manual_client.post(f"/api/courses/spec-drafts/{result['draft_id']}/confirm",
                                json={"mode": "defaults", "expected_version": 1}).json()
    assert len(detail["lessons"]) == 12 and len(recordings) == 1


def test_large_model_output_and_deadline_allow_at_most_two_attempts(manual_client, db_session, monkeypatch):
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(course_routes, "monotonic", lambda: clock.now)
    monkeypatch.setattr(course_generation, "monotonic", lambda: clock.now)
    calls = []

    class Planner(FakeLLM):
        def chat_with_usage(self, messages, **options):
            calls.append(options["timeout"])
            result = super().chat_with_usage(messages, **options)
            if len(calls) == 1:
                clock.now += 11.0
                result["content"] = '{"content_md":"' + "讲义正文" * 8000 + '"}'
            else:
                assert "省略讲义正文" in messages[-1]["content"]
                clock.now += 15.0
            return result

    monkeypatch.setattr(course_creation, "get_course_writer", Planner)
    response = _generate(manual_client, {"pace": "custom", "target_lessons": 24})
    assert response.status_code == 504, response.text
    assert 0 < calls[1] < calls[0] <= 25 and len(calls) == 2
    assert db_session.scalar(select(func.count()).select_from(Course)) == 0


def test_units_and_lessons_follow_prerequisites_after_a_corrective_attempt(manual_client, monkeypatch):
    calls = []

    class Planner(FakeLLM):
        def chat_with_usage(self, messages, **options):
            calls.append(list(messages))
            result = super().chat_with_usage(messages, **options)
            plan = json.loads(result["content"])
            if len(calls) == 1:
                plan["units"][0]["after"] = [3]
            else:
                assert "前置关系存在循环" in messages[-1]["content"]
                # The lesson dependency from unit 2 to unit 3 is retained when unit arrays are shuffled.
                plan["units"][2]["after"] = []
                plan["units"].reverse()
                for unit in plan["units"]:
                    unit["lessons"].reverse()
            result["content"] = json.dumps(plan, ensure_ascii=False)
            return result

    monkeypatch.setattr(course_creation, "get_course_writer", Planner)
    response = _generate(manual_client, {"pace": "custom", "target_lessons": 12})
    assert response.status_code == 200, response.text
    lessons = response.json()["lessons"]
    assert len(calls) == 2 and len(lessons) == 12
    assert [lesson["chapter"] for lesson in lessons] == [f"第 {i} 单元" for i in range(1, 4) for _ in range(4)]
    assert [lesson["title"].split("：")[0] for lesson in lessons] == [f"第 {i} 课" for i in range(1, 13)]


def test_global_plan_rejects_unknown_topics_and_duplicate_skills(manual_client, db_session, monkeypatch):
    owned, _ = _document(db_session, "学习材料", [_section(i) for i in range(12)])
    attempts = []

    class Planner(FakeLLM):
        def chat_with_usage(self, messages, **options):
            attempts.append(list(messages))
            result = super().chat_with_usage(messages, **options)
            plan = json.loads(result["content"])
            first, second, *_ = plan["units"][0]["lessons"]
            if len(attempts) == 1:
                first["topic_id"] = 999
            else:
                assert "所选资料的独立主题" in messages[-1]["content"]
                second["focus"] = first["focus"] + "。"
            result["content"] = json.dumps(plan, ensure_ascii=False)
            return result

    monkeypatch.setattr(course_creation, "get_course_writer", Planner)
    response = _generate(manual_client, {"pace": "custom", "target_lessons": 12}, document_ids=[owned])
    assert response.status_code == 502, response.text
    assert len(attempts) == 2 and db_session.scalar(select(func.count()).select_from(Course)) == 0


def test_invalid_legacy_chapter_is_not_projected():
    assert lesson_plan_chapter({"chapter": " 单元标题 ", "evidence": [{"quote": "私有原文"}]}) == "单元标题"
    assert lesson_plan_chapter({"chapter": "私有\n原文"}) is None
    assert lesson_plan_chapter({"chapter": "长" * 161}) is None
    assert lesson_plan_chapter({"chapter": {"evidence": "内部字段"}}) is None
    assert lesson_plan_chapter(None) is None
