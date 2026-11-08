import json
from dataclasses import dataclass
from datetime import timedelta

from fastapi import HTTPException
from pydantic import BaseModel, TypeAdapter, ValidationError
from sqlalchemy import case, select
from sqlalchemy.dialects.sqlite import insert

from ..llm import LLMError, get_llm
from ..models import ReviewItem, new_id, now
from ..schemas import GeneratedCard, GeneratedQuestion
from . import prompts
from .srs import review_date

SUBJECTIVE_TYPES = {"short_answer", "calculation"}

def parse_items(content: str) -> list:
    """模型开启 json_object 后会把数组包一层对象，这里两种形态都接受。"""
    import json as _json

    data = _json.loads(content)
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
    messages = [{"role": "system", "content": prompt},
                {"role": "user", "content": prompts.generation_message(payload, hits)}]
    for attempt in range(2):
        content = llm.chat(messages, json_mode=True, max_tokens=6000)
        try:
            items = TypeAdapter(list[item_type]).validate_python(parse_items(content))
            if not items:
                raise ValueError("生成内容为空")
            sources = {}
            for hit in hits:
                sources.setdefault(hit.chunk.document_id, []).append(hit.chunk.text)
            for item in items:
                if not any(quote_matches(item.source_quote, text)
                           for text in sources.get(item.source_document_id, [])):
                    raise ValueError("生成内容的原文引用不匹配")
                if isinstance(item, GeneratedQuestion) and item.type not in payload["types"]:
                    raise ValueError("生成题型不符合请求")
            return items[:payload["count"]]
        except (ValidationError, ValueError, TypeError):
            if attempt == 1:
                raise HTTPException(502, "模型返回的 JSON 格式或原文引用不正确，请重试")
            messages.extend([{"role": "assistant", "content": content}, prompts.retry_message()])


def generate_questions(payload: dict, hits):
    return generate_json(get_llm(), prompts.QUIZ, payload, hits, GeneratedQuestion)


def generate_cards(payload: dict, hits):
    return generate_json(get_llm(), prompts.CARDS, payload, hits, GeneratedCard)


@dataclass
class Grade:
    correct: bool
    credit: float
    explanation: str


class ShortGrade(BaseModel):
    verdict: str
    feedback: str


def normalize(answer: str) -> str:
    return "".join(answer.casefold().split())


def grade_question(question, answer: str, reference_answer: str | None = None) -> Grade:
    if question.type not in SUBJECTIVE_TYPES:
        correct = normalize(answer) == normalize(question.answer)
        return Grade(correct, float(correct), question.explanation)
    if not answer.strip():
        return Grade(False, 0, "未填写答案")
    payload = {"stem": question.stem,
               "reference": question.answer if reference_answer is None else reference_answer,
               "source_quote": question.source_quote if reference_answer is None else None,
               "answer": answer}
    content = get_llm().chat([
        {"role": "system", "content": prompts.GRADE + "\nsource_quote 为空时不得在反馈中引用编号。"},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ], json_mode=True)
    try:
        result = ShortGrade.model_validate_json(content)
        credit = {"对": 1.0, "半对": 0.5, "错": 0.0}[result.verdict]
    except (ValidationError, KeyError) as exc:
        raise LLMError("模型判分格式不正确，请重试") from exc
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


def record_wrong(db, question):
    record_wrongs(db, [question])
    return db.scalar(select(ReviewItem).where(
        ReviewItem.question_id == question.id, ReviewItem.user_id == question.user_id,
    ).execution_options(populate_existing=True))
