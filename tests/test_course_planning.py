"""Exercise the normal API and course rubric with isolated source fixtures."""

import json
from time import monotonic

import pytest

from app.llm import FakeLLM
from app.models import Chunk, Document
from app.schemas.course_planning import CourseV4Outline
from app.schemas.course_spec import normalize_spec
from app.services.teaching import course_evidence, course_planning
from app.services.teaching.course_planning import _align_verbatim_citations, _outline
from app.services.teaching.course_quality import validate_lesson


def _document(session, title, sections, *, user="local"):
    doc = Document(user_id=user, status="ready", title=title, source_type="text")
    session.add(doc)
    session.flush()
    rows = []
    for number, (heading, section, text) in enumerate(sections, 1):
        row = Chunk(user_id=user, document_id=doc.id, ordinal=number, heading=heading, section_id=section,
                    locator=f"第 {number} 页#{number}", text=text)
        session.add(row)
        rows.append(row)
    session.commit()
    return doc.id, rows


def test_v4_outline_owns_quotes_but_rejects_out_of_topic_source_ids():
    original = "条件筛选是指用一个布尔表达式决定是否保留元素。"
    source = {"source_id": 1, "topic_id": 1, "heading": "条件筛选", "text": original}
    lesson = {"title": "条件筛选", "objectives": ["实现条件筛选，保留符合条件的元素"],
              "assessment_focus": "条件筛选", "topic_id": 1,
              "evidence": [{"source_id": 1, "quote": "模型自行组织的提纲"}]}
    response = {"title": "编程入门", "lessons": [lesson]}
    result = _outline(response, 1, [source], schema=CourseV4Outline)
    assert result.lessons[0].evidence[0]["quote"] == original
    lesson["source_ids"] = [2]
    with pytest.raises(ValueError, match="锚点必须属于选定主题"):
        _outline(response, 1, [source], schema=CourseV4Outline)


def test_v4_outline_retries_with_action_feedback(monkeypatch):
    calls = []

    def complete(_model, messages, **_kwargs):
        calls.append(list(messages))
        goal = "熟悉基本概念" if len(calls) == 1 else "实现条件筛选并保留符合条件的元素"
        return json.dumps({"title": "Python 入门", "lessons": [
            {"title": f"条件筛选 {n}", "objectives": [goal], "assessment_focus": "条件筛选"}
            for n in range(4)
        ]})

    monkeypatch.setattr(course_planning, "complete_course_text", complete)
    spec = normalize_spec(None, learner_level=None, duration_hours=4).model_copy(
        update={"pace": "quick", "target_lessons": 4},
    )
    plan = course_planning.outline_v4(
        title="Python 入门", goal="练习条件筛选", spec=spec, subject=None,
        sources=[], introductions=[], model=None, deadline=monotonic() + 10,
    )
    assert len(calls) == 2
    assert "可观察动作" in calls[1][-1]["content"]
    assert len(plan.lessons) == 4


FILTER = (
    "条件筛选是指用一个布尔表达式决定是否保留元素。条件为真时保留当前元素。"
    "例如输入列表 [3, 7, 9]，先判断各个数是否大于 5。"
)
CONTINUATION = "依次比较 3、7、9 与阈值 5。第一次比较为假，后两次为真，最终输出列表 [7, 9]。"
COUNTER = (
    "条件筛选也能用于字符串。检查每项是否以小写字母 a 开头时，"
    "输入 `apple` 与 `Berry` 将分别保留和丢弃。比较前先确认是否需要忽略字母大小写。"
)


def test_selected_material_coverage_and_attributable_adjacent_context(client, db_session, monkeypatch):
    first, chunks = _document(db_session, "筛选基础", [
        ("条件筛选", "1.1", FILTER), ("条件筛选", "1.1", CONTINUATION),
        ("边界外片段", "1.2", "WRONG_SECTION 短段，不能用来补全上一节。"),
        ("条件筛选", "1.1", "参考答案：UNSAFE_SELECTED。"),
    ])
    second, second_chunks = _document(db_session, "筛选实例", [("条件筛选续", "2.1", COUNTER)])
    intro, _ = _document(db_session, "课程简介", [
        ("封面", None, "课程名称：入门程序设计\n授课教师：某老师"),
        ("课程导言", None, "本课程介绍教学安排和学习方式。每周按计划阅读资料，按要求提交作业。"),
    ])
    duplicate, _ = _document(db_session, "同主题的讲义复印件", [("条件筛选", "1.1", FILTER)])
    independent, _ = _document(db_session, "字典计数导入", [("绪论：字典计数", "3.1",
        "字典计数是指将元素映射到出现频率。每遇到一个元素就把相应计数加一。"
        "输入字符串 aba 时，计算后输出 a 有两次，b 有一次。")])
    foreign, _ = _document(db_session, "租户外的练习", [("条件筛选", "1.1", FILTER)], user="other")
    _document(db_session, "未选资料", [("条件筛选", "1.1", "UNSELECTED " + FILTER)])

    messages = []
    original = FakeLLM.chat
    queries = []
    actual_retrieve = course_evidence.retrieve_many

    def record(self, chat_messages, **kwargs):
        payload = json.loads(chat_messages[1]["content"])
        messages.append((chat_messages[0]["content"], payload))
        result = json.loads(original(self, chat_messages, **kwargs))
        if "任务：课时内容" in chat_messages[0]["content"]:
            for item, scope in zip(result["lessons"], payload["lessons"], strict=True):
                sources = {source["chunk_id"]: source for source in scope["sources"]}
                for identifier in (chunks[1].id, second_chunks[0].id):
                    if identifier not in sources:
                        continue
                    source = sources[identifier]
                    quote = " ".join(source["text"].split())[:120]
                    item["evidence"].append({"source_id": source["source_id"], "quote": quote})
                    item["content_md"] = item["content_md"].replace(
                        "## 易错点", f"## 易错点\n{quote} [L{source['source_id']}]\n",
                    )
        return json.dumps(result, ensure_ascii=False)

    def record_queries(db, per_lesson, document_ids, **kwargs):
        queries.append((per_lesson, document_ids, kwargs))
        return actual_retrieve(db, per_lesson, document_ids, **kwargs)

    monkeypatch.setattr(FakeLLM, "chat", record)
    monkeypatch.setattr(course_evidence, "retrieve_many", record_queries)

    def generate(selected):
        response = client.post("/api/courses/generate", json={
            "title": "Python 入门", "goal": "用 Python 处理基础数据", "duration_hours": 8,
            "document_ids": selected,
        })
        assert response.status_code == 200, response.text
        return response.json()

    baseline = generate([first, second])
    added_context = generate([first, second, intro, duplicate])
    expanded = generate([first, second, intro, duplicate, independent])
    assert baseline["total_lessons"] == added_context["total_lessons"] == 1
    assert expanded["total_lessons"] == 2
    assert baseline["bootstrap_meta"]["coverage_gaps"]
    references = baseline["bootstrap_meta"]["lesson_evidence"][0]
    assert {(item["document_id"], item["locator"]) for item in references} == {
        (first, chunks[0].locator), (first, chunks[1].locator), (second, second_chunks[0].locator),
    }
    combined = json.dumps(messages, ensure_ascii=False)
    assert "UNSAFE_SELECTED" not in combined and "UNSELECTED" not in combined and "WRONG_SECTION" not in combined
    assert any(payload.get("introductions_for_description_only") for _, payload in messages)
    assert all(scope["strict_document_scope"] and scope["safe_chunks_only"] and not scope["cloud_allowed"]
               for _, _, scope in queries)
    assert all(any("定义 适用条件" in term for term in batch) and any("示例 输入 步骤 结果 反例" in term for term in batch)
               for batch, _, _ in queries)
    assert client.post("/api/courses/generate", json={"document_ids": [intro]}).status_code == 422
    assert client.post("/api/courses/generate", json={"document_ids": [first, foreign]}).status_code == 404


QUOTE = "过程奖励模型 PRM 对解题步骤分别评分。过程评价可以定位第一个错误步骤，结果评价只能检查最终答案。"
FORMAL_LESSON = f"""# 通用大模型与推理大模型的原理辨析

## 核心概念
{QUOTE} [L1]
[通用] 训练方法、实际展现的模型能力，以及使用时的推理预算是三个不同的观察维度。

## 完整示例
[通用]
输入：核对链条 $3+4=8$，$8-1=6$，给出的最终结果为 6。
步骤：检查结果时直接计算 $3+4-1$ 得到 6。逐步核对时，第一行应得 7，第二行的左边应得 7。
结果：最终结果正确，第一步和第二步的计算均有问题。过程评价先指出第一步。

## 易错点
看到最终结果正确就认定中间没有出错。逐行检查等式可以避免忽略相互抵消的错误。

## 独立练习
给定链条 $10-4=5$，$5+2=8$，定位第一个错误步骤，并说明最终结果能否证明过程正确。
"""
OBJECTIVES = ["定位第一个错误步骤", "解释过程评价与结果评价的区别"]


@pytest.mark.parametrize("variant", ["valid", "unsupported", "empty_example", "unrelated", "revealed"])
def test_course_quality_checks_prm_case(variant):
    lesson = FORMAL_LESSON
    if variant == "unsupported":
        lesson = lesson.replace(QUOTE, "过程奖励模型 PRM 可以彻底消除幻觉，并保证所有推理结果正确。")
    elif variant == "empty_example":
        lesson = lesson.replace("输入：核对链条 $3+4=8$，$8-1=6$，给出的最终结果为 6。", "请准备一个案例。")
    elif variant == "unrelated":
        lesson = lesson.replace("给定链条 $10-4=5$，$5+2=8$，定位第一个错误步骤，并说明最终结果能否证明过程正确。",
                                "假设法律机器人没有 2025 年后的法规，请判断该法规的时效性并说明取证流程。")
    elif variant == "revealed":
        lesson += "\n参考答案：第一个错误发生在第一步。"
    if variant == "valid":
        validate_lesson(lesson, OBJECTIVES, "第一个错误步骤", [{"source_id": 1, "quote": QUOTE}])
    else:
        with pytest.raises(ValueError):
            validate_lesson(lesson, OBJECTIVES, "第一个错误步骤", [{"source_id": 1, "quote": QUOTE}])


def test_course_quality_accepts_short_concrete_output_and_multiple_quotes_per_source():
    first, second = QUOTE.split("。", 1)
    lesson = FORMAL_LESSON.replace(f"{QUOTE} [L1]", f"{first}。[L1]\n{second}[L1]")
    lesson = lesson.replace("输入：", "[通用] 输入：")
    lesson = lesson.replace("结果：最终结果正确，第一步和第二步的计算均有问题。过程评价先指出第一步。", "预期输出：6")
    validate_lesson(lesson, OBJECTIVES, "第一个错误步骤", [
        {"source_id": 1, "quote": first}, {"source_id": 1, "quote": second},
    ])


def test_citation_alignment_requires_an_exact_sentence_in_the_selected_excerpt():
    first, second = QUOTE.split("。", 1)
    wrong = "过程奖励模型可以彻底消除模型幻觉。[L3]"
    source = {"source_id": 1, "text": QUOTE, "document_id": "selected"}
    text, evidence = _align_verbatim_citations(f"{second}[L2]\n{wrong}", [{"source_id": 1, "quote": first}], [source])
    assert text == f"{second} [L1]\n{wrong}"
    assert evidence == [{"source_id": 1, "document_id": "selected", "quote": QUOTE}]
