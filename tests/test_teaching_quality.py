"""Beta 1.17 讲解质量补丁，覆盖真实路由及模型输出修正分支。"""
import copy
import json
from types import SimpleNamespace

import pytest

from orchestrator_test_helpers import approve_review

from app import db
from app.llm import LLMError
from app.models import Course, CourseLesson, LectureBlock, Subject
from app.services import teaching


LECTURE = (
    "## 基数与最大符号\n\n"
    "基数表示一个数制可以使用的不同符号数量。十六进制使用十六种符号，最大符号是 F，"
    "其数值是 15。符号从零开始编号，因此最大符号数值等于基数减一。（依据：原文定义。）\n\n"
    "符号个数与最大符号数值属于不同概念。判断最大符号时，要先确定可用符号的数量，"
    "再核对从零起编号的规则，避免把符号个数当成最大符号的数值。"
)
COPY_QUESTION = {
    "stem": "十六进制的最大符号是什么？", "type": "single_choice", "difficulty": "easy",
    "options": [{"key": "A", "text": "F"}, {"key": "B", "text": "G"}],
    "answer": "A", "reason": "原文给出了最大符号", "pitfall": "注意符号范围",
}
TRANSFER_QUESTION = {
    "stem": "某数制有七种符号，从零编号。学生认为最大符号数值是七，请求出正确数值。",
    "type": "short_answer", "difficulty": "easy", "options": [],
    "answer": "最大符号的数值应为六", "reason": "将符号数量减一", "pitfall": "区分个数与编号",
}
PAYLOAD = {
    "lecture_md": LECTURE, "questions": [COPY_QUESTION],
    "checkpoints": [
        {"after_paragraph": 2, "prompt": "为什么最大符号数值与符号数量不同？",
         "expect": "符号从零编号，最大数值比数量少一", "hint": "观察编号的起点。"},
        {"after_paragraph": 3, "prompt": "如何诊断将符号个数视为最大数值的错误？",
         "expect": "区分个数和编号", "hint": "对照两种计数对象。"},
    ],
}


class QualityLLM:
    def __init__(self, responses):
        self.responses = copy.deepcopy(responses)
        self.calls = []

    @approve_review
    def chat(self, messages, **kwargs):
        self.calls.append(copy.deepcopy(messages))
        if "任务：苏格拉底 checkpoint 判定" in messages[0]["content"]:
            return json.dumps({"correct": True, "feedback": "推理正确。", "hint": "继续比较。"})
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response if isinstance(response, str) else json.dumps(response, ensure_ascii=False)


@pytest.fixture
def block(db_session):
    subject = Subject(user_id="local", name="质量补丁")
    db_session.add(subject)
    db_session.flush()
    course = Course(user_id="local", subject_id=subject.id, title="数制")
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, title="基数", order_index=1)
    db_session.add(lesson)
    db_session.flush()
    block = LectureBlock(course_id=course.id, lesson_id=lesson.id,
                         title="基数", content_md=LECTURE, order_index=0, questions=[])
    db_session.add(block)
    db_session.commit()
    return block


def assert_no_answers(value):
    if isinstance(value, dict):
        assert not {"expect", "answer"} & value.keys()
        for child in value.values():
            assert_no_answers(child)
    elif isinstance(value, list):
        for child in value:
            assert_no_answers(child)


def test_teach_isolates_answers_and_still_grades(client, block, monkeypatch):
    rewrite = {**COPY_QUESTION, "stem": "七种符号从零起编号，最大数值是多少？",
               "options": [{"key": "A", "text": "6"}, {"key": "B", "text": "7"}]}
    llm = QualityLLM([PAYLOAD, {"question": rewrite}])
    monkeypatch.setattr(teaching, "get_llm", lambda: llm)
    path = f"/api/learning/blocks/{block.id}"
    response = client.post(path + "/teach", json={"depth": "deep"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert_no_answers(data)
    assert all(set(item) == {"id", "after_paragraph", "prompt", "hint"}
               for item in data["checkpoints"])
    with db.SessionLocal() as session:
        stored = session.get(LectureBlock, block.id)
        checkpoints = teaching.teaching_metadata(stored)["checkpoints"]
        assert checkpoints[0]["expect"] == PAYLOAD["checkpoints"][0]["expect"]
        assert stored.questions[0]["meta"]["self_check"]["rewrite_attempted"]
    cached = client.post(path + "/teach", json={"depth": "deep"})
    assert cached.json() == {**data, "cached": True}
    assert len(llm.calls) == 2
    assert_no_answers(client.get(path).json())
    blocks = client.post(f"/api/courses/{block.course_id}/lessons/{block.lesson_id}/blocks")
    assert_no_answers(blocks.json())
    body = {"checkpoint_id": data["checkpoints"][0]["id"], "answer": "从零开始编号"}
    judged = client.post(path + "/checkpoint/answer", json=body)
    assert judged.status_code == 200, judged.text
    assert judged.json()["correct"] is True
    assert judged.json()["next_checkpoint"] == data["checkpoints"][1]
    assert_no_answers(judged.json())
    assert json.loads(llm.calls[-1][1]["content"])["checkpoint"]["expect"] == checkpoints[0]["expect"]
    assert client.post(path + "/checkpoint/answer", json=body).json() == judged.json()
    assert len(llm.calls) == 3


@pytest.mark.parametrize("question,lecture,matched", [
    (COPY_QUESTION, LECTURE, True),
    ({**COPY_QUESTION, "options": [{"key": "A", "text": "未讲过的结果"}]}, "A", False),
    ({**TRANSFER_QUESTION, "answer": "ｆｍｔ.Ｐｒｉｎｔｆ"}, "调用 fmt.Printf", True),
    ({**TRANSFER_QUESTION, "answer": "基 数\n减一"}, "规则为基数减一", True),
    ({**TRANSFER_QUESTION, "answer": "a-b"}, "a+b", False),
    ({**TRANSFER_QUESTION, "answer": "C 版本写作 int main(void)，Go 版本写作 func main()"},
     "C 的入口为 `int main(void)`。Go 的入口为 `func main()`。", True),
    ({**TRANSFER_QUESTION, "answer": "应调用 `fmt.Printf`"}, "使用 fmt.Printf 输出", True),
    (TRANSFER_QUESTION, LECTURE, False),
])
def test_answer_matching_uses_semantics_of_choice_and_normalization(question, lecture, matched):
    assert teaching._answer_in_lecture(question, lecture) is matched


def test_non_copyable_question_kept_without_model_call(monkeypatch):
    llm = QualityLLM([])
    monkeypatch.setattr(teaching, "get_llm", lambda: llm)
    question = teaching.normalize_question(TRANSFER_QUESTION)
    question["meta"] = {"existing": "preserved"}
    result = teaching.self_check_questions(SimpleNamespace(content_md=LECTURE), LECTURE, [question])
    assert {key: value for key, value in result[0].items() if key != "meta"} == {
        key: value for key, value in question.items() if key != "meta"
    }
    assert result[0]["meta"]["existing"] == "preserved"
    assert result[0]["meta"]["self_check"]["initial_match"] is False
    assert "self_check" not in question["meta"]
    assert llm.calls == []


@pytest.mark.parametrize("rewrite", [
    {"question": COPY_QUESTION}, {}, "bad json", LLMError("retryable"),
])
def test_repeated_copy_or_invalid_rewrite_gets_transfer_replacement(monkeypatch, rewrite):
    llm = QualityLLM([rewrite, {"question": TRANSFER_QUESTION}])
    monkeypatch.setattr(teaching, "get_llm", lambda: llm)
    question = teaching.normalize_question(COPY_QUESTION)
    question["_teaching"] = {"depth": "deep", "checkpoints": [{"expect": "private"}]}
    result = teaching.self_check_questions(SimpleNamespace(content_md=LECTURE), LECTURE, [question])[0]
    assert result["stem"] == TRANSFER_QUESTION["stem"]
    assert result["id"] != question["id"] and result["difficulty"] == "easy"
    assert result["_teaching"] == question["_teaching"]
    assert result["meta"]["self_check"]["fallback_used"] is True
    assert result["meta"]["self_check"]["passed"] is True
    assert len(llm.calls) == 2
    assert "换例子/求判断" in llm.calls[1][0]["content"]


def test_rewrite_once_retains_difficulty_and_saves_result(monkeypatch):
    rewrite = {**COPY_QUESTION, "stem": "七种符号从零起编号，最大数值是多少？",
               "options": [{"key": "A", "text": "6"}, {"key": "B", "text": "7"}],
               "difficulty": "hard"}
    llm = QualityLLM([{"question": rewrite}])
    monkeypatch.setattr(teaching, "get_llm", lambda: llm)
    original = teaching.normalize_question(COPY_QUESTION)
    result = teaching.self_check_questions(SimpleNamespace(content_md=LECTURE), LECTURE, [original])[0]
    assert result["stem"] == rewrite["stem"] and result["difficulty"] == "easy"
    assert result["meta"]["self_check"] == {
        "version": 1, "initial_match": True, "rewrite_attempted": True,
        "rewrite_match": False, "fallback_used": False, "passed": True,
    }
    assert len(llm.calls) == 1


def test_failed_replacement_uses_insurance_question_and_caches(client, block, monkeypatch):
    """Beta 1.18：teach 不再因单次生成失败返回 502；两轮改写仍可抄时用保险开放题兜底。"""
    llm = QualityLLM([PAYLOAD, {"question": COPY_QUESTION}, {"question": COPY_QUESTION}])
    monkeypatch.setattr(teaching, "get_llm", lambda: llm)
    response = client.post(f"/api/learning/blocks/{block.id}/teach", json={"depth": "deep"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["degraded"] is False
    assert body["questions"], "保险题应至少返回一道题"
    assert body["questions"][0]["type"] == "short_answer"
    assert not any(key in body["questions"][0] for key in ("answer", "reason", "pitfall"))
    with db.SessionLocal() as session:
        stored = session.get(LectureBlock, block.id)
        assert stored.teaching_md
        assert stored.questions
        meta = stored.questions[0].get("meta") or {}
        assert meta.get("self_check", {}).get("fallback_used") is True
        # 保险题没有固定答案，不能被当作可抄题
        assert not str(stored.questions[0].get("answer") or "").strip()


def test_old_cache_is_checked_once_and_preserves_checkpoint_ids(client, block, db_session, monkeypatch):
    checkpoints = teaching.normalize_checkpoints(PAYLOAD["checkpoints"], LECTURE)
    question = teaching.normalize_question(COPY_QUESTION)
    question["_teaching"] = {"depth": "deep", "checkpoints": checkpoints}
    block.teaching_md = LECTURE
    block.questions = [question]
    db_session.commit()
    rewrite = {**COPY_QUESTION, "stem": "七种符号从零起编号，最大数值是多少？",
               "options": [{"key": "A", "text": "6"}, {"key": "B", "text": "7"}]}
    llm = QualityLLM([{"question": rewrite}])
    monkeypatch.setattr(teaching, "get_llm", lambda: llm)
    path = f"/api/learning/blocks/{block.id}/teach"
    first = client.post(path, json={"depth": "deep"})
    assert first.status_code == 200, first.text
    assert first.json()["cached"] is True
    assert first.json()["questions"][0]["id"] != question["id"]
    assert first.json()["checkpoints"] == [teaching.checkpoint_out(item) for item in checkpoints]
    assert_no_answers(first.json())
    assert client.post(path, json={"depth": "deep"}).json() == first.json()
    assert len(llm.calls) == 1


@pytest.mark.parametrize("depth", ["concise", "standard", "deep"])
def test_prompts_include_required_verbatim_quality_rules(depth):
    system = teaching.teaching_system(None, depth=depth)
    assert teaching.DEPTH_COUNT_RULE in teaching.DEPTH_RULES[depth]
    assert teaching.DEPTH_COUNT_RULE in system
    assert ("每个只考一个可解释推理步骤；优先比较/解释原因/诊断误区；避免是非与二选一复述；"
            "先写完正文再决定挂载段；after_paragraph 指向首次提供该知识的正文段，"
            "禁止指向标题段或未讲到的部分；hint 只提示观察对象，不给公式/结论") in system
    assert ("在既定难度与原文范围内，配套题须要求运用讲过的方法解释或辨析；生成后自检："
            "若题干/选项可直接从 lecture_md 抄同一句、同一行代码或同一数值作答，"
            "则改写题目；不得为凑题而出送分题") in system
