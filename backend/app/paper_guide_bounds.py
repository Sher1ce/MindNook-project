"""F1 论文导读内容边界与降级内容（N01）：统一隐藏材料边界 + 降级净化。

公开文本（goal/analogy/question/content_blocks/source_refs.quote/判分反馈）不得出现：
- 任何阶段的参考答案或判分锚点原文（隐藏集合跨阶段统一匹配，不限于本阶段）；
- 未解锁（本阶段允许字段之外）的论文原文叶节点。

短值规则（短语上下文）：长度在 [SHORT_MIN, 阈值) 的隐藏值/叶节点只在“独立词元”
出现时判回显（前后不是字母/数字/汉字），避免普通短词误伤；长度 1–2 的值无法与
正常行文可靠区分，不做子串检查，依赖 N03 的结构防线（判分响应不含答案/解析、
揭示必须显式请求）。能力边界：无法防止任意改写或片段形式的语义剧透。
"""
import logging
import re

from .paper_schemas import GuideContent, GuideStageContent

logger = logging.getLogger(__name__)

STAGE_TITLES = ("问题：论文要解决什么", "方法：作者怎么做", "证据：实验凭什么支持", "结论：所以怎样")
# F07：各阶段允许引用的分析字段，越界引用按有界重试/安全降级处理。
STAGE_FIELDS = {
    1: ("research_question",),
    2: ("methods", "glossary", "key_formulas"),
    3: ("data_and_experiments", "reproducibility"),
    4: ("main_findings", "limitations"),
}
ECHO_MIN = 6    # 隐藏值整串子串检查的最短敏感长度
SCOPE_MIN = 10  # 未解锁叶节点整串子串检查的最短敏感长度
SHORT_MIN = 3   # 短语上下文检查的最短长度；更短的值见模块说明
SAFE_PLACEHOLDER = "（该内容与未解锁阶段或评分依据相关，暂不在此展示。）"
SAFE_FEEDBACK = "判分依据与参考答案有关，请对照本阶段讲解自查。"
MAX_BLOCK_TEXT = 4000   # 降级文本块上限，远离 schema 的 12000
MAX_REF_QUOTE = 120     # 降级引用只取真实连续前缀，不补省略号


def _leak(secret: str, text: str, plain_min: int) -> bool:
    """secret 是否回显于 text：长值整串子串匹配，短值按独立词元短语上下文匹配。"""
    if len(secret) >= plain_min:
        return secret in text
    if len(secret) >= SHORT_MIN:
        return re.search(r"(?<![0-9A-Za-z\u4e00-\u9fff])" + re.escape(secret)
                         + r"(?![0-9A-Za-z\u4e00-\u9fff])", text) is not None
    return False


def _analysis_leaves(analysis: dict) -> dict[str, list[str]]:
    """八字段的原始字符串叶节点：逐字校验只在单个叶节点内匹配。"""
    leaves: dict[str, list[str]] = {}
    for key in ("research_question", "methods", "data_and_experiments"):
        text = str(analysis.get(key) or "").strip()
        leaves[key] = [text] if text else []
    for key in ("main_findings", "limitations", "reproducibility"):
        leaves[key] = [str(item).strip() for item in analysis.get(key) or []
                       if str(item).strip()]
    glossary = [str(item.get(key) or "").strip() for item in analysis.get("glossary") or []
                if isinstance(item, dict) for key in ("term", "explanation")]
    leaves["glossary"] = [text for text in glossary if text]
    formulas = [str(item.get(key) or "").strip() for item in analysis.get("key_formulas") or []
                if isinstance(item, dict) for key in ("formula", "explanation", "variables")]
    leaves["key_formulas"] = [text for text in formulas if text]
    return leaves


def _validate_refs(content: GuideContent, analysis: dict, *, keep_missing: bool = False) -> None:
    # 引用必须逐字来自阶段允许字段的某个叶节点；一条不剩即视为生成失败。
    leaves = _analysis_leaves(analysis)
    for index, stage in enumerate(content.stages, start=1):
        allowed = STAGE_FIELDS[index]
        kept = []
        for ref in stage.source_refs:
            if ref.locator not in allowed or ref.locator not in leaves:
                continue
            quote = ref.quote.strip()
            if not quote:
                if keep_missing and getattr(ref, "missing", False):
                    kept.append(ref)
                continue
            if any(quote in leaf for leaf in leaves[ref.locator]):
                ref.quote = quote
                kept.append(ref)
        if not kept:
            raise ValueError("阶段缺少可溯源的原文引用")
        stage.source_refs = kept


def hidden_secrets(content: GuideContent) -> list[str]:
    """整份导读的隐藏材料：全部阶段的参考答案与判分锚点（N01 统一边界）。"""
    secrets = []
    for stage in content.stages:
        checkpoint = stage.checkpoint
        secrets += [checkpoint.answer, checkpoint.anchors.correct_reasoning,
                    checkpoint.anchors.conclusion_only, checkpoint.anchors.misconception]
    return [text for text in secrets if text.strip()]


def _future_leaves(leaves: dict[str, list[str]], index: int) -> list[str]:
    return [leaf for field, field_leaves in leaves.items()
            if field not in STAGE_FIELDS[index] for leaf in field_leaves if leaf]


def check_public_bounds(content: GuideContent, analysis: dict) -> None:
    """公开文本内容边界（N01）：不回显任何阶段的答案/锚点，不提前出现未解锁阶段原文。"""
    leaves = _analysis_leaves(analysis)
    secrets = hidden_secrets(content)
    anchors = [stage.checkpoint.anchors.correct_reasoning for stage in content.stages] \
        + [stage.checkpoint.anchors.conclusion_only for stage in content.stages] \
        + [stage.checkpoint.anchors.misconception for stage in content.stages]
    for index, stage in enumerate(content.stages, start=1):
        checkpoint = stage.checkpoint
        public = [stage.goal, stage.analogy, checkpoint.question]
        public += [block.text for block in stage.content_blocks] + [ref.quote for ref in stage.source_refs]
        for secret in secrets:
            if any(_leak(secret, text, ECHO_MIN) for text in public):
                raise ValueError("公开文本回显了隐藏答案或判分锚点")
        for anchor in anchors:
            if _leak(anchor, checkpoint.explanation or "", ECHO_MIN):
                raise ValueError("解释文本回显了判分锚点")
        for leaf in _future_leaves(leaves, index):
            if any(_leak(leaf, text, SCOPE_MIN) for text in public):
                raise ValueError("公开文本提前泄露了未解锁阶段的原文")
            if _leak(leaf, checkpoint.explanation or "", SCOPE_MIN):
                raise ValueError("解释文本提前泄露了未解锁阶段的原文")


def sanitize_fallback(content: GuideContent, analysis: dict) -> GuideContent:
    """降级内容净化（N01）：与正常生成同一内容边界；违规公开文本改为安全提示、
    违规引用置 missing，保证降级输出可通过 check_public_bounds。"""
    leaves = _analysis_leaves(analysis)
    secrets = hidden_secrets(content)
    for index, stage in enumerate(content.stages, start=1):
        future = _future_leaves(leaves, index)

        def violates(text: str) -> bool:
            return any(_leak(secret, text, ECHO_MIN) for secret in secrets) \
                or any(_leak(leaf, text, SCOPE_MIN) for leaf in future)

        def safe(text: str) -> str:
            return SAFE_PLACEHOLDER if violates(text) else text

        stage.goal = safe(stage.goal)
        stage.analogy = safe(stage.analogy)
        stage.checkpoint.question = safe(stage.checkpoint.question)
        for block in stage.content_blocks:
            block.text = safe(block.text)
        for ref in stage.source_refs:
            if violates(ref.quote):
                ref.quote = ""
                ref.missing = True
    return content


def safe_public_text(text: str, checkpoint: dict) -> str:
    """判分反馈内容边界（N01）：不得回显参考答案或判分锚点原文，短值同短语规则。"""
    anchors = checkpoint.get("anchors") or {}
    hidden = [str(checkpoint.get("answer") or ""), str(anchors.get("correct_reasoning") or ""),
              str(anchors.get("conclusion_only") or ""), str(anchors.get("misconception") or "")]
    safe = (text or "").strip()[:1000]
    for secret in hidden:
        if _leak(secret, safe, ECHO_MIN):
            return SAFE_FEEDBACK
    return safe


def _finalize(content: GuideContent) -> GuideContent:
    for index, stage in enumerate(content.stages):
        stage.title = STAGE_TITLES[index]
    return content


def _condense(text: str, limit: int = 60) -> str:
    text = (text or "原文未说明").strip()
    return text if len(text) <= limit else text[:limit] + "…"


def _text_block(text: str) -> dict:
    text = (text or "").strip()
    if len(text) > MAX_BLOCK_TEXT:
        text = text[:MAX_BLOCK_TEXT] + "…（内容较长已截断，请对照原文）"
    return {"kind": "text", "text": text or "原文未说明。"}


def _first_leaf(leaves: dict[str, list[str]], stage: int) -> tuple[str, str]:
    for field in STAGE_FIELDS[stage]:
        for leaf in leaves[field]:
            if leaf:
                return field, leaf
    return STAGE_FIELDS[stage][0], ""


def _safe_refs(leaves: dict[str, list[str]], stage: int) -> list[dict]:
    locator, leaf = _first_leaf(leaves, stage)
    if not leaf:
        return [{"quote": "", "locator": locator, "missing": True}]
    return [{"quote": leaf[:MAX_REF_QUOTE], "locator": locator}]


def _join_items(analysis: dict, key: str, mapping=None) -> str:
    parts = ([mapping(item) for item in analysis.get(key) or [] if isinstance(item, dict)]
             if mapping is not None else [str(item) for item in analysis.get(key) or []])
    return "；".join(part.strip() for part in parts if part and part.strip())


def _math_block(formula: str) -> dict:
    if len(formula) > MAX_BLOCK_TEXT:
        formula = formula[:MAX_BLOCK_TEXT] + "…（公式较长已截断，请对照原文）"
    return {"kind": "math", "text": formula}


def _build_fallback(record) -> GuideContent:
    analysis = record.result
    leaves = _analysis_leaves(analysis)
    glossary = _join_items(analysis, "glossary",
                           lambda item: f'{item.get("term")}：{item.get("explanation")}')
    formulas = [str(item.get("formula") or "").strip()
                for item in analysis.get("key_formulas") or []
                if isinstance(item, dict) and str(item.get("formula") or "").strip()]

    def stage(goal: str, question: str, analogy: str, blocks: list[dict], index: int):
        locator, leaf = _first_leaf(leaves, index)
        answer = f"参考答案要点：{_condense(leaf, 60)}" if leaf else "参考答案：用自己的话概括本阶段要点。"
        return GuideStageContent.model_validate({
            "goal": goal,
            "content_blocks": blocks or [{"kind": "text", "text": "原文未说明。"}],
            "analogy": analogy,
            "checkpoint": {
                "question": question, "answer": answer,
                "explanation": "参考答案取自论文分析对应字段；判分时核对是否覆盖关键要点，不要求逐字相同。",
                "anchors": {
                    "correct_reasoning": f"完整推理要点：{_condense(leaf, 300)}",
                    "conclusion_only": f"结论要点：{_condense(leaf, 120)}",
                    "misconception": "把本阶段的要点与其他阶段的要点混淆了",
                },
            },
            "source_refs": _safe_refs(leaves, index),
        })

    # 20 条公式在 16 块预算内合并，超出给出明确截断提示（F04）。
    method_blocks = [_text_block(str(analysis.get("methods") or ""))]
    if glossary.strip():
        method_blocks.append(_text_block(glossary))
    if len(formulas) <= 14:
        method_blocks.extend(_math_block(formula) for formula in formulas)
    else:
        method_blocks.extend(_math_block(formula) for formula in formulas[:13])
        method_blocks.append({"kind": "text",
                              "text": f"另有 {len(formulas) - 13} 个公式未展示，请对照论文原文。"})

    specs = [
        ("问题：论文要解决什么", "理解论文要解决什么问题、为什么值得解决。",
         "请用自己的话说明这篇论文要解决什么问题。", "把研究问题想象成全文的“靶心”：方法围绕它设计，实验为它取证，结论回答它。",
         [_text_block(str(analysis.get("research_question") or ""))], 1),
        ("方法：作者怎么做", "理解作者的方法、关键术语与公式。",
         "请概括这篇论文的方法要点，并用一句话说明其思路。", "方法像做菜的流程：每一步用什么材料、怎么处理都写清楚，别人才复现得出。",
         method_blocks, 2),
        ("证据：实验凭什么支持", "理解数据来源、实验设置与报告的结果数值。",
         "实验与数据如何支持论文的结论？请说出至少一个原文报告的依据。", "证据像庭审中的证物：只有原文报告的实验与数值才能作为结论的依据。",
         [_text_block(str(analysis.get("data_and_experiments") or "")),
          _text_block(_join_items(analysis, "reproducibility"))], 3),
        ("结论：所以怎样", "理解主要结论及其边界（局限性）。",
         "这篇论文的主要结论是什么？它的适用范围有什么限制？", "结论像法官宣判：必须被前面的证据支持，超出证据的部分就是局限。",
         [_text_block(_join_items(analysis, "main_findings")),
          _text_block(_join_items(analysis, "limitations"))], 4),
    ]
    return _finalize(GuideContent(stages=[
        stage(goal, question, analogy, blocks, index)
        for _, goal, question, analogy, blocks, index in specs
    ]))


def _literal_fallback() -> GuideContent:
    stages = []
    for index in range(4):
        stages.append(GuideStageContent.model_validate({
            "goal": "本阶段内容暂不可用。",
            "content_blocks": [{"kind": "text",
                                "text": "论文分析内容暂时无法整理，请稍后重试生成，或直接阅读原文。"}],
            "analogy": "本阶段暂无可用的类比。",
            "checkpoint": {
                "question": "本阶段检查点暂不可用。", "answer": "参考答案：暂不可用。",
                "explanation": "判分依据暂不可用。",
                "anchors": {"correct_reasoning": "完整推理要点：暂不可用。", "conclusion_only": "结论要点：暂不可用。",
                            "misconception": "常见误解：暂不可用。"},
            },
            "source_refs": [{"quote": "", "locator": STAGE_FIELDS[index + 1][0], "missing": True}],
        }))
    return _finalize(GuideContent(stages=stages))


def fallback_content(record) -> GuideContent:
    """纯文本降级：不调用模型；净化后必须通过与正常生成相同的公开内容边界（N01）。"""
    try:
        content = _build_fallback(record)
    except Exception:
        logger.warning("paper_guide_fallback_broken analysis_id=%s", record.id, exc_info=True)
        return _literal_fallback()
    sanitize_fallback(content, record.result)
    try:
        _validate_refs(content, record.result, keep_missing=True)
    except ValueError:
        for index, stage in enumerate(content.stages, start=1):
            stage.source_refs = [{"quote": "", "locator": STAGE_FIELDS[index][0], "missing": True}]
    try:
        check_public_bounds(content, record.result)
    except ValueError:
        logger.warning("paper_guide_fallback_boundary analysis_id=%s", record.id)
        return _literal_fallback()
    return content
