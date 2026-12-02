"""四六级写作出题、批改和统计，所有读写均限定当前用户。"""

import json
import math
import re

from fastapi import HTTPException
from sqlalchemy import func, select

from ...llm import LLMError, LLMNotConfigured, get_llm
from ...models.curation_models import active_chunk
from ...models import Chunk, Document, WritingSubmission, WritingTask
from ...schemas import WritingTaskIn
from ..platform import prompts
from ..materials.summarize import parse_object


DIMENSIONS = {
    "essay": (("内容", 5), ("组织", 3), ("语言", 7)),
    "translation": (("内容", 7), ("语言", 5), ("衔接", 3)),
    "sentence": (("内容", 7), ("语言", 8)),
}
BANDS = (
    (13, "优秀（13-15）", "切题、结构清晰、语言准确、句式丰富，仅个别小错"),
    (10, "良好（10-12）", "切题、结构完整、表达清楚，有少量语言错误"),
    (7, "一般（7-9）", "基本切题、结构尚可、错误较多但可读"),
    (4, "较差（4-6）", "偏题或凑字数、结构松散、错误多影响理解"),
    (1, "差（1-3）", "不切题、无法成篇或基本无法理解"),
    (0, "零分（0）", "无有效作答"),
)


def owned(db, model, identifier, user_id):
    item = db.scalar(select(model).where(model.id == identifier, model.user_id == user_id))
    if item is None:
        raise HTTPException(404, "未找到指定资源")
    return item


def _request(prompt, payload, normalize):
    llm = get_llm()
    messages = [{"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
    for attempt in range(2):
        content = None
        try:
            content = llm.chat(messages, json_mode=True, max_tokens=6000)
            return normalize(parse_object(content))
        except LLMNotConfigured:
            raise
        except (LLMError, ValueError, TypeError) as exc:
            if attempt == 1:
                raise HTTPException(502, "写作模型生成失败或返回格式不正确，请重试") from exc
            if isinstance(content, str):
                messages.append({"role": "assistant", "content": content})
            messages.append(prompts.retry_message())


def _text(value, default=""):
    return value if isinstance(value, str) else default


def _number(value, default=0):
    if value is None:
        return default
    if isinstance(value, bool):
        raise ValueError("分数必须是有限数值")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("分数必须是有限数值")
    return number


def normalize_report(data, task_type):
    """采用固定配分，忽略模型提供的 max，并以小分纠正相差超过0.6的总分。"""
    score = min(15, max(0, _number(data.get("score"))))
    raw = data.get("dimensions") or []
    if not isinstance(raw, list) or any(not isinstance(item, dict) for item in raw):
        raise ValueError("dimensions 必须是对象数组")
    # 有名称时按名称匹配，兼容乱序；未命名时按位置匹配。
    named = {item["name"]: item for item in raw if isinstance(item.get("name"), str)}
    dimensions = []
    for index, (name, maximum) in enumerate(DIMENSIONS[task_type]):
        item = named.get(name)
        if item is None:
            item = raw[index] if index < len(raw) and not raw[index].get("name") else {}
        value = _number(item.get("score"), score * maximum / 15)
        dimensions.append({"name": name, "score": round(min(maximum, max(0, value)), 3),
                           "max": maximum, "comment": _text(item.get("comment"))})
    total = round(sum(item["score"] for item in dimensions), 3)
    if data.get("score") is None or abs(total - score) > 0.6 + 1e-9:
        score = total
    score = round(score, 3)
    _, band, band_desc = next(row for row in BANDS if score >= row[0])

    def entries(key, fields, limit=None):
        values = data.get(key) or []
        if not isinstance(values, list):
            raise ValueError(f"{key} 必须是对象数组")
        return [{field: _text(item.get(field)) for field in fields}
                for item in values if isinstance(item, dict)][:limit]

    return {
        "score": score, "band": band,
        # 总分修正后重新计算档位及描述，避免沿用模型的矛盾档位。
        "band_desc": band_desc,
        "dimensions": dimensions, "overall": _text(data.get("overall"))[:150],
        "sentence_fixes": entries("sentence_fixes", ("original", "issue", "suggestion"), 8),
        "upgrades": entries("upgrades", ("original", "better", "note")),
        "reference": _text(data.get("reference")),
    }


def generate_task(db, user_id, type, level, topic=None, *, commit=True):
    def normalize(data):
        task = WritingTaskIn.model_validate({**data, "type": type, "level": level})
        if not task.prompt.strip():
            raise ValueError("题面不能为空")
        return {**task.model_dump(), "tips": _text(data.get("tips"))}

    result = _request(prompts.WRITING_TASK, {"type": type, "level": level, "topic": topic}, normalize)
    task = WritingTask(user_id=user_id, source="ai", **result)
    db.add(task)
    if commit:
        db.commit()
    else:
        db.flush()
    return task


def grade_submission(db, user_id, payload, *, commit=True):
    task_id = payload.get("task_id")
    if task_id:
        task = owned(db, WritingTask, task_id, user_id)
        context = {key: getattr(task, key) for key in ("type", "level", "prompt", "direction")}
    else:
        context = WritingTaskIn.model_validate(payload).model_dump()
    content = payload.get("content") or ""
    if payload.get("image_document_id"):
        document = owned(db, Document, payload["image_document_id"], user_id)
        if document.source_type != "image":
            raise HTTPException(400, "image_document_id 必须为图片资料")
        content = "\n".join(db.scalars(select(Chunk.text).where(active_chunk(), 
            Chunk.document_id == document.id, Chunk.user_id == user_id
        ).order_by(Chunk.ordinal)).all())
    content = content.strip()
    if len(content) < 20:
        raise HTTPException(422, "内容太短，至少 20 个字符")
    if len(content) > 8000:
        raise HTTPException(422, "内容太长，最多 8000 个字符")
    db.commit()
    report = _request(prompts.WRITING_GRADE, {**context, "content": content},
                      lambda data: normalize_report(data, context["type"]))
    submission = WritingSubmission(
        user_id=user_id, task_id=task_id or None, type=context["type"], level=context["level"],
        content=content,
        word_count=len(re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*|\d+(?:\.\d+)?|[\u4e00-\u9fff]", content)),
        score=report["score"], band=report["band"], report=report,
    )
    db.add(submission)
    db.flush()
    from ..wisdom.wisdom_observations import emit_domain_signal
    emit_domain_signal(
        db,
        user_id,
        origin_kind="writing",
        origin_key=f"writing:{submission.id}",
        focus_key=f"{context['type']}:{context['level']}",
        subject_name="英语",
        correct=submission.score >= 9.0,
        urgent_title=f"英语写作薄弱（{submission.score}分）：{report.get('overall', '')[:36]}",
        urgent_summary=f"band={report.get('band', '')}; words={submission.word_count}",
        detail_json={"score": submission.score, "band": submission.band},
    )
    if commit:
        db.commit()
    else:
        db.flush()
    return submission


def submission_summary(item, task_prompt=None):
    return {"id": item.id, "task_id": item.task_id, "task_prompt": task_prompt[:60] if task_prompt else None,
            "task_type": item.type, "level": item.level, "score": item.score,
            "band": item.band, "word_count": item.word_count, "created_at": item.created_at}


def submission_out(db, item):
    task = owned(db, WritingTask, item.task_id, item.user_id) if item.task_id else None
    return {**item.report, **submission_summary(item, task.prompt if task else None),
            "task": task, "content": item.content, "max_score": 15}


def stats(db, user_id):
    total, average = db.execute(select(func.count(WritingSubmission.id), func.avg(WritingSubmission.score))
                                .where(WritingSubmission.user_id == user_id)).one()
    counts = db.execute(select(WritingSubmission.type, func.count(WritingSubmission.id))
                        .where(WritingSubmission.user_id == user_id)
                        .group_by(WritingSubmission.type)).all()
    recent = db.scalars(select(WritingSubmission).where(WritingSubmission.user_id == user_id)
                        .order_by(WritingSubmission.created_at.desc(), WritingSubmission.id.desc())
                        .limit(10)).all()
    return {"total": total, "avg_score": round(average or 0, 2),
            "by_type": {**dict.fromkeys(DIMENSIONS, 0), **dict(counts)},
            "trend": [{"date": item.created_at.date().isoformat(), "score": item.score}
                      for item in reversed(recent)]}
