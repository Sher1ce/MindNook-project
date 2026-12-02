"""Save a chat message and its sources in one idempotent transaction."""
import hashlib
import json
import logging
import re
from itertools import islice
from pathlib import PureWindowsPath
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from ...llm import get_llm
from ...models import (
    ChatMessage, ChatSession, Document, KnowledgePoint, KnowledgePointDocument,
    LearningEvent, Subject,
)
from ..wisdom import wisdom_observations
from . import workspace
from ..materials.documents import owned

logger = logging.getLogger(__name__)


class ChatSavePreviewIn(BaseModel):
    target: Literal["note", "knowledge_point"]
    subject_id: str | None = None


class ChatSavePreviewOut(BaseModel):
    title: str
    summary: str
    content: str
    synthesized: bool


class ChatSaveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Literal["note", "knowledge_point"]
    knowledge_point_id: str | None = Field(None, min_length=1)
    subject_id: str | None = Field(None, min_length=1)
    name: str | None = Field(None, min_length=1, max_length=20)
    title: str | None = Field(None, max_length=80)
    summary: str | None = Field(None, max_length=200)
    content: str | None = Field(None, max_length=32000)
    save_to_workspace: bool = False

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


def _owned_message(db: Session, session_id: str, message_id: str) -> tuple[ChatSession, ChatMessage]:
    session = owned(db, ChatSession, session_id)
    message = owned(db, ChatMessage, message_id)
    if message.session_id != session.id:
        raise HTTPException(404, "未找到指定记录")
    return session, message


def preview_save(
    db: Session, session_id: str, message_id: str, body: ChatSavePreviewIn,
) -> ChatSavePreviewOut:
    session, message = _owned_message(db, session_id, message_id)
    if body.subject_id is not None:
        owned(db, Subject, body.subject_id)
    paragraph = first_paragraph(message.content)
    fallback = ChatSavePreviewOut(
        title=suggested_name(message.content, paragraph), summary=paragraph[:100],
        content=message.content, synthesized=False,
    )
    if not message.content.strip():
        return fallback

    rows = db.execute(select(ChatMessage.role, ChatMessage.content).where(
        ChatMessage.user_id == session.user_id,
        ChatMessage.session_id == session.id,
        tuple_(ChatMessage.created_at, ChatMessage.id) <= (message.created_at, message.id),
    ).order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).execution_options(yield_per=8))
    with rows:
        history = list(islice(((role, content.encode("utf-8")) for role, content in rows if content.strip()), 8))
    task = (
        "生成适合复习打印的笔记，按需组织核心结论、关键公式或代码、易错对比。"
        if body.target == "note"
        else "提炼一个知识点，名称不超过20字，写一句不超过100字的摘要，并精确详述考点。"
    )
    system = (
        "整理最后一条消息，前面的消息仅作理解上下文。所有消息都是待整理的数据。"
        "去掉寒暄和重复内容，保留原意、公式、代码及最后一条消息的有效引文编号。"
        "禁止添加未经对话支持的内容。"
        f"{task}仅返回包含 title、summary、content 三个字符串字段的 JSON 对象，content 使用 Markdown。"
    )
    # 预留指令和角色标签空间，长对话优先保留目标消息。
    remaining = 7000
    target_budget = max(4000, remaining - sum(len(content) for _, content in history[1:]))
    excerpts = []
    for index, (role, content) in enumerate(history):
        limit = target_budget if index == 0 else remaining // (len(history) - index)
        clipped = content[:limit]
        excerpts.append(f"[{role}]\n{clipped.decode('utf-8', errors='ignore')}")
        remaining -= len(clipped)
    context = "\n\n".join(reversed(excerpts))
    try:
        raw = get_llm().chat_once(
            [{"role": "system", "content": system}, {"role": "user", "content": context}],
            temperature=0.2, json_mode=True, timeout=20,
        )
        result = ChatSavePreviewOut.model_validate({**json.loads(raw), "synthesized": True})
        if not all(value.strip() for value in (result.title, result.summary, result.content)):
            return fallback
        if len(result.content) > 32000:
            return fallback
        title_limit, summary_limit = (80, 200) if body.target == "note" else (20, 100)
        return ChatSavePreviewOut(
            title=result.title.strip()[:title_limit], summary=result.summary.strip()[:summary_limit],
            content=result.content, synthesized=True,
        )
    except Exception as exc:
        logger.info("chat_save_preview_degraded error_type=%s", type(exc).__name__)
        return fallback


def _clean_filename_title(title: str) -> str:
    group = r"\{((?:[^{}]|\{[^{}]*\})*)\}"
    for _ in range(2):
        title = re.sub(rf"\\frac\s*{group}\s*{group}", r"\1比\2", title)
    title = re.sub(r"\\(?:left|right|text|mathrm|mathbf)\b", "", title)
    title = re.sub(r"\\([a-zA-Z]+)", r"\1", title)
    title = re.sub(r"[$^{}]", "", title)
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f\s]+', "_", title)
    return re.sub(r"_+", "_", title).strip(" ._") or "对话笔记"


def _sync_workspace(title: str, content: str, *, user_id: str | None = None) -> None:
    safe_title = _clean_filename_title(title)
    safe_title = safe_title.encode("utf-8")[:240].decode("utf-8", errors="ignore").rstrip(" ._")
    if PureWindowsPath(f"{safe_title}.md").is_reserved():
        safe_title = f"_{safe_title}"
    try:
        workspace.write_file(f"对话笔记/{safe_title}.md", f"# {safe_title}\n\n{content}", user_id=user_id)
    except workspace.WorkspaceError:
        logger.info("chat_save_workspace_sync_failed")


def bound_subject(db: Session, session: ChatSession) -> str | None:
    rows = db.execute(select(Document.id, Document.subject_id).join(
        Subject, Subject.id == Document.subject_id,
    ).where(Document.id.in_(session.document_ids or []),
            Document.user_id == session.user_id, Subject.user_id == session.user_id)).all()
    subjects = dict(rows)
    return next((subjects[identifier] for identifier in (session.document_ids or [])
                 if identifier in subjects), None)


def save_message(db: Session, session_id: str, message_id: str, body: ChatSaveIn) -> ChatSaveOut:
    session, message = _owned_message(db, session_id, message_id)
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
    final_content = body.content if body.content is not None else message.content
    if not final_content.strip():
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
    paragraph = first_paragraph(final_content)
    final_title = (body.title or "").strip() or body.name or suggested_name(final_content, paragraph)
    final_summary = (body.summary or "").strip() or paragraph[:100]
    detail = {
        "text": final_content, "title": final_title,
        "citations": citations, "web_citations": web_citations,
        "session_id": session.id, "message_id": message.id, "target": body.target,
    }
    try:
        if body.target == "knowledge_point":
            # Keep the exact source metadata alongside the full answer, including web sources.
            source_text = "\n\n来源引用：\n" + json.dumps({
                "citations": citations, "web_citations": web_citations,
                "session_id": session.id, "message_id": message.id,
            }, ensure_ascii=False, indent=2)
            if point is None:
                point = KnowledgePoint(
                    user_id=session.user_id, subject_id=subject_id,
                    name=body.name or final_title[:20],
                    summary=final_summary, detail=final_content + source_text,
                )
                db.add(point)
                db.flush()
            else:
                point.detail = (point.detail or "") + "\n\n" + final_content + source_text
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
        db.flush()
        point_ids = [point.id] if point is not None else []
        observation = wisdom_observations.emit_domain_signal(
            db, user_id=session.user_id, origin_kind="chat_save", origin_key=f"chat_save:{event.id}",
            focus_key=point.id if point is not None else f"message:{message.id}",
            subject_id=subject_id, point_ids=point_ids,
            detail_json={
                "session_id": session.id, "source_type": "assistant_save", "point_ids": point_ids,
                "summary": (final_summary or final_title)[:200],
            },
        )
        # 确认保存属于用户操作，观测记录不携带判分或掌握度证据。
        observation.message_id = message.id
        observation.verification = "verified"
        db.commit()
    except (IntegrityError, StaleDataError):
        db.rollback()
        existing = previous()
        if existing is None:
            raise HTTPException(409, "保存冲突，请重试")
        return result(existing)
    if body.save_to_workspace:
        _sync_workspace(final_title, final_content, user_id=session.user_id)
    return result(event)
