"""teach 韧性回归：格式修复、服务重试、讲解降级与自检保险题，全程 FakeLLM 离线。"""
import copy
import json

import pytest

from app import db
from app.llm import LLMError
from app.models import Course, CourseLesson, LectureBlock, Subject
from app.services.teaching import teaching


LECTURE = (
    "## 基数与最大符号\n\n"
    "基数表示一个数制可以使用的不同符号数量。十六进制使用十六种符号，最大符号是 F，"
    "其数值是 15。符号从零开始编号，因此最大符号数值等于基数减一。（依据：原文定义。）\n\n"
    "符号个数与最大符号数值属于不同概念。判断最大符号时，要先确定可用符号的数量，"
    "再核对从零起编号的规则，避免把符号个数当成最大符号的数值。"
)
CHECKPOINTS = [
    {"after_paragraph": 2, "prompt": "为什么最大符号数值与符号数量不同？",
     "expect": "符号从零编号，最大数值比数量少一", "hint": "观察编号的起点。"},
    {"after_paragraph": 3, "prompt": "如何诊断将符号个数视为最大数值的错误？",
     "expect": "区分个数和编号", "hint": "对照两种计数对象。"},
]
COPY_QUESTION = {
    "stem": "十六进制的最大符号是什么？", "type": "single_choice", "difficulty": "easy",
    "options": [{"key": "A", "text": "F"}, {"key": "B", "text": "G"}],
    "answer": "A", "reason": "原文给出了最大符号", "pitfall": "注意符号范围",
}
SAFE_QUESTION = {
    "stem": "重新绑定是否一定修改旧对象？", "type": "true_false", "difficulty": "medium",
    "options": [], "answer": "false", "reason": "区分重新绑定与修改对象",
    "pitfall": "检查发生变化的主体",
}


def payload(question=SAFE_QUESTION):
    return {"lecture_md": LECTURE, "questions": [copy.deepcopy(question)],
            "checkpoints": copy.deepcopy(CHECKPOINTS)}


class FakeLLM:
    """按预设顺序返回字符串/对象/异常，记录每次完整消息。"""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append(copy.deepcopy(messages))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch):
    # 生产是 1s/3s，测试不真的等待。
    monkeypatch.setattr(teaching, "RETRY_BACKOFF_SECONDS", (0.0, 0.0))


@pytest.fixture
def block(db_session):
    subject = Subject(user_id="local", name="韧性学科")
    db_session.add(subject)
    db_session.flush()
    course = Course(user_id="local", subject_id=subject.id, title="数制")
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, title="基数", order_index=1)
    db_session.add(lesson)
    db_session.flush()
    row = LectureBlock(course_id=course.id, lesson_id=lesson.id, title="基数",
                       order_index=0, content_md=LECTURE, questions=[])
    db_session.add(row)
    db_session.commit()
    return row


def install(monkeypatch, responses):
    llm = FakeLLM(responses)
    monkeypatch.setattr(teaching, "get_llm", lambda: llm)
    return llm


def teach(client, block, depth="standard"):
    return client.post(f"/api/learning/blocks/{block.id}/teach", json={"depth": depth})


def test_bad_json_is_repaired_once_without_degrade(client, block, monkeypatch):
    llm = install(monkeypatch, ["这不是 JSON", payload()])
    response = teach(client, block)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["degraded"] is False
    assert data["lecture_md"] == LECTURE
    assert data["questions"][0]["stem"] == SAFE_QUESTION["stem"]
    assert len(llm.calls) == 2
    repair = llm.calls[1]
    # 原始输出与报错一起回传，并要求只返回修复后的 JSON。
    assert repair[-2] == {"role": "assistant", "content": "这不是 JSON"}
    assert "无法解析" in repair[-1]["content"]
    assert "只返回修复后的严格 JSON" in repair[-1]["content"]


def test_repeated_bad_json_degrades_lecture_and_checkpoints(client, block, monkeypatch, caplog):
    llm = install(monkeypatch, ["坏一", "坏二", "坏三"])
    response = teach(client, block, depth="deep")
    assert response.status_code == 200, response.text
    assert "teaching_generation_degraded" in caplog.text
    assert "坏一" not in caplog.text
    data = response.json()
    assert data["degraded"] is True
    assert data["depth"] == "deep"
    assert data["questions"] == []
    lecture = data["lecture_md"]
    assert lecture.startswith("## 基数")
    assert teaching.DEGRADED_NOTICE in lecture
    assert "基数表示一个数制可以使用的不同符号数量" in lecture
    assert teaching.DEGRADED_TIP in lecture
    assert len(data["checkpoints"]) == 2
    assert all(set(item) == {"id", "after_paragraph", "prompt", "hint"}
               for item in data["checkpoints"])
    assert len(llm.calls) == 3
    # 降级结果不写缓存，稍后重试仍能重新生成正式讲解。
    with db.SessionLocal() as session:
        row = session.get(LectureBlock, block.id)
        assert row.teaching_md == "" and row.questions == []


def test_model_error_retries_then_succeeds(client, block, monkeypatch):
    llm = install(monkeypatch, [LLMError("服务不可用"), LLMError("再次不可用"), payload()])
    response = teach(client, block)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["degraded"] is False
    assert data["questions"][0]["stem"] == SAFE_QUESTION["stem"]
    assert len(llm.calls) == 3


def test_model_error_three_times_degrades(client, block, monkeypatch):
    llm = install(monkeypatch, [LLMError("一"), LLMError("二"), LLMError("三")])
    response = teach(client, block)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["degraded"] is True
    assert teaching.DEGRADED_NOTICE in data["lecture_md"]
    assert len(data["checkpoints"]) == 2
    assert len(llm.calls) == 3


def test_self_check_fallback_is_open_question_not_502(client, block, monkeypatch):
    llm = install(monkeypatch, [
        payload(COPY_QUESTION),
        {"question": copy.deepcopy(COPY_QUESTION)},
        {"question": copy.deepcopy(COPY_QUESTION)},
    ])
    response = teach(client, block)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["degraded"] is False
    question = data["questions"][0]
    assert question["type"] == "short_answer"
    assert question["stem"] == "用你自己的话解释：基数，并举一个本节没有出现的例子。"
    assert question["options"] == []
    # 难度沿用原题（本块按方案出 medium），不因降级改成 easy。
    assert question["difficulty"] == "medium"
    assert len(llm.calls) == 3
    with db.SessionLocal() as session:
        row = session.get(LectureBlock, block.id)
        stored = row.questions[0]
        assert stored["answer"] == ""
        assert stored["meta"]["self_check"]["fallback_used"] is True
        assert stored["meta"]["self_check"]["passed"] is True
        assert teaching.is_open_question(stored)
        assert teaching.grade_teaching_question(stored, "我的理解").correct is None
    submitted = client.post(f"/api/learning/blocks/{block.id}/submit", json={
        "question_id": question["id"], "answer": "我的理解",
    })
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["correct"] is None
    assert submitted.json()["remedy"]["type"] == "unknown"


def test_normal_generation_and_cache_unaffected(client, block, monkeypatch):
    llm = install(monkeypatch, [payload()])
    first = teach(client, block)
    assert first.status_code == 200, first.text
    data = first.json()
    assert data["degraded"] is False and data["cached"] is False
    assert data["lecture_md"] == LECTURE
    assert len(data["checkpoints"]) == 2
    assert data["questions"][0]["stem"] == SAFE_QUESTION["stem"]
    assert len(llm.calls) == 1
    cached = teach(client, block)
    assert cached.status_code == 200, cached.text
    assert cached.json()["cached"] is True
    assert cached.json()["degraded"] is False
    assert len(llm.calls) == 1
