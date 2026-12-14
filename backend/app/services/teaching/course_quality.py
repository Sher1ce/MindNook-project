"""Validate the common lesson rubric before a draft is counted as a lesson."""

import re

from .course_evidence import teaching_terms

_SECTION = re.compile(r"(?m)^##[ \t]+([^\n]+)\n")
_CITATION = re.compile(r"\[L(\d{1,8})\]")
_NUMBERS = re.compile(r"(?<![A-Za-z])\d+(?:\.\d+)?(?:[%％])?")
_ACTION_GROUPS = (
    re.compile(r"定位|找出|标出|指出|识别|判断|辨认|辨别|identify|find|locate", re.I),
    re.compile(r"区分|比较|分类|对照|区别|对比|compare|classify|distinguish", re.I),
    re.compile(r"计算|求出|写出|实现|改写|执行|运行|补全|编写|创建|生成|遍历|统计|累计|汇总|输出|打印|写入|更新|筛选|访问|calculate|implement|write|run", re.I),
    re.compile(r"解释|说明|描述|论证|证明|归纳|分析|评估|评价|阐述|推断|推导|陈述|概括|describe|explain|argue|justify", re.I),
    re.compile(r"应用|操作|选择|构造|验证|检验|设计|检查|测试|核对|使用.+(?:访问|更新|筛选|保存|读取|记录|定位)|用.+解决|apply|choose|construct|verify|design", re.I),
)
_EXAMPLE_PART = re.compile(
    r"(?m)^\s*(?:[-*]|\d+[.)]|#{1,4})?\s*(?:\[通用\][ \t]*)?(?:\*\*)?(?:\[通用\][ \t]*)?"
    r"(?:\d+[.)]\s*)?(?:操作|运行)?(输入(?:数据|参数|条件|示例)?|步骤|过程|推导|分析|结果|预期输出|输出|结论)"
    r"(?:\*\*)?\s*(?:[:：]|(?<=\S)(?=\s*\n))\s*(?:\*\*)?",
)
_CONCRETE = re.compile(r"[\d`「『“\"=]|给定|假设|给出|用户|场景|情境|数据|代码|given|input|scenario", re.I)
_SOLUTION = re.compile(
    r"(?im)^\s*(?:(?:[-*#]|\*\*)\s*)*(?:参考)?(?:正确答案|答案|解析|解答|解法|评分锚点|answer|solution)"
    r"(?:\s*[:：]|\s*$)|参考答案(?:为|是)|正确(?:结论|选项)(?:为|是)|应当选择[ABCD]",
)
_HEDGES = re.compile(r"总是|一定|必然|保证|完全|彻底|消除|杜绝|从不|绝不|不再|always|guarantees?|eliminates?|never", re.I)
_NEGATION = re.compile(r"不能|不会|不等于|并非|无法|不可|不保证|cannot|does not|is not", re.I)
_PLACEHOLDER = re.compile(r"讲义暂未生成|讲义尚未生成|后续补充|待补充|资料阅读草稿")


def _actions(text: str) -> set[int]:
    return {index for index, pattern in enumerate(_ACTION_GROUPS) if pattern.search(text)}


def _covers_focus(text: str, focus: str) -> bool:
    if focus.casefold() in text.casefold():
        return True
    focus_terms = teaching_terms(focus)
    overlap = len(focus_terms & teaching_terms(text))
    return bool(focus_terms) and overlap >= min(2, len(focus_terms)) and overlap / len(focus_terms) >= .30


def validate_objectives(objectives: list[str], focus: str) -> None:
    if len(focus.strip()) < 2 or not any(_actions(item) for item in objectives):
        raise ValueError("学习目标必须说明可观察动作与本课检查要点")


def _sections(content: str) -> dict[str, str]:
    # Markdown inside a fenced example cannot replace a section or exercise.
    masked = re.sub(r"(?ms)^ {0,3}(```+|~~~+)[^\n]*\n.*?^ {0,3}\1\s*$",
                    lambda match: re.sub(r"(?m)^#", "＃", match.group()), content)
    matches = list(_SECTION.finditer(masked))
    return {match[1].strip(): content[match.end():matches[index + 1].start() if index + 1 < len(matches)
                                    else len(content)].strip()
            for index, match in enumerate(matches)}


def _normalize_example_label(label: str) -> str:
    if label.startswith("输入"):
        return "输入"
    if label in {"步骤", "过程", "推导", "分析"}:
        return "步骤"
    return "结果"


def _verify_example(example: str) -> None:
    parts = _EXAMPLE_PART.split(example)
    raw_labels = parts[1::2]
    labels = [_normalize_example_label(item) for item in raw_labels]
    if "输入" not in labels or "步骤" not in labels or "结果" not in labels:
        raise ValueError("示例需要独立的具体输入、过程和可核对结果")
    in_idx = labels.index("输入")
    step_idx = labels.index("步骤")
    res_idx = len(labels) - 1 - labels[::-1].index("结果")
    if not (in_idx < step_idx < res_idx):
        raise ValueError("示例需要独立的具体输入、过程和可核对结果")
    segments = parts[2::2]
    given = segments[in_idx]
    steps = "\n".join(segments[in_idx + 1:res_idx])
    result = "\n".join(segments[res_idx:])
    if (not _CONCRETE.search(given)
            or sum(char.isalnum() for char in steps) < 12
            or not re.search(r"[\w]|\[\s*\]|\{\s*\}", result)
            or result.strip("。！.! \n") in {"完成", "成功", "正确", "见上"}
            or given.strip() == result.strip()):
        raise ValueError("示例需要独立的具体输入、过程和可核对结果")
    if "```" in example and not re.search(r"(?m)^\s*```\w*[\w+-]*\s*\n[\s\S]+?^\s*```\s*$", example):
        raise ValueError("代码示例需要完整的多行代码块和可核对结果")


def _verify_exercise(exercise: str, example: str, objectives: list[str], focus: str) -> None:
    exercise_terms = teaching_terms(exercise)
    covers_objective = any(
        len(exercise_terms & terms) >= max(2, len(terms) * .19)
        for terms in map(teaching_terms, objectives)
    )
    needs_concrete = 2 in _actions(" ".join(objectives))
    if _SOLUTION.search(exercise) or _CITATION.search(exercise):
        raise ValueError("独立练习只保留题干，不附答案或资料编号")
    if not (_covers_focus(exercise, focus) or covers_objective):
        raise ValueError("独立练习偏离本课考查技能，请围绕该技能出题")
    if not _actions(exercise) & _actions(" ".join(objectives)):
        raise ValueError("独立练习须要求学生执行与本课学习目标一致的动作")
    if needs_concrete and not _CONCRETE.search(exercise):
        raise ValueError("计算或编程练习须给出具体输入或可操作情境")
    if any(line.strip(" -*") in example for line in exercise.splitlines() if len(line.strip(" -*")) >= 16):
        raise ValueError("独立练习应使用新输入")


def _supports(claim: str, quote: str) -> bool:
    if "[通用]" in claim:
        head = claim.split("[通用]", 1)[0].strip()
        if head:
            claim = head
    claim = _CITATION.sub("", claim)
    verbatim = " ".join(claim.split()).lstrip("> ").rstrip(" 。.")
    compact_claim = re.sub(r"\s+", "", verbatim)
    compact_quote = re.sub(r"\s+", "", quote)
    if len(compact_claim) >= 12 and compact_claim in compact_quote:
        return True
    for term, pattern in (("程度", _HEDGES), ("否定", _NEGATION)):
        left = {match.casefold() for match in pattern.findall(claim)}
        right = {match.casefold() for match in pattern.findall(quote)}
        if (term == "程度" and not left <= right) or (term == "否定" and bool(left) != bool(right)):
            return False
    if not set(_NUMBERS.findall(claim)) <= set(_NUMBERS.findall(quote)):
        return False
    terms, source_terms = teaching_terms(claim), teaching_terms(quote)
    return len(terms & source_terms) >= min(5, len(terms)) and len(terms & source_terms) / max(1, len(terms)) >= .43


def validate_lesson(content: str, objectives: list[str], focus: str, citations: list[dict]) -> None:
    validate_objectives(objectives, focus)
    if _PLACEHOLDER.search(content):
        raise ValueError("讲义只有待补内容")
    sections = _sections(content)
    for name, minimum in SECTION_MINIMUM.items():
        if sum(character.isalnum() for character in sections.get(name, "")) < minimum:
            raise ValueError(f"讲义小节内容不足：{name}")
    _verify_example(sections["完整示例"])
    _verify_exercise(sections["独立练习"], sections["完整示例"], objectives, focus)
    claims = sections["核心概念"].splitlines()
    by_id: dict[int, list[str]] = {}
    for citation in citations:
        by_id.setdefault(citation["source_id"], []).append(citation["quote"])
    if not citations and (_CITATION.search(content) or "[通用]" not in content):
        raise ValueError("通用讲义需要来源边界，不能附教材引用")
    if citations:
        if not any(_CITATION.search(line) for line in claims):
            raise ValueError("核心论断需要紧邻原文引用")
        for line in content.splitlines():
            ids = [int(value) for value in _CITATION.findall(line)]
            if any(not any(_supports(line, quote) for quote in by_id.get(identifier, [])) for identifier in ids):
                raise ValueError("引用摘录未支持紧邻的论断")


_FENCE = re.compile(r"^ {0,3}([\x60]{3,}|~{3,})(.*)$")
SECTION_MINIMUM = {"核心概念": 28, "完整示例": 48, "易错点": 18, "独立练习": 20}
_V4_HEADINGS = tuple(SECTION_MINIMUM)


def lesson_contract(plan):
    """Use the same action groups and ordered sections for writing and validation."""
    objectives = " ".join(plan["objectives"])
    actions = [match[0] for pattern in _ACTION_GROUPS if (match := pattern.search(objectives))]
    return {
        "各节最低有效字数": SECTION_MINIMUM,
        "核心概念需解释": plan["assessment_focus"],
        "练习至少执行以下一种动作": actions,
        "练习须有具体输入": 2 in _actions(objectives),
    }


_RAW_HTML = re.compile(r"<!--|</?[A-Za-z][\w-]*(?:\s|/?>)")
_V4_DISCLOSURE = re.compile(
    r"(?:参考|标准|正确)?(?:答案|解答|解析|解题思路|评分(?:锚点|要点)|提示)\s*(?:[:：]|(?:为|是|选)\s*)"
    r"|(?:参考|标准|正确)答案|应(?:该|当)选|正确(?:选项|结论|结果)|"
    r"\b(?:answer|solution|explanation|hint|rubric)\s*[:：]|\b(?:the answer is|therefore choose)\b",
    re.I,
)


def _aligned_concept(text, focus, objectives):
    if _covers_focus(text, focus):
        return True
    # Accept a paraphrase only with independent subject and objective evidence.
    terms = teaching_terms(text)
    common = teaching_terms("解释判断说明分析选择比较实际应用问题条件方法理解掌握评估定位使用区分")
    anchors = (teaching_terms(focus) & terms) - common
    if not anchors:
        return False
    for objective in objectives:
        detail = teaching_terms(objective) - common - teaching_terms(focus)
        if len(detail & terms) >= max(2, len(detail) * .25):
            return True
    return False


def validate_v4_markdown(content, objectives, focus, citations):
    headings, prose = [], []
    fence = None
    for line in content.splitlines():
        marker = _FENCE.fullmatch(line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = None
            elif headings and headings[-1] == "独立练习":
                prose.append(line)
            continue
        if marker:
            fence = marker[1]
            continue
        if matched := re.match(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*$", line):
            if len(matched[1]) <= 2:
                if len(matched[1]) != 2:
                    raise ValueError("讲义包含多余标题")
                headings.append(matched[2])
        # Markdown renders balanced inline code as text. Keep the original for disclosure checks.
        visible = re.sub(r"(?<![\\\x60])\x60([^\x60]+)\x60(?!\x60)", "", line)
        if _RAW_HTML.search(visible) or re.search(r"!\[[^\]]*\][ \t]*(?:\(|\[)", visible):
            raise ValueError("讲义包含 HTML 或图片引用")
        if headings and headings[-1] == "独立练习":
            prose.append(line)
    if fence or tuple(headings) != _V4_HEADINGS or re.search(r"[:：,，=]\s*$", content):
        raise ValueError("讲义结构不完整")
    exercise = re.sub(r"[\x60*_>\[\]（）()]", "", "\n".join(prose))
    if _V4_DISCLOSURE.search(exercise):
        raise ValueError("独立练习包含答案或提示")
    validate_lesson(content, objectives, focus, citations)
    if not _aligned_concept(_sections(content)["核心概念"], focus, objectives):
        raise ValueError("核心概念必须讲解本课考查技能")
