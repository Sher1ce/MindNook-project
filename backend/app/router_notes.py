"""User-scoped archive of saved notes and confirmed knowledge drafts."""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import and_, delete, exists, func, literal, or_, select, union_all
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import ChatSession, KnowledgeDraft, KnowledgePoint, LearningEvent, Subject
from .services.chat_save import first_paragraph

router = APIRouter(prefix="/notes", tags=["学习档案"])


class ArchiveItem(BaseModel):
    id: str
    event_id: str | None
    type: Literal["note", "knowledge_point"]
    title: str
    summary: str
    text: str
    subject_id: str | None
    subject_name: str | None
    created_at: datetime
    source: str
    session_id: str | None
    session_title: str | None
    knowledge_point_id: str | None


class ArchivePage(BaseModel):
    items: list[ArchiveItem]
    total: int
    limit: int
    offset: int
    has_more: bool


@router.get("/archive", response_model=ArchivePage)
def list_archive(subject_id: str | None = None, q: str = Query("", max_length=500),
                 type: Literal["note", "knowledge_point"] | None = None,
                 limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0),
                 db: Session = Depends(get_db)):
    user_id = get_settings().default_user_id
    note_text = func.coalesce(LearningEvent.detail["text"].as_string(), "")
    note_title = func.coalesce(func.nullif(LearningEvent.detail["title"].as_string(), ""),
                               func.nullif(ChatSession.title, ""), note_text)
    notes = select(
        LearningEvent.id.label("id"), LearningEvent.id.label("event_id"),
        literal("note").label("type"), note_title.label("title"),
        note_text.label("summary"), note_text.label("text"),
        Subject.id.label("subject_id"), Subject.name.label("subject_name"),
        LearningEvent.created_at.label("created_at"),
        ChatSession.id.label("session_id"), ChatSession.title.label("session_title"),
        literal(None).label("knowledge_point_id"),
    ).select_from(LearningEvent).outerjoin(Subject, and_(
        Subject.id == LearningEvent.subject_id, Subject.user_id == user_id,
    )).outerjoin(ChatSession, and_(
        ChatSession.id == LearningEvent.detail["session_id"].as_string(),
        ChatSession.user_id == user_id,
    )).where(LearningEvent.user_id == user_id, LearningEvent.kind == "note")
    points = select(
        KnowledgePoint.id.label("id"), literal(None).label("event_id"),
        literal("knowledge_point").label("type"), KnowledgePoint.name.label("title"),
        KnowledgePoint.summary.label("summary"), KnowledgePoint.detail.label("text"),
        Subject.id.label("subject_id"), Subject.name.label("subject_name"),
        KnowledgePoint.created_at.label("created_at"),
        literal(None).label("session_id"), literal(None).label("session_title"),
        KnowledgePoint.id.label("knowledge_point_id"),
    ).select_from(KnowledgePoint).outerjoin(Subject, and_(
        Subject.id == KnowledgePoint.subject_id, Subject.user_id == user_id,
    )).where(KnowledgePoint.user_id == user_id, exists(select(KnowledgeDraft.id).where(
        KnowledgeDraft.knowledge_point_id == KnowledgePoint.id,
        KnowledgeDraft.user_id == user_id, KnowledgeDraft.status == "confirmed",
    )))
    archive = union_all(notes, points).subquery()
    query = select(archive)
    if subject_id:
        query = query.where(archive.c.subject_id == subject_id)
    if type:
        query = query.where(archive.c.type == type)
    if keyword := q.strip().casefold():
        # contains(autoescape=True) treats %, _ and / as literal search characters.
        query = query.where(or_(*(func.casefold(archive.c[field]).contains(keyword, autoescape=True)
                                 for field in ("title", "summary", "text", "session_title"))))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.execute(query.order_by(archive.c.created_at.desc(), archive.c.type, archive.c.id.desc())
                      .offset(offset).limit(limit)).mappings()
    items = []
    for row in rows:
        item = dict(row)
        title = str(item["title"] or "").splitlines()
        item["title"] = (title[0].lstrip("# *>`").strip() if title else "")[:120] or "未命名笔记"
        item["summary"] = first_paragraph(item["summary"] or item["text"])[:300]
        item["source"] = ("来自对话" if item["session_id"] else "学习笔记") if item["type"] == "note" else "来自学习小结"
        items.append(ArchiveItem(**item))
    return ArchivePage(items=items, total=total, limit=limit, offset=offset,
                       has_more=offset + len(items) < total)


@router.delete("/archive/{event_id}")
def delete_note(event_id: str, db: Session = Depends(get_db)):
    result = db.execute(delete(LearningEvent).where(
        LearningEvent.id == event_id, LearningEvent.user_id == get_settings().default_user_id,
        LearningEvent.kind == "note",
    ))
    if not result.rowcount:
        raise HTTPException(404, "未找到指定笔记")
    db.commit()
    return {"deleted": True, "event_id": event_id}
