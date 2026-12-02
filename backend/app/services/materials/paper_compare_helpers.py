"""Evidence validation and field alignment for paper comparisons."""

import html
import json
import re
import unicodedata
from copy import deepcopy

from fastapi import HTTPException

from ...schemas.paper_compare_schemas import CompareCell


FIELDS = (
    ("research_question", "研究问题"), ("methods", "方法"), ("data", "数据"),
    ("metrics", "指标"), ("conclusions", "结论"), ("limitations", "局限"),
)


def _norm_quote(value: str) -> str:
    """证据比对归一化：全半角统一、忽略大小写与全部空白，保留文字本身。"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).lower()


def _plain_text(value):
    # Decode nested entities before checking references or escaping Markdown.
    value = unicodedata.normalize("NFKC", str(value))
    for _ in range(10):
        decoded = unicodedata.normalize("NFKC", html.unescape(value))
        if decoded == value:
            break
        value = decoded
    return value


def _check_refs(value):
    if re.search(r"\[\s*(?:p\s*)?\d+[^\]]*\]", _plain_text(value), re.IGNORECASE):
        raise ValueError("引用编号必须由服务端生成")


def _markdown_text(value, line_break=" "):
    value = html.escape(_plain_text(value), quote=False)
    value = re.sub(r"([\\`*_{}\[\]()#+.!|>~-])", r"\\\1", value)
    return line_break.join(value.splitlines())


def _numbers(value):
    return {_norm_quote(number) for number in re.findall(
        r"(?<![\w.])[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?(?:\s*%)?(?!\w)",
        _plain_text(value))}


def _evidence(evidence, source_map, allowed=None):
    for item in evidence:
        sources = source_map.get(item.ref_no, [])
        quote = _norm_quote(item.quote)
        # Match within one source of the cited paper. Never join chunks or use fuzzy similarity.
        matches = [source for source in sources if quote and quote in _norm_quote(source["text"])]
        if not matches:
            raise ValueError(f"原文证据或论文编号无效（P{item.ref_no}）：quote 必须逐段复制同一 source.text 的连续原文，不得拼接或改写")
        if allowed is not None and (item.ref_no, quote) not in allowed:
            raise ValueError("综述引用了字段之外的证据")
        # Locator is a hint. Persist an actual source location after the quote has been verified.
        source = next((source for source in matches if source["locator"] == item.locator), matches[0])
        item.locator = source["locator"]


def _validate_metric(field):
    context = field.metric_context
    if field.key != "metrics":
        if context:
            raise ValueError("非指标字段不得提供指标上下文")
        return
    if not _numbers(field.text).issubset(set().union(*(_numbers(item.quote) for item in field.evidence))):
        raise ValueError("指标数值缺乏对应原文证据")
    metric_quote = field.evidence[0].quote if field.evidence else None
    if context:
        if (context.unit not in {"%", "fraction", "count", "s", "ms", "seconds", "milliseconds", "秒", "毫秒", "次"}
                or context.direction not in {"higher", "lower", "higher is better", "lower is better", "越高越好", "越低越好"}):
            raise ValueError("指标单位或方向不受支持，无法验证的上下文应设为 null")
        if (field.status != "reported" or any(
                not any(_norm_quote(value) in _norm_quote(item.quote) for item in field.evidence)
                for value in context.model_dump(exclude={"value"}).values())):
            raise ValueError("指标上下文缺乏证据")
        if context.value is not None:
            measurement = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(context.metric)
                                     + r"\s*(?:[:=：]|is|was|of|为|是|达到)?\s*" + re.escape(context.value)
                                     + r"\s*" + re.escape(context.unit) + r"(?![A-Za-z0-9_])", re.IGNORECASE)
            matches = [item for item in field.evidence if measurement.search(_plain_text(item.quote))]
            if not matches or not measurement.search(_plain_text(field.text)):
                raise ValueError("指标值与单位必须由同一指标证据支持，并出现在指标文本中")
            metric_quote = matches[0].quote
            labels = {"dataset": "dataset|数据集", "split": "split|划分", "task": "task|任务",
                      "setting": "setting|实验设置", "direction": "direction|方向"}
            for key, label in labels.items():
                assertion = re.compile(r"(?<![A-Za-z0-9_])(?:" + label + r")\s*[:=：]?\s*"
                                       + re.escape(getattr(context, key)) + r"(?![A-Za-z0-9_])", re.IGNORECASE)
                if not any(assertion.search(_plain_text(item.quote)) for item in field.evidence):
                    raise ValueError(f"指标上下文 {key} 缺乏带角色标签的原文依据，无法核验时应设为 null")
    if metric_quote:
        # Extractive display covers spelled-out numbers, units and relations that
        # a numeric tokenizer cannot establish from free prose.
        field.text = "指标原文摘录：" + metric_quote


def _validate_fields(result, ref_no, sources):
    if [field.key for field in result.fields] != [key for key, _ in FIELDS]:
        raise ValueError("字段缺失或顺序不正确")
    for field in result.fields:
        if field.ref_no != ref_no or any(item.ref_no != ref_no for item in field.evidence):
            raise ValueError("字段引用编号不正确")
        _check_refs(field.text)
        _evidence(field.evidence, {ref_no: sources})
        _validate_metric(field)


def _validate_review(result, source_map, allowed):
    for section in ("differences", "consensus", "applicability"):
        for claim in getattr(result, section):
            refs = set(claim.ref_nos)
            if len(refs) != len(claim.ref_nos) or not refs.issubset(source_map):
                raise ValueError("综述引用编号无效")
            if section != "applicability" and len(refs) < 2:
                raise ValueError("差异和共识需要两篇以上论文")
            if section == "applicability" and claim.kind != "inferred":
                raise ValueError("适用场景必须标明推断")
            if {item.ref_no for item in claim.evidence} != refs:
                raise ValueError("综述证据未覆盖引用论文")
            _check_refs(claim.text)
            _evidence(claim.evidence, source_map, allowed)
            # Free prose cannot establish a cross-paper relation. Publish the verified
            # per-paper excerpts instead, independent of wording, symbols, kind or
            # model-declared reference count.
            claim.verification = "pending"
            claim.text = "综述结论待人工核实，请逐篇核对所附原文证据。"
            claim.kind = "inferred"


def _align(extracted):
    rows = []
    for index, (key, label) in enumerate(FIELDS):
        cells = [CompareCell.model_validate(item.fields[index].model_dump()).model_dump() for item in extracted]
        contexts = [{key: value for key, value in cell["metric_context"].items() if key != "value"}
                    for cell in cells if cell["status"] == "reported" and cell["metric_context"]
                    and cell["metric_context"].get("value") is not None]
        for cell in cells:
            cell["comparability"] = "unknown"
            cell["reason"] = "比较依据不足，需结合原文条件判断"
            if key == "metrics":
                cell["reason"] = "指标、数据集、划分、任务、单位、方向或实验设置不完整，无法直接比较"
                if len(contexts) == len(cells):
                    if all(context == contexts[0] for context in contexts):
                        cell["comparability"] = "comparable"
                        cell["reason"] = None
                    elif any(context != contexts[0] for context in contexts):
                        cell["comparability"] = "not_comparable"
                        cell["reason"] = "指标、数据集、划分、任务、单位、方向或实验设置不同，不可直接比较或排名"
        rows.append({"key": key, "label": label, "cells": cells})
    return rows


def _review_payload(rows):
    # Keep every field, including conclusions/limitations, within the synthesis budget.
    fields = []
    shortened = False
    for row in rows:
        for cell in row["cells"]:
            evidence = deepcopy(cell["evidence"][:1])
            shortened |= len(cell["text"]) > 260 or len(cell["evidence"]) > 1
            fields.append({"key": row["key"], "ref_no": cell["ref_no"], "text": cell["text"][:260],
                           "comparability": cell["comparability"], "reason": cell["reason"], "evidence": evidence})
    payload = {"fields": fields}
    if len(json.dumps(payload, ensure_ascii=False)) > 24000:
        raise HTTPException(422, "论文证据超出对比上下文预算，请缩小资料范围后重试")
    return payload, shortened
