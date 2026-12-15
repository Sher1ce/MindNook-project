import json
from pathlib import Path

import pytest

from app.services.agent import agent_engine
from app.services.platform import prompts


def test_topic_teaching_and_quiz_contract():
    system = prompts.chat_system("tutor", [])
    topic = system.split("- 专题教学（", 1)[1].split("- 单题求解（", 1)[0]
    for phrase in ("核心直觉", "推导公式", "无需联网或网页引用", "反对幂三指",
                   "反三角函数、对数函数、幂函数、三角函数、指数函数", "+C", "上下限随变量同步变换",
                   "2–3 道递进例题", "主要题型", "3–4 道递进单选题", "```quiz-block"):
        assert phrase in topic
    assert "输出前自查（不输出自查过程）" in system
    assert "例题覆盖和自测答案与解析的一致性" in system
    assert system.count(agent_engine.QUIZ_RULE) == 1
    example = json.loads(prompts.QUIZ_RULE.split("）：", 1)[1])
    assert set(example["questions"][0]) == {"stem", "options", "answer", "explanation"}
    for conflict in ("反对幂指三", "不额外加练习", "唯一的理解检查"):
        assert conflict not in system


def test_single_problem_scope_is_local():
    system = prompts.chat_system("tutor", [])
    single = system.split("- 单题求解（", 1)[1].split("教学原则：", 1)[0]
    for phrase in ("教我做这道题", "只训练一道题", "逐步推导", "易错点", "一次只检查一个关键点"):
        assert phrase in single
    for limit in ("只训练一道题", "一次只检查一个关键点", "唯一的检查题"):
        assert limit not in system.replace(single, "")
    assert "单题求解不自动附卡" in prompts.QUIZ_RULE


@pytest.mark.parametrize("module", [prompts, agent_engine])
def test_teaching_module_size(module):
    assert len(Path(module.__file__).read_text(encoding="utf-8").splitlines()) <= 600
