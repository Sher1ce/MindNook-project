"""Regression cases from the v4 grounded and general course canaries."""
import json
from time import monotonic

import pytest

from app.services.teaching import course_lesson_writer as writer
from app.services.teaching import course_quality as quality


PLAN = {"assessment_focus": "定位 RAG 在技术演进中的位置", "objectives": ["解释检索增强生成与微调的区别"],
        "title": "检索增强生成", "knowledge_points": ["RAG"], "chapter": "模型应用"}
SOURCE = {"source_id": 3, "text": "检索增强生成依靠搜索外部文档为回答引入上下文。", "document_title": "原资料",
          "document_id": "local", "chunk_id": "only", "locator": "第 9 页"}


def _lesson():
    return writer.fake_lesson_markdown(PLAN)


def test_paraphrase_requires_subject_and_independent_detail():
    text = "RAG 把外部检索增强生成过程引入推理，而微调通过更新参数改变行为。"
    focus = PLAN["assessment_focus"]
    assert not quality._covers_focus(text, focus)
    assert quality._aligned_concept(text, focus, PLAN["objectives"])
    for unrelated in ("RAG 是个缩写。", "分析检索增强生成与微调的区别。", "给出具体数据，解释每个步骤。"):
        assert not quality._aligned_concept(unrelated, focus, PLAN["objectives"])


def test_excerpts_are_server_resolved_and_do_not_escape_the_claim():
    raw = _lesson().replace("## 核心概念", "## 核心概念\n{{Q1}}\n{{Q97}}\n任何模型都能消除错误 {{Q1}}")
    result = writer._checked_markdown(raw, [SOURCE], PLAN)
    assert SOURCE["text"] + " [L3]" in result.content
    assert "原资料 · 第 9 页" in result.content
    assert "消除错误 [L" not in result.content and "{{Q" not in result.content
    assert "移除" in result.notice
    assert not writer._reading_pack([dict(SOURCE, text="![外部](https://invalid.example/a.png)")], PLAN)[1]


@pytest.mark.parametrize("line", ["<script>alert(1)</script>", "![img](https://example.org)"])
def test_inline_code_is_literal_but_prose_html_is_rejected(line):
    raw = _lesson().replace("## 易错点", "## 易错点\n" + line)
    with pytest.raises(ValueError, match="HTML"):
        writer._checked_markdown(raw, [], PLAN)
    assert line in writer._checked_markdown(raw.replace(line, chr(96) + line + chr(96)), [], PLAN).content
    with pytest.raises(ValueError, match="答案"):
        writer._checked_markdown(_lesson() + chr(96) + "答案：42" + chr(96), [], PLAN)


def test_exercise_repair_preserves_prose_and_never_replays_solution(monkeypatch):
    calls = []
    first = _lesson() + "参考答案：秘密答案"
    exercise = "给定新情境，解释检索增强生成与微调的区别，定位 RAG 在技术演进中的位置。"

    def complete(factory, messages, **opts):
        calls.append((json.loads(messages[1]["content"]), opts))
        return first if len(calls) == 1 else exercise

    monkeypatch.setattr(writer, "complete_course_text", complete)
    result = writer.write_lesson(PLAN, {}, "入门", "", [], monotonic() + 95)
    assert result.content.split("## 独立练习")[0] == first.split("## 独立练习")[0]
    assert result.content.endswith(exercise)
    assert len(calls) == 2 and calls[1][1]["max_tokens"] == 1000
    assert "秘密答案" not in str(calls) and "秘密答案" not in result.content
    assert calls[0][0]["检查要求"]["各节最低有效字数"] == quality.SECTION_MINIMUM
