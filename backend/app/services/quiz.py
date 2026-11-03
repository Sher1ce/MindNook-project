import json
from dataclasses import dataclass
from datetime import timedelta

from fastapi import HTTPException
from pydantic import BaseModel, TypeAdapter, ValidationError
from sqlalchemy import select

from ..llm import LLMError, get_llm
from ..models import ReviewItem, now
from ..schemas import GeneratedCard, GeneratedQuestion
from . import prompts


def generate_json(llm, prompt: str, payload: dict, hits, item_type):
    messages = [{"role": "system", "content": prompt},
                {"role": "user", "content": prompts.generation_message(payload, hits)}]
    for attempt in range(2):
        content = llm.chat(messages, json_mode=True, max_tokens=6000)
        try:
            items = TypeAdapter(list[item_type]).validate_json(content)
            if not items:
                raise ValueError("生成内容为空")
            sources = {}
            for hit in hits:
                sources.setdefault(hit.chunk.document_id, []).append(hit.chunk.text)
            for item in items:
                if not any(item.source_quote in text for text in sources.get(item.source_document_id, [])):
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


def grade_question(question, answer: str) -> Grade:
    if question.type != "short_answer":
        correct = normalize(answer) == normalize(question.answer)
        return Grade(correct, float(correct), question.explanation)
    if not answer.strip():
        return Grade(False, 0, "未填写答案")
    payload = {"stem": question.stem, "reference": question.answer,
               "source_quote": question.source_quote, "answer": answer}
    content = get_llm().chat([
        {"role": "system", "content": prompts.GRADE},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ], json_mode=True)
    try:
        result = ShortGrade.model_validate_json(content)
        credit = {"对": 1.0, "半对": 0.5, "错": 0.0}[result.verdict]
    except (ValidationError, KeyError) as exc:
        raise LLMError("模型判分格式不正确，请重试") from exc
    return Grade(credit == 1, credit, result.feedback)


def record_wrong(db, question):
    item = db.scalar(select(ReviewItem).where(
        ReviewItem.question_id == question.id, ReviewItem.user_id == question.user_id
    ))
    if item is None:
        item = ReviewItem(question_id=question.id, user_id=question.user_id,
                          document_id=question.source_document_id, wrong_count=1)
        db.add(item)
    else:
        item.wrong_count += 1
    item.interval_days = 1
    item.due_at = now() + timedelta(days=1)
    item.status = "learning"
    return item
