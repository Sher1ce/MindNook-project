"""Beta 1.17 类比注入、缓存与使用事件，FakeLLM 全程离线。"""
import copy
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier

import pytest

from orchestrator_test_helpers import approve_review
from sqlalchemy import select

from app import db
from app.models import (
    Analogy, Course, CourseLesson, KnowledgePoint, LearningEvent, LectureBlock, Subject,
)
from app.services.teaching import analogies, teaching
from app.services.teaching.adaptive import MEDIUM_PLAN


LECTURE = (
    "## 理解变量\n\n"
    "变量的名字指向对象，赋值会改变名字与对象的对应关系。"
    "我们可以先画出名字与对象之间的连线，再比较赋值前后的变化。"
    "名字重新指向另一个对象时，原来的对象不会因此发生改变。"
    "（依据：本块原文。）\n\n"
    "下一步，练习区分重新绑定与修改对象。"
)
ANALOGY = "变量像贴在物品上的姓名标签，赋值像把标签移到另一件物品上。"
QUESTION = {
    "stem": "重新赋值一定修改旧对象吗？", "type": "true_false", "answer": "false",
    "reason": "重新绑定只改变名字的指向", "pitfall": "区分名字与对象",
}


class FakeLLM:
    def __init__(self):
        self.calls = []
        self.payload = {"lecture_md": LECTURE, "questions": [dict(QUESTION)]}
        self.barrier = None

    @approve_review
    def chat(self, messages, **kwargs):
        self.calls.append(copy.deepcopy(messages))
        if self.barrier:
            self.barrier.wait(timeout=15)
        return json.dumps(self.payload, ensure_ascii=False)


@pytest.fixture
def fake_llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(teaching, "get_llm", lambda: fake)
    return fake


@pytest.fixture
def block(db_session, fake_llm):
    subject = Subject(user_id="local", name="类比测试学科")
    db_session.add(subject)
    db_session.flush()
    course = Course(user_id="local", subject_id=subject.id, title="类比测试课程")
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, title="变量")
    db_session.add(lesson)
    db_session.flush()
    row = LectureBlock(course_id=course.id, lesson_id=lesson.id, title="变量",
                       content_md=LECTURE, questions=[])
    db_session.add(row)
    db_session.commit()
    return row


@pytest.fixture
def add_analogy(db_session, block):
    def add(**values):
        course = db_session.get(Course, block.course_id)
        row = Analogy(**{
            "user_id": "local", "subject_id": course.subject_id,
            "concept": "变量", "analogy": ANALOGY, "source": "manual", **values,
        })
        db_session.add(row)
        db_session.commit()
        return row
    return add


def generate(session, block, depth="standard"):
    return teaching.generate_block_teaching(
        session, block, None, plan=MEDIUM_PLAN, depth=depth,
    )


def usage_events(session):
    return session.scalars(select(LearningEvent).where(LearningEvent.kind == "note")).all()


def test_injects_analogy_returns_usage_and_preserves_asset(
        db_session, block, fake_llm, add_analogy):
    row = add_analogy()
    original = {key: getattr(row, key) for key in (
        "id", "concept", "analogy", "source", "subject_id", "knowledge_point_id", "created_at",
    )}
    fake_llm.payload["lecture_md"] += "\n\n" + ANALOGY
    result = generate(db_session, block)
    system = fake_llm.calls[0][0]["content"]
    assert "可用类比（优先使用，贴合生活）：" in system
    assert f"{row.concept}：{row.analogy}" in system
    # Beta 1.18：used_analogies 元素新增 matched_by（verbatim/keyword），只校验身份字段
    assert [(item["id"], item["concept"]) for item in result["used_analogies"]] == [(row.id, row.concept)]
    db_session.refresh(block)
    assert teaching.teaching_out(block, cached=True)["used_analogies"] == result["used_analogies"]
    events = usage_events(db_session)
    assert len(events) == 1
    assert events[0].detail == {"analogy_id": row.id, "block_id": block.id}
    assert (events[0].user_id, events[0].subject_id, events[0].block_id) == (
        "local", row.subject_id, block.id,
    )
    db_session.refresh(row)
    assert {key: getattr(row, key) for key in original} == original


@pytest.mark.parametrize("no_subject", [False, True])
def test_no_analogies_generates_normally(db_session, block, fake_llm, no_subject):
    if no_subject:
        db_session.get(Course, block.course_id).subject_id = None
        db_session.commit()
    result = generate(db_session, block)
    assert result["lecture_md"] == LECTURE
    assert result["used_analogies"] == []
    assert "可用类比（优先使用，贴合生活）" not in fake_llm.calls[0][0]["content"]
    assert usage_events(db_session) == []


def test_injected_but_unused_analogy_has_no_event(db_session, block, fake_llm, add_analogy):
    add_analogy()
    # 配套题出现类比不算讲解正文实际使用。
    fake_llm.payload["questions"][0]["stem"] += ANALOGY
    result = generate(db_session, block)
    assert ANALOGY in fake_llm.calls[0][0]["content"]
    assert result["used_analogies"] == []
    assert usage_events(db_session) == []


def test_recent_three_are_scoped_to_subject_and_user(
        db_session, block, fake_llm, add_analogy):
    start = datetime(2026, 1, 1)
    rows = [add_analogy(concept=f"概念{index}", analogy=f"生活类比{index}",
                        created_at=start + timedelta(days=index)) for index in range(5)]
    other = Subject(user_id="local", name="另一学科")
    db_session.add(other)
    db_session.commit()
    hidden = [add_analogy(user_id="other", analogy="其他用户的类比"),
              add_analogy(subject_id=other.id, analogy="其他学科的类比")]
    selected = analogies.teaching_analogies(db_session, block)
    assert [row.id for row in selected] == [row.id for row in reversed(rows[-3:])]
    generate(db_session, block)
    system = fake_llm.calls[0][0]["content"]
    assert all(row.analogy in system for row in rows[-3:])
    assert all(row.analogy not in system for row in [*rows[:2], *hidden])


@pytest.mark.parametrize("link", ["question", "name", "attribute"])
def test_knowledge_point_match_precedes_recent_analogies(
        db_session, block, add_analogy, link):
    course = db_session.get(Course, block.course_id)
    point = KnowledgePoint(user_id="local", subject_id=course.subject_id,
                           name="变量" if link == "name" else "别名绑定")
    db_session.add(point)
    db_session.commit()
    if link == "question":
        block.questions = [{**QUESTION, "knowledge_point_id": point.id}]
    elif link == "attribute":
        block.knowledge_point_id = point.id
    old = add_analogy(knowledge_point_id=point.id, created_at=datetime(2020, 1, 1))
    recent = [add_analogy(concept=f"其他{index}", analogy=f"其他生活类比{index}",
                          created_at=datetime(2026, 1, index + 1)) for index in range(4)]
    assert [row.id for row in analogies.teaching_analogies(db_session, block)] == [
        old.id, recent[-1].id, recent[-2].id,
    ]


def test_foreign_course_or_mismatched_lesson_has_no_analogies(
        db_session, block, add_analogy):
    add_analogy()
    course = db_session.get(Course, block.course_id)
    course.user_id = "other"
    db_session.commit()
    assert analogies.teaching_analogies(db_session, block) == []
    course.user_id = "local"
    other_course = Course(user_id="local", subject_id=course.subject_id, title="另一课程")
    db_session.add(other_course)
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=other_course.id, title="另一课时")
    db_session.add(lesson)
    db_session.flush()
    block.lesson_id = lesson.id
    db_session.commit()
    assert analogies.teaching_analogies(db_session, block) == []


def test_usage_is_idempotent_across_cache_and_regeneration(
        db_session, block, fake_llm, add_analogy):
    row = add_analogy()
    fake_llm.payload["lecture_md"] += "\n\n" + ANALOGY + ANALOGY
    first = generate(db_session, block)
    cached = generate(db_session, block)
    assert cached["cached"] is True
    assert cached["used_analogies"] == first["used_analogies"]
    assert len(fake_llm.calls) == 1
    assert generate(db_session, block, "deep")["used_analogies"] == first["used_analogies"]
    assert generate(db_session, block)["used_analogies"] == first["used_analogies"]
    assert len(usage_events(db_session)) == 1
    other = LectureBlock(course_id=block.course_id, lesson_id=block.lesson_id,
                         order_index=1, title=block.title, content_md=LECTURE)
    db_session.add(other)
    db_session.commit()
    generate(db_session, other)
    assert {event.block_id for event in usage_events(db_session)} == {block.id, other.id}
    assert all(event.detail["analogy_id"] == row.id for event in usage_events(db_session))


def test_old_cache_defaults_to_no_usage(db_session, block, fake_llm, add_analogy):
    add_analogy()
    block.teaching_md = LECTURE
    block.questions = [dict(QUESTION)]
    db_session.commit()
    result = generate(db_session, block)
    assert result["cached"] is True
    assert result["used_analogies"] == []
    assert fake_llm.calls == []
    assert usage_events(db_session) == []


def test_usage_rolls_back_with_teaching(db_session, block, fake_llm, add_analogy, monkeypatch):
    add_analogy()
    fake_llm.payload["lecture_md"] += "\n\n" + ANALOGY

    def fail_commit():
        raise RuntimeError("模拟最终提交失败")

    monkeypatch.setattr(db_session, "commit", fail_commit)
    with pytest.raises(RuntimeError, match="模拟最终提交失败"):
        generate(db_session, block)
    db_session.rollback()
    db_session.refresh(block)
    assert block.teaching_md == ""
    assert block.questions == []
    assert usage_events(db_session) == []


def test_duplicate_insert_keeps_outer_transaction(
        db_session, block, fake_llm, add_analogy, monkeypatch):
    row = add_analogy()
    fake_llm.payload["lecture_md"] += "\n\n" + ANALOGY
    generate(db_session, block)
    scalar = db_session.scalar
    event_queries = 0

    def miss_first_event_query(statement, *args, **kwargs):
        nonlocal event_queries
        if statement.column_descriptions[0]["entity"] is LearningEvent:
            event_queries += 1
            if event_queries == 1:
                # 模拟预查后，另一个请求抢先插入相同唯一键。
                return None
        return scalar(statement, *args, **kwargs)

    monkeypatch.setattr(db_session, "scalar", miss_first_event_query)
    block.title = "事务中的新标题"
    analogies.record_teaching_usage(db_session, block, [row])
    db_session.commit()
    db_session.refresh(block)
    assert block.title == "事务中的新标题"
    assert event_queries == 2
    assert len(usage_events(db_session)) == 1


def test_concurrent_generation_records_one_event(db_session, block, fake_llm, add_analogy):
    row = add_analogy()
    block_id, analogy_id = block.id, row.id
    fake_llm.payload["lecture_md"] += "\n\n" + ANALOGY
    fake_llm.barrier = Barrier(2)

    def run():
        with db.SessionLocal() as session:
            return generate(session, session.get(LectureBlock, block_id))

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: run(), range(2)))
    assert all([(item["id"], item["concept"]) for item in result["used_analogies"]]
               == [(analogy_id, "变量")] for result in results)
    assert len(usage_events(db_session)) == 1


def test_http_entry_injects_and_records(db_session, client, block, fake_llm, add_analogy):
    row = add_analogy()
    fake_llm.payload["lecture_md"] += "\n\n" + ANALOGY
    response = client.post(f"/api/learning/blocks/{block.id}/teach", json={"depth": "standard"})
    assert response.status_code == 200, response.text
    assert ANALOGY in fake_llm.calls[0][0]["content"]
    assert response.json()["lecture_md"].endswith(ANALOGY)
    assert usage_events(db_session)[0].detail == {"analogy_id": row.id, "block_id": block.id}
