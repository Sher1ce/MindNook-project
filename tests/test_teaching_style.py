"""Beta 1.19 换讲法契约，全部使用离线 FakeLLM。"""
import copy
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from orchestrator_test_helpers import approve_review

from app import db
from app.llm import LLMError
from app.models import Course, CourseLesson, LectureBlock, Subject
from app.services.teaching import teaching


LECTURE = "## 变量\n\n" + (
    "变量是对象的标签，赋值改变名字与对象的对应关系。"
    "比较赋值前后的名字与对象，可以理解重新绑定的含义。（依据：原文定义。）"
) * 2
PAYLOAD = {
    "lecture_md": LECTURE,
    "questions": [{"stem": "重新绑定必然修改旧对象吗？", "type": "true_false",
                   "answer": "false", "reason": "区分名字与对象", "pitfall": "关注变化主体"}],
    "checkpoints": [
        {"after_paragraph": 2, "prompt": "如何理解名字与对象的关系？",
         "expect": "名字是对象标签", "hint": "画出两者联系。"},
        {"after_paragraph": 2, "prompt": "重新绑定改变了什么？",
         "expect": "名字指向变化", "hint": "对照前后的指向。"},
    ],
}
STYLES = {
    "default": "按默认教学顺序，先讲直觉再给定义与例题",
    "analogy_first": "先讲生活类比建立直觉，再给定义",
    "example_first": "先给一个具体例子或代码，从例子归纳概念",
    "formal_first": "先给严格定义与推导，再举例",
}


class FakeLLM:
    def __init__(self):
        self.calls = []
        self.failure = None
        self.barrier = None
        self.payload = copy.deepcopy(PAYLOAD)

    @approve_review
    def chat(self, messages, **kwargs):
        self.calls.append(copy.deepcopy(messages))
        if self.failure:
            raise self.failure
        if "任务：苏格拉底 checkpoint 判定" in messages[0]["content"]:
            return json.dumps({"correct": True, "feedback": "理解正确。", "hint": "继续比较。"})
        if self.barrier:
            self.barrier.wait(timeout=10)
        return json.dumps(self.payload, ensure_ascii=False)


@pytest.fixture
def fake_llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(teaching, "get_llm", lambda: fake)
    monkeypatch.setattr(teaching, "RETRY_BACKOFF_SECONDS", (0, 0))
    return fake


@pytest.fixture
def block(db_session):
    subject = Subject(user_id="local", name="换讲法")
    db_session.add(subject)
    db_session.flush()
    course = Course(user_id="local", subject_id=subject.id, title="变量")
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, title="变量", order_index=0)
    db_session.add(lesson)
    db_session.flush()
    row = LectureBlock(course_id=course.id, lesson_id=lesson.id, title="变量",
                       content_md=LECTURE, order_index=0)
    db_session.add(row)
    db_session.commit()
    return row.id


def teach(client, block, **body):
    response = client.post(f"/api/learning/blocks/{block}/teach", json=body)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("style, instruction", STYLES.items())
@pytest.mark.parametrize("depth", ["concise", "standard", "deep"])
def test_style_prompt_and_depth_are_independent(client, block, fake_llm, style, instruction, depth):
    result = teach(client, block, depth=depth, style=style)
    assert result["style"] == style and result["depth"] == depth
    system = fake_llm.calls[0][0]["content"]
    assert f"style={style}" in system and instruction in system
    assert teaching.DEPTH_RULES[depth] in system
    assert len(result["questions"]) == 1 and len(result["checkpoints"]) == 2
    assert "expect" not in result["checkpoints"][0]


def test_cache_keeps_every_depth_style_pair(client, block, fake_llm):
    generated = {}
    for depth in ("concise", "standard", "deep"):
        for style in STYLES:
            result = teach(client, block, depth=depth, style=style)
            assert result["cached"] is False
            generated[depth, style] = result
    assert len(fake_llm.calls) == 12
    for (depth, style), original in generated.items():
        cached = teach(client, block, depth=depth, style=style)
        assert cached == {**original, "cached": True}
    assert len(fake_llm.calls) == 12
    with db.SessionLocal() as session:
        variants = teaching.teaching_variants(session.get(LectureBlock, block))
        assert len(variants) == 12
        for variant in variants.values():
            assert "teaching_variants" not in variant["questions"][0]["_teaching"]


def test_legacy_cache_migrates_idempotently(client, block, fake_llm, db_session):
    row = db_session.get(LectureBlock, block)
    row.teaching_md = LECTURE
    row.questions = [{**PAYLOAD["questions"][0], "id": "legacy", "_teaching": None}]
    db_session.commit()
    teach(client, block, style="example_first", depth="deep")
    old = teach(client, block, depth="standard")
    assert old["style"] == "default" and old["cached"] is True
    assert old["questions"][0]["id"] == "legacy"
    assert teach(client, block, depth="standard") == old
    assert len(fake_llm.calls) == 1


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("failure", ["service", "format"])
def test_degraded_style_retained_and_previous_cache_safe(client, block, fake_llm, style, failure):
    previous = teach(client, block, depth="concise")
    if failure == "service":
        fake_llm.failure = LLMError("offline")
    else:
        fake_llm.payload = {}
    result = teach(client, block, depth="deep", style=style)
    assert result["style"] == style and result["depth"] == "deep"
    assert result["degraded"] is True and result["cached"] is False
    assert result["questions"] == [] and len(result["checkpoints"]) == 2
    fake_llm.failure = None
    fake_llm.payload = copy.deepcopy(PAYLOAD)
    assert teach(client, block, depth="concise") == {**previous, "cached": True}
    assert teach(client, block, depth="deep", style=style)["degraded"] is False


def test_previous_variant_questions_and_checkpoints_still_grade(client, block, fake_llm):
    old = teach(client, block, style="analogy_first")
    fake_llm.payload["lecture_md"] += "\n\n新讲法讲义。"
    teach(client, block, style="formal_first")
    response = client.post(f"/api/learning/blocks/{block}/checkpoint/answer", json={
        "checkpoint_id": old["checkpoints"][0]["id"], "answer": "名字是标签",
    })
    assert response.status_code == 200 and response.json()["correct"] is True
    assert json.loads(fake_llm.calls[-1][1]["content"])["lecture_md"] == old["lecture_md"]
    response = client.post(f"/api/learning/blocks/{block}/submit", json={
        "question_id": old["questions"][0]["id"], "answer": "false", "used_hint": False,
        "duration_ms": 1000, "idempotency_key": "old-style-answer",
    })
    assert response.status_code == 200 and response.json()["correct"] is True


@pytest.mark.parametrize("styles", [
    ["analogy_first", "formal_first"], ["example_first", "example_first"],
])
def test_concurrent_styles_merge_cache(client, block, fake_llm, styles):
    fake_llm.barrier = Barrier(2)

    def generate(style):
        with db.SessionLocal() as session:
            return teaching.generate_block_teaching(
                session, session.get(LectureBlock, block), None, depth="standard", style=style,
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(generate, styles))
    assert {item["style"] for item in results} == set(styles)
    if len(set(styles)) == 1:
        assert results[0]["questions"] == results[1]["questions"]
        assert results[0]["checkpoints"] == results[1]["checkpoints"]
    fake_llm.barrier = None
    for style in styles:
        assert teach(client, block, style=style, depth="standard")["cached"] is True
    assert len(fake_llm.calls) == 2


def test_style_defaults_query_and_validation(client, block, fake_llm):
    assert teach(client, block)["style"] == "default"
    path = f"/api/learning/blocks/{block}/teach"
    response = client.post(path, params={"style": "formal_first"})
    assert response.status_code == 200 and response.json()["style"] == "formal_first"
    assert client.post(path, json={"style": "invalid"}).status_code == 422
    assert client.post(path, params={"style": "invalid"}).status_code == 422


def test_new_style_keeps_question_self_check(client, block, fake_llm):
    fake_llm.payload["questions"] = [{
        "stem": "变量是什么？", "type": "short_answer", "answer": "变量是对象的标签",
        "reason": "原文定义", "pitfall": "区分名字与对象",
    }]
    result = teach(client, block, style="example_first")
    assert result["style"] == "example_first" and result["degraded"] is False
    with db.SessionLocal() as session:
        question = session.get(LectureBlock, block).questions[0]
        assert teaching.is_open_question(question)
        assert question["meta"]["self_check"]["fallback_used"] is True
