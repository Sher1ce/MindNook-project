"""Save a chat message and its sources in one idempotent transaction."""
import hashlib
import json
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from ..models import (
    ChatMessage, ChatSession, Document, KnowledgePoint, KnowledgePointDocument,
    LearningEvent, Subject,
)
from .documents import owned


class ChatSaveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Literal["note", "knowledge_point"]
    knowledge_point_id: str | None = Field(None, min_length=1)
    subject_id: str | None = Field(None, min_length=1)
    name: str | None = Field(None, min_length=1, max_length=20)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value):
        if value is not None and not value.strip():
            raise ValueError("知识点名称不能为空")
        return value.strip() if value is not None else None


class ChatSaveOut(BaseModel):
    event_id: str
    knowledge_point_id: str | None = None


def save_key(user_id: str, message_id: str, target: str) -> str:
    digest = hashlib.sha256(json.dumps([user_id, message_id, target]).encode()).hexdigest()
    return f"chat-save:{digest}"


def first_paragraph(text: str) -> str:
    text = re.sub(r"^\s*#{1,6}\s+.*$", "", text, flags=re.M)
    paragraph = next((part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()), "")
    paragraph = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", paragraph)
    paragraph = re.sub(r"\[(?:W)?\d+\]|[*`>#]", "", paragraph)
    return re.sub(r"\s+", " ", paragraph).strip()


def suggested_name(text: str, paragraph: str) -> str:
    heading = re.search(r"^\s*#{1,6}\s+(.+?)\s*#*\s*$", text, flags=re.M)
    definition = re.match(r"^(.{2,20}?)(?:是指|是|指的是|指|表示)", paragraph)
    title = heading[1] if heading else definition[1] if definition else paragraph
    return re.sub(r"[*`]|\[(?:W)?\d+\]", "", title).strip()[:20] or "对话知识点"


def bound_subject(db: Session, session: ChatSession) -> str | None:
    rows = db.execute(select(Document.id, Document.subject_id).join(
        Subject, Subject.id == Document.subject_id,
    ).where(Document.id.in_(session.document_ids or []),
            Document.user_id == session.user_id, Subject.user_id == session.user_id)).all()
    subjects = dict(rows)
    return next((subjects[identifier] for identifier in (session.document_ids or [])
                 if identifier in subjects), None)


def save_message(db: Session, session_id: str, message_id: str, body: ChatSaveIn) -> ChatSaveOut:
    session = owned(db, ChatSession, session_id)
    message = owned(db, ChatMessage, message_id)
    if message.session_id != session.id:
        raise HTTPException(404, "未找到指定记录")
    key = save_key(session.user_id, message.id, body.target)

    def previous():
        return db.scalar(select(LearningEvent).where(
            LearningEvent.user_id == session.user_id, LearningEvent.idempotency_key == key,
        ))

    def result(event):
        return ChatSaveOut(event_id=event.id, knowledge_point_id=event.knowledge_point_id)

    existing = previous()
    if existing is not None:
        return result(existing)
    if not message.content.strip():
        raise HTTPException(422, "消息内容为空，无法保存")
    subject_id = body.subject_id or bound_subject(db, session)
    if subject_id:
        owned(db, Subject, subject_id)
    point = owned(db, KnowledgePoint, body.knowledge_point_id) if body.knowledge_point_id else None
    if point is not None:
        if subject_id and point.subject_id != subject_id:
            raise HTTPException(422, "知识点不属于所选学科")
        subject_id = point.subject_id
    if body.target == "knowledge_point" and not subject_id:
        raise HTTPException(422, "请选择学科（subject_id）")
    citations = list(message.citations or [])
    web_citations = list(message.web_citations or [])
    detail = {
        "text": message.content, "citations": citations, "web_citations": web_citations,
        "session_id": session.id, "message_id": message.id, "target": body.target,
    }
    try:
        if body.target == "knowledge_point":
            # Keep the exact source metadata alongside the full answer, including web sources.
            source_text = "\n\n来源引用：\n" + json.dumps({
                "citations": citations, "web_citations": web_citations,
                "session_id": session.id, "message_id": message.id,
            }, ensure_ascii=False, indent=2)
            paragraph = first_paragraph(message.content)
            if point is None:
                point = KnowledgePoint(
                    user_id=session.user_id, subject_id=subject_id,
                    name=body.name or suggested_name(message.content, paragraph),
                    summary=paragraph[:100], detail=message.content + source_text,
                )
                db.add(point)
                db.flush()
            else:
                point.detail = (point.detail or "") + "\n\n" + message.content + source_text
            linked = set(db.scalars(select(KnowledgePointDocument.document_id).where(
                KnowledgePointDocument.knowledge_point_id == point.id,
            )))
            source_ids = {source.get("document_id") for source in citations if isinstance(source, dict)}
            documents = db.scalars(select(Document).where(
                Document.id.in_(source_ids - linked), Document.user_id == session.user_id,
            ))
            for document in documents:
                db.add(KnowledgePointDocument(knowledge_point_id=point.id, document_id=document.id))
        event = LearningEvent(
            user_id=session.user_id, subject_id=subject_id, kind="note", detail=detail,
            knowledge_point_id=point.id if point is not None else None, idempotency_key=key,
        )
        db.add(event)
        db.commit()
    except (IntegrityError, StaleDataError):
        db.rollback()
        existing = previous()
        if existing is None:
            raise HTTPException(409, "保存冲突，请重试")
        return result(existing)
    return result(event)
