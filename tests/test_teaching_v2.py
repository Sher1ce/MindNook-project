"""讲解 v2 的 HTTP 入口回归，所有模型调用均由 FakeLLM 替代。"""
import copy
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import func, select

from app import db
from app.config import get_settings
from app.llm import LLMError
from app.models import (
    BlockAttempt, Course, CourseLesson, KnowledgePoint, LearningEvent, LectureBlock, Subject,
)
from app.services import adaptive, teaching


LECTURE = (
    "## 变量与对象\n\n"
    "变量是贴在对象上的标签。我们先观察名字与对象的关系，赋值让名字指向对象，"
    "这里要区分名字本身与它指向的对象。（依据：本块原文。）\n\n"
    "## 重新绑定\n\n"
    "把新对象赋给同一个名字时，只改变名字的指向，旧对象本身不会因此改变。"
    "请逐步观察赋值前后两个对象以及名字的对应关系，再说明发生了什么。"
)
QUESTION = {
    "stem": "重新绑定是否一定修改旧对象？", "type": "true_false", "answer": "false",
    "reason": "区分重新绑定与修改对象", "pitfall": "检查发生变化的主体",
}
PAYLOAD = {
    "lecture_md": LECTURE, "questions": [QUESTION],
    "checkpoints": [
        {"after_paragraph": 2, "prompt": "你先想想，名字与对象是什么关系？",
         "expect": "名字是对象的标签", "hint": "画出名字与对象之间的联系。"},
        {"after_paragraph": 4, "prompt": "你先想想，重新赋值改变了哪个关系？",
         "expect": "名字改变指向，旧对象不因此改变", "hint": "比较赋值前后的对应关系。"},
    ],
}


class FakeLLM:
    def __init__(self):
        self.calls = []
        self.payload = copy.deepcopy(PAYLOAD)
        self.verdict = {"correct": True, "feedback": "关键关系理解正确。",
                        "hint": "接着比较重新赋值前后。"}
        self.remedy = {"type": "concept", "advice": "混淆了概念对应关系。",
                       "next_action": "用自己的话重新描述定义。"}
        self.barrier = None
        self.error = None

    def chat(self, messages, **kwargs):
        self.calls.append(copy.deepcopy(messages))
        if self.error:
            raise self.error
        system = messages[0]["content"]
        if "任务：苏格拉底 checkpoint 判定" in system:
            if self.barrier:
                self.barrier.wait(timeout=10)
            return json.dumps(self.verdict, ensure_ascii=False)
        if "任务：讲解作答错因分类" in system:
            return json.dumps(self.remedy, ensure_ascii=False)
        return json.dumps(self.payload, ensure_ascii=False)


@pytest.fixture
def fake_llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(teaching, "get_llm", lambda: fake)
    return fake


@pytest.fixture
def block(db_session, fake_llm):
    subject = Subject(user_id="local", name="v2 学科")
    db_session.add(subject)
    db_session.flush()
    course = Course(user_id="local", subject_id=subject.id, title="v2 课程", total_lessons=1)
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, title="变量", order_index=1)
    db_session.add(lesson)
    db_session.flush()
    row = LectureBlock(course_id=course.id, lesson_id=lesson.id, title="变量",
                       order_index=0, content_md=LECTURE, questions=[])
    db_session.add(row)
    db_session.commit()
    return {"id": row.id, "subject_id": subject.id}


def teach(client, block, **kwargs):
    response = client.post(f"/api/learning/blocks/{block['id']}/teach", **kwargs)
    assert response.status_code == 200, response.text
    return response.json()


def answer(client, block, checkpoint, text="名字是对象的标签"):
    return client.post(f"/api/learning/blocks/{block['id']}/checkpoint/answer", json={
        "checkpoint_id": checkpoint["id"], "answer": text,
    })


@pytest.mark.parametrize("status, expected", [
    ("未接触", "deep"), ("初步理解", "deep"), ("掌握中", "standard"),
    ("基本掌握", "concise"), ("熟练掌握", "concise"),
])
def test_auto_depth_uses_subject_state(client, block, db_session, status, expected):
    db_session.add(KnowledgePoint(user_id="local", subject_id=block["subject_id"],
                                  name="变量", understanding_status=status))
    # 其他用户、学科的薄弱点不能影响当前学科。
    other_subject = Subject(user_id="local", name="其他学科")
    db_session.add(other_subject)
    db_session.flush()
    db_session.add_all([
        KnowledgePoint(user_id="other", subject_id=block["subject_id"], name="其他用户"),
        KnowledgePoint(user_id="local", subject_id=other_subject.id, name="其他学科"),
    ])
    db_session.commit()
    assert teach(client, block, json={"depth": "auto"})["depth"] == expected


@pytest.mark.parametrize("counts, expected", [
    ({}, "standard"), ({"掌握中": 1, "熟练掌握": 8}, "standard"),
    ({"未接触": 1, "基本掌握": 8}, "deep"),
    ({"基本掌握": 1, "熟练掌握": 8}, "concise"),
])
def test_auto_depth_mixed_and_missing_state(counts, expected):
    assert adaptive.depth_from_state({"status_counts": counts}) == expected


def test_depth_fallback_when_state_read_fails(client, block, monkeypatch):
    def fail(*args):
        raise RuntimeError("学情不可用")

    monkeypatch.setattr(adaptive, "subject_state", fail)
    assert teach(client, block)["depth"] == "standard"


@pytest.mark.parametrize("depth, rule", [
    ("concise", "只讲关键思路 + 1 个示例"),
    ("standard", "直觉 → 定义 → 例题"),
    ("deep", "提供多例和常见误区对比"),
])
def test_explicit_depth_prompt_and_cache(client, block, fake_llm, depth, rule):
    first = teach(client, block, json={"depth": depth})
    assert first["depth"] == depth and first["cached"] is False
    system = fake_llm.calls[0][0]["content"]
    assert f"depth={depth}" in system and rule in system
    assert "每段落讲完一个问题点" in system
    assert "不插入 lecture_md" in system
    assert first["lecture_md"] == LECTURE
    for checkpoint in first["checkpoints"]:
        assert checkpoint["prompt"] not in first["lecture_md"]
    assert teach(client, block, params={"depth": depth}) == {**first, "cached": True}
    assert len(fake_llm.calls) == 1


def test_changing_depth_regenerates(client, block, fake_llm):
    first = teach(client, block, json={"depth": "concise"})
    second = teach(client, block, json={"depth": "deep"})
    assert second["depth"] == "deep" and second["cached"] is False
    assert first["checkpoints"][0]["id"] != second["checkpoints"][0]["id"]
    assert len(fake_llm.calls) == 2


def test_invalid_depth_rejected(client, block):
    path = f"/api/learning/blocks/{block['id']}/teach"
    assert client.post(path, json={"depth": "invalid"}).status_code == 422
    assert client.post(path, params={"depth": "invalid"}).status_code == 422


def test_old_cache_upgrades_without_model_call(client, block, db_session, fake_llm):
    row = db_session.get(LectureBlock, block["id"])
    row.teaching_md = LECTURE
    row.questions = [None, {**QUESTION, "id": "old-question"}]
    db_session.commit()
    result = teach(client, block)
    assert result["cached"] is True and result["depth"] == "standard"
    assert len(result["checkpoints"]) == 2 and fake_llm.calls == []
    assert teach(client, block)["checkpoints"] == result["checkpoints"]
    assert answer(client, block, result["checkpoints"][0]).status_code == 200


@pytest.mark.parametrize("count", [2, 3])
def test_checkpoint_generation_persistence_and_idempotent_judging(client, block, fake_llm, count):
    if count == 3:
        fake_llm.payload["checkpoints"].append({
            "after_paragraph": 4, "prompt": "你先想想，如何检验自己的判断？",
            "expect": "比较赋值前后的对象", "hint": "分别观察前后状态。",
        })
    taught = teach(client, block)
    checkpoints = taught["checkpoints"]
    assert len(checkpoints) == count
    assert len({item["id"] for item in checkpoints}) == count
    assert all(set(item) == {"id", "after_paragraph", "prompt", "hint"}
               for item in checkpoints)
    with db.SessionLocal() as session:
        row = session.get(LectureBlock, block["id"])
        stored = teaching.teaching_metadata(row)["checkpoints"]
        assert [teaching.checkpoint_out(item) for item in stored] == checkpoints
        assert all(item["expect"] for item in stored)
    first = answer(client, block, checkpoints[0])
    assert first.status_code == 200, first.text
    assert first.json() == {**fake_llm.verdict, "next_checkpoint": checkpoints[1]}
    assert answer(client, block, checkpoints[0]).json() == first.json()
    assert len(fake_llm.calls) == 2
    system, user = fake_llm.calls[-1]
    assert "判对错的参考要点" in system["content"]
    assert "不直接给答案" in system["content"]
    assert json.loads(user["content"])["checkpoint"]["expect"] == stored[0]["expect"]
    with db.SessionLocal() as session:
        events = list(session.scalars(select(LearningEvent)))
        assert len(events) == 1 and events[0].kind == "check"
        assert events[0].detail["answer"] == "名字是对象的标签"
        assert session.scalar(select(func.count()).select_from(BlockAttempt)) == 0
    last = answer(client, block, checkpoints[-1])
    assert last.json()["next_checkpoint"] is None


def test_checkpoint_wrong_answer_does_not_advance_and_new_answer_is_distinct(client, block, fake_llm):
    checkpoints = teach(client, block)["checkpoints"]
    fake_llm.verdict = {"correct": False, "feedback": "混淆了名字与对象。",
                        "hint": "先观察发生变化的主体。"}
    first = answer(client, block, checkpoints[0], "旧对象改变")
    assert first.status_code == 200 and first.json()["correct"] is False
    assert first.json()["next_checkpoint"] is None
    fake_llm.verdict["correct"] = True
    second = answer(client, block, checkpoints[0], "名字改变指向")
    assert second.json()["correct"] is True
    assert second.json()["next_checkpoint"] == checkpoints[1]
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(LearningEvent)) == 2


def test_checkpoint_concurrent_retry_writes_one_event(client, block, fake_llm):
    checkpoint = teach(client, block)["checkpoints"][0]
    fake_llm.barrier = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(answer, client, block, checkpoint) for _ in range(2)]
        results = [request.result(timeout=20) for request in requests]
    assert all(response.status_code == 200 for response in results)
    assert results[0].json() == results[1].json()
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(LearningEvent)) == 1


def test_checkpoint_validation_and_ownership(client, block, fake_llm, monkeypatch):
    checkpoint = teach(client, block)["checkpoints"][0]
    assert answer(client, block, {"id": "missing"}).status_code == 404
    assert answer(client, {"id": "missing"}, checkpoint).status_code == 404
    path = f"/api/learning/blocks/{block['id']}/checkpoint/answer"
    assert client.post(path, json={"answer": "test"}).status_code == 422
    monkeypatch.setattr(get_settings(), "default_user_id", "intruder")
    assert answer(client, block, checkpoint).status_code == 404
    assert len(fake_llm.calls) == 1


@pytest.mark.parametrize("verdict", [
    {}, {"correct": "false", "feedback": "提示", "hint": "提示"},
    {"correct": False, "feedback": "", "hint": "提示"}, [],
])
def test_invalid_checkpoint_judgment_does_not_write(client, block, fake_llm, verdict):
    checkpoint = teach(client, block)["checkpoints"][0]
    fake_llm.verdict = verdict
    assert answer(client, block, checkpoint).status_code == 502
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(LearningEvent)) == 0


def test_checkpoint_model_failure_is_retryable(client, block, fake_llm):
    checkpoint = teach(client, block)["checkpoints"][0]
    fake_llm.error = LLMError("服务不可用")
    assert answer(client, block, checkpoint).status_code == 502
    fake_llm.error = None
    assert answer(client, block, checkpoint).status_code == 200


def test_empty_checkpoint_answer_cannot_pass(client, block):
    checkpoint = teach(client, block)["checkpoints"][0]
    result = answer(client, block, checkpoint, " ")
    assert result.json()["correct"] is False
    assert result.json()["next_checkpoint"] is None


@pytest.mark.parametrize("invalid", [[], [{}], [{}, {}, {}, {}], [
    {"after_paragraph": 99, "prompt": "问题", "expect": "要点", "hint": "提示"},
    {"after_paragraph": 1, "prompt": "问题", "expect": "要点", "hint": "提示"},
]])
def test_invalid_generated_checkpoints_degrade_without_cache(client, block, fake_llm, invalid):
    fake_llm.payload["checkpoints"] = invalid
    result = client.post(f"/api/learning/blocks/{block['id']}/teach")
    assert result.status_code == 200, result.text
    body = result.json()
    # Beta 1.18：teach 不再因单次生成失败返回 502。非法 checkpoints 走降级路径，
    # 用原文补 2 个检查点；异常输入仍不写缓存，避免坏数据落库。
    assert body["degraded"] is True
    assert body["questions"] == []
    assert len(body["checkpoints"]) == 2
    assert teaching.DEGRADED_NOTICE in body["lecture_md"]
    with db.SessionLocal() as session:
        row = session.get(LectureBlock, block["id"])
        assert row.teaching_md == "" and row.questions == []


@pytest.mark.parametrize("kind", ["concept", "step", "condition", "method", "calculation"])
def test_submit_remedy_five_types_persist_and_replay(client, block, fake_llm, kind):
    question = teach(client, block)["questions"][0]
    fake_llm.remedy = {"type": kind, "advice": f"请检查{kind}相关错误。",
                       "next_action": "回看对应段落，修正一个判断点。"}
    path = f"/api/learning/blocks/{block['id']}/submit"
    body = {"question_id": question["id"], "answer": "true", "idempotency_key": "remedy-key"}
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    assert response.json()["correct"] is False
    assert response.json()["remedy"] == fake_llm.remedy
    system, user = fake_llm.calls[-1]
    assert "不展开完整答案" in system["content"]
    payload = json.loads(user["content"])
    assert payload["correct_answer"] == "false" and payload["student_answer"] == "true"
    assert payload["reason"] == QUESTION["reason"] and payload["pitfall"] == QUESTION["pitfall"]
    retry = client.post(path, json={**body, "answer": "false"})
    assert retry.json() == response.json() and len(fake_llm.calls) == 2
    with db.SessionLocal() as session:
        event = session.scalar(select(LearningEvent))
        assert event.detail["remedy"] == fake_llm.remedy
        assert session.scalar(select(func.count()).select_from(BlockAttempt)) == 1


@pytest.mark.parametrize("remedy", [{}, {"type": "other"}, [],
                                    {"type": "step", "advice": "", "next_action": "再试"}])
def test_remedy_unclassifiable_falls_back(client, block, fake_llm, remedy):
    question = teach(client, block)["questions"][0]
    fake_llm.remedy = remedy
    result = client.post(f"/api/learning/blocks/{block['id']}/submit", json={
        "question_id": question["id"], "answer": "true",
    })
    assert result.status_code == 200
    assert result.json()["remedy"]["type"] == "unknown"


def test_remedy_model_failure_does_not_lose_submission(client, block, fake_llm):
    question = teach(client, block)["questions"][0]
    fake_llm.error = LLMError("服务不可用")
    result = client.post(f"/api/learning/blocks/{block['id']}/submit", json={
        "question_id": question["id"], "answer": "true",
    })
    assert result.status_code == 200 and result.json()["remedy"]["type"] == "unknown"
    assert result.json()["attempt_id"] and result.json()["event_id"]


def test_correct_and_unmatched_submit_have_unknown_remedy_without_model(client, block, fake_llm):
    question = teach(client, block)["questions"][0]
    path = f"/api/learning/blocks/{block['id']}/submit"
    for question_id, text in [(question["id"], "false"), ("missing", "anything")]:
        result = client.post(path, json={"question_id": question_id, "answer": text})
        assert result.status_code == 200 and result.json()["remedy"]["type"] == "unknown"
    assert len(fake_llm.calls) == 1
