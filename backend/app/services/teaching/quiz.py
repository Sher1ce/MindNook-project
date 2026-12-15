import json
import logging
import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, TypeAdapter, field_validator
from sqlalchemy import case
from sqlalchemy.dialects.sqlite import insert

from ...config import get_settings
from ...llm import LLMError, get_llm
from ...models import ReviewItem, new_id, now
from ...schemas import GeneratedCard, GeneratedQuestion
from . import orchestrator
from ..platform import prompts
from .orchestrator_isolation import whitelist
from .teaching_parsing import FALSE_VALUES, TRUE_VALUES
from ..review.srs import review_date

logger = logging.getLogger(__name__)

SUBJECTIVE_TYPES = {"short_answer", "calculation"}


def _decode_model_json(content: str):
    if not isinstance(content, str):
        raise TypeError("模型响应必须是字符串")
    content = content.strip()
    if content.startswith(("```json\n", "```\n")) and content.endswith("```"):
        content = content.split("\n", 1)[1][:-3]
    return json.loads(content)


def parse_items(content: str) -> list:
    """模型开启 json_object 后会把数组包一层对象，这里两种形态都接受。"""
    data = _decode_model_json(content)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("items", "questions", "cards", "data", "result"):
            if isinstance(data.get(key), list):
                return data[key]
        for value in data.values():
            if isinstance(value, list):
                return value
    raise ValueError("生成内容不是数组")


def quote_matches(quote: str, text: str) -> bool:
    """原文引用允许空白/换行差异，逐字比对前先归一化。"""
    import re as _re

    def norm(s: str) -> str:
        return _re.sub(r"\s+", "", s or "")

    q, t = norm(quote), norm(text)
    if not q:
        return False
    if q in t:
        return True
    # 允许模型少量改写：取前 24 字做定位，再比 80% 字符覆盖率
    probe = q[:24]
    idx = t.find(probe)
    if idx < 0:
        return False
    window = t[idx: idx + len(q) + 20]
    return sum(1 for ch in q if ch in window) / len(q) >= 0.8


def generate_json(llm, prompt: str, payload: dict, hits, item_type):
    hits = list(hits)
    sources = _source_texts(hits)
    adapter = TypeAdapter(list[item_type])
    messages = [{"role": "system", "content": prompt},
                {"role": "user", "content": prompts.generation_message(payload, hits, verbatim=True)}]
    chat = getattr(llm, "chat_once", None) or llm.chat
    for attempt in range(2):
        content = chat(messages, json_mode=True, max_tokens=6000)
        try:
            return _validate_items(adapter, parse_items(content), sources, payload)
        except (ValueError, TypeError) as exc:
            logger.warning("quiz_generation_failed attempt=%s error=%s", attempt + 1, type(exc).__name__)
            if attempt == 1:
                raise HTTPException(502, "模型返回的 JSON 格式或原文引用不正确，请重试") from exc
            messages = [*messages, prompts.retry_message()]


def _source_texts(hits):
    sources = {}
    for hit in hits:
        sources.setdefault(hit.chunk.document_id, []).append(hit.chunk.text)
    return sources


def _normalize_item_fields(raw):
    if not isinstance(raw, dict):
        return raw
    item = dict(raw)
    for field in ("type", "source_document_id"):
        if isinstance(item.get(field), str):
            item[field] = item[field].strip()
    # JSON booleans are an unambiguous representation of a true/false answer.
    if item.get("type") == "true_false" and isinstance(item.get("answer"), bool):
        item["answer"] = str(item["answer"]).lower()
    return item


def _validate_items(adapter, raw_items, sources, payload):
    items = adapter.validate_python([_normalize_item_fields(item) for item in raw_items])
    if not items:
        raise ValueError("生成内容为空")
    for item in items:
        if not any(quote_matches(item.source_quote, text) for text in sources.get(item.source_document_id, [])):
            raise ValueError("生成内容的原文引用不匹配")
        if isinstance(item, GeneratedQuestion) and item.type not in payload["types"]:
            raise ValueError("生成题型不符合请求")
    return items[:payload["count"]]


def generate_questions(payload: dict, hits):
    if not get_settings().orchestrator_enabled:
        return generate_json(get_llm(), prompts.QUIZ, payload, hits, GeneratedQuestion)
    # Materialize ORM-backed hits before bounded worker calls. The validator is
    # pure and checks the same schema, source ownership and requested types as
    # the legacy generator; neither path writes questions here.
    hits = list(hits)
    sources = _source_texts(hits)
    adapter = TypeAdapter(list[GeneratedQuestion])

    def validate(candidate):
        items = _validate_items(adapter, parse_items(json.dumps(candidate, ensure_ascii=False)), sources, payload)
        return [item.model_dump(mode="json") for item in items]

    safe_payload = whitelist(payload)
    original = safe_payload.get("original_question")
    if isinstance(original, dict):
        # Variant feedback may quote a student's submission. Retain only the
        # original reference fields, never attempt-derived grading feedback.
        original.pop("explanation", None)
    messages = [{"role": "system", "content": prompts.QUIZ},
                {"role": "user", "content": prompts.generation_message(safe_payload, hits, verbatim=True)}]
    try:
        result = orchestrator.run_question_pipeline(
            messages, get_llm(), validate,
            name="variants" if payload.get("variant_instruction") else "quiz",
        )
    except orchestrator.PipelineError as exc:
        raise HTTPException(502, "模型出题或审核失败，未保存，请重试") from exc
    return adapter.validate_python(result.value)


def generate_cards(payload: dict, hits):
    return generate_json(get_llm(), prompts.CARDS, payload, hits, GeneratedCard)


@dataclass
class Grade:
    correct: bool
    credit: float
    explanation: str


class ShortGrade(BaseModel):
    verdict: Literal["对", "半对", "错"]
    feedback: str

    @field_validator("verdict", "feedback", mode="before")
    @classmethod
    def strip_text(cls, value):
        if isinstance(value, str) and value.strip():
            return value.strip()
        raise ValueError("判分字段必须是非空字符串")


def normalize(answer: str) -> str:
    return "".join(answer.casefold().split())


def objective_key(kind: str, answer: str) -> str:
    # Only exact aliases count. Free text may contain both verdicts.
    if kind == "true_false":
        token = answer.strip().casefold()
        if token in TRUE_VALUES:
            return "true"
        if token in FALSE_VALUES:
            return "false"
        return token
    return normalize(answer)


KEYWORD_PUNCTUATION = re.compile(r"[\s，。、；：！？,.;:!?()（）\[\]【】“”‘’\"'…—\-/]+")


def compact(text: str) -> str:
    """简答判分用的紧凑形式：去掉空白与标点，只比内容。"""
    return KEYWORD_PUNCTUATION.sub("", (text or "").casefold())


def _segments(text: str) -> list[str]:
    parts = [part for part in KEYWORD_PUNCTUATION.split((text or "").casefold()) if len(part) >= 2]
    return list(dict.fromkeys(parts))


def _bigrams(text: str) -> set[str]:
    if len(text) <= 1:
        return {text} if text else set()
    return {text[index:index + 2] for index in range(len(text) - 1)}


def _dice(left: str, right: str) -> float:
    left_grams, right_grams = _bigrams(left), _bigrams(right)
    if not left_grams or not right_grams:
        return 0.0
    return 2 * len(left_grams & right_grams) / (len(left_grams) + len(right_grams))


def _phrase_hit(phrase: str, answer: str) -> bool:
    if phrase in answer:
        return True
    # 允许学生换说法：短语里 75% 的字出现在答案中即视为命中该要点。
    return len(phrase) >= 3 and sum(1 for char in phrase if char in answer) / len(phrase) >= 0.75


def keyword_grade(question, answer: str) -> Grade:
    """简答判分：先做字符串匹配，再按参考答案的关键短语覆盖率给对/半对/错。"""
    reference = str(getattr(question, "answer", "") or "").strip()
    if not (answer or "").strip():
        return Grade(False, 0, "未填写答案")
    if not reference:
        return Grade(False, 0, "题目缺少参考答案")
    normalized_answer, normalized_reference = compact(answer), compact(reference)
    if normalized_answer == normalized_reference or normalized_reference in normalized_answer:
        return Grade(True, 1.0, "答案与参考答案要点一致")
    segments = _segments(reference)
    hits = [segment for segment in segments if _phrase_hit(segment, normalized_answer)]
    coverage = len(hits) / len(segments) if segments else 0.0
    similarity = _dice(normalized_answer, normalized_reference)
    if coverage >= 0.75 or similarity >= 0.78:
        return Grade(True, 1.0, "答案覆盖了参考答案的主要要点")
    if coverage >= 0.4 or similarity >= 0.45:
        return Grade(False, 0.5,
                     f"要点命中 {len(hits)}/{len(segments)}，还缺关键结论" if segments
                     else "答案与参考答案部分接近")
    return Grade(False, 0.0,
                 f"要点命中 {len(hits)}/{len(segments)}" if segments
                 else "答案与参考答案要点不一致")


def grade_question(question, answer: str, reference_answer: str | None = None,
                   *, keyword_only: bool = False) -> Grade:
    if keyword_only and question.type in SUBJECTIVE_TYPES:
        return keyword_grade(question, answer)
    if question.type not in SUBJECTIVE_TYPES:
        key = objective_key(question.type, answer)
        correct = bool(key) and key == objective_key(question.type, question.answer)
        return Grade(correct, float(correct), question.explanation)
    if not answer.strip():
        return Grade(False, 0, "未填写答案")
    payload = {"stem": question.stem,
               "reference": question.answer if reference_answer is None else reference_answer,
               "source_quote": question.source_quote if reference_answer is None else None,
               "answer": answer}
    llm = get_llm()
    chat = getattr(llm, "chat_once", None) or llm.chat
    content = chat([
        {"role": "system", "content": prompts.GRADE + (
            "\nverdict 必须是对、半对、错之一，feedback 为简短非空字符串。source_quote 为空时不得引用编号。"
        )},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ], json_mode=True)
    try:
        result = ShortGrade.model_validate(_decode_model_json(content))
    except (ValueError, TypeError) as exc:
        logger.warning("quiz_grade_format_invalid question_id=%s error=%s",
                       getattr(question, "id", None), type(exc).__name__)
        raise LLMError("模型判分格式不正确，请重试") from exc
    credit = {"对": 1.0, "半对": 0.5, "错": 0.0}[result.verdict]
    return Grade(credit == 1, credit, result.feedback)


def record_wrongs(db, questions):
    if not questions:
        return
    timestamp = now()
    reviewed = ReviewItem.last_review_date == review_date(timestamp)
    capped = reviewed & (ReviewItem.reviews_today >= 2)
    statement = insert(ReviewItem).values([{
        "id": new_id(), "question_id": question.id, "user_id": question.user_id,
        "document_id": question.source_document_id, "wrong_count": 1,
        "interval_days": 0, "ease": 2.5, "due_at": timestamp - timedelta(minutes=1),
        "status": "learning", "version": 1, "created_at": timestamp,
    } for question in questions])
    db.execute(statement.on_conflict_do_update(
        index_elements=[ReviewItem.question_id],
        set_={"wrong_count": ReviewItem.wrong_count + 1, "version": ReviewItem.version + 1,
              "interval_days": case((capped, 1), (reviewed, 10 / 1440), else_=0),
              "due_at": case((capped, timestamp + timedelta(days=1)),
                             (reviewed, timestamp + timedelta(minutes=10)),
                             else_=timestamp - timedelta(minutes=1)), "status": "learning",
              "consecutive_correct": 0},
        where=ReviewItem.user_id == statement.excluded.user_id,
    ))
