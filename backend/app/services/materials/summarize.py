import json

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select

from ...llm import LLMError, LLMNotConfigured, get_llm
from ...models.curation_models import active_chunk
from ...models import Chunk, Document
from ..platform import prompts
from ..knowledge.knowledge import normalized_name, upsert_points


class ExtractedPoint(BaseModel):
    name: str = Field(min_length=1, max_length=20)
    summary: str = Field(max_length=60)
    detail: str = Field(min_length=1)
    importance: int = Field(ge=1, le=5)

    @field_validator("name")
    @classmethod
    def valid_name(cls, value):
        if not normalized_name(value):
            raise ValueError("知识点名称无效")
        return value.strip()


class GeneratedSummary(BaseModel):
    summary: str = Field(min_length=1, max_length=200)
    knowledge_points: list[ExtractedPoint] = Field(min_length=5, max_length=15)


def parse_object(content: str) -> dict:
    """兼容 JSON 对象、单元素对象数组和常见对象包装。"""
    data = json.loads(content)
    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict):
        data = data[0]
    if isinstance(data, dict):
        for key in ("data", "result"):
            if isinstance(data.get(key), dict):
                return data[key]
        return data
    raise ValueError("生成内容不是 JSON 对象")


def parse_summary(content: str) -> dict:
    data = json.loads(content)
    # 部分模型直接返回知识点数组，摘要取其概述，仍验证完整知识点结构。
    if isinstance(data, list) and data and all(isinstance(item, dict) and "name" in item for item in data):
        return {"summary": "；".join(str(item.get("summary", "")) for item in data)[:200],
                "knowledge_points": data}
    return parse_object(content)


def generate_object(prompt, payload, model, parser=parse_object):
    llm = get_llm()
    messages = [{"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
    for attempt in range(2):
        content = None
        try:
            content = llm.chat(messages, json_mode=True, max_tokens=6000)
            return model.model_validate(parser(content))
        except LLMNotConfigured:
            raise
        except (LLMError, ValidationError, ValueError, TypeError) as exc:
            if attempt == 1:
                raise HTTPException(502, "模型生成失败或返回格式不正确，请重试") from exc
            if isinstance(content, str):
                messages.append({"role": "assistant", "content": content})
            messages.append(prompts.retry_message())


def summarize_document(db, document):
    identifier = document.id
    try:
        chunks = db.scalars(select(Chunk).where(active_chunk(), 
            Chunk.document_id == document.id, Chunk.user_id == document.user_id
        ).order_by(Chunk.ordinal).limit(8)).all()
        if not chunks:
            raise HTTPException(502, "资料没有可用于摘要的片段")
        result = generate_object(prompts.SUMMARY, {
            "title": document.title,
            "sources": [{"index": index, "document_id": document.id,
                         "text": chunk.text, "locator": chunk.locator}
                        for index, chunk in enumerate(chunks, 1)],
        }, GeneratedSummary, parse_summary)
        points = upsert_points(db, document.user_id, document.subject_id, document.id,
                               [item.model_dump() for item in result.knowledge_points])
        document.summary = result.summary
        document.summary_status = "ready"
        from .chapters import ensure_chapters_from_document
        ensure_chapters_from_document(db, document)
        db.commit()
        return document.summary, points
    except Exception:
        db.rollback()
        # 状态单独持久化，get_db 的错误回滚不能吞掉失败标记。
        failed = db.get(Document, identifier)
        failed.summary_status = "failed"
        db.commit()
        raise
