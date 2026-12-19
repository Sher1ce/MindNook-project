"""User-scoped archive of saved notes and confirmed knowledge drafts."""
from datetime import datetime
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy import and_, delete, exists, func, literal, or_, select, union_all
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import AiNote, ChatSession, KnowledgeDraft, KnowledgePoint, LearningEvent, ReviewItem, Subject
from ...schemas.notes import EditNote, GenerateNote, NoteOut, NotePage, SubjectMergeIn, SubjectMergeOut
from ...services.knowledge import notes_agent, notes_merge
from ...services.platform.auth_context import current_user_id
from ...services.agent.chat_save import first_paragraph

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
    user_id = current_user_id()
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
    )).where(LearningEvent.user_id == user_id, LearningEvent.kind == "note",
             func.length(func.trim(note_text)) > 0)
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
        item["title"] = (title[0].lstrip("# *>`").strip() if title else "")[:120] or "学习笔记"
        item["summary"] = first_paragraph(item["summary"] or item["text"])[:300]
        item["source"] = ("来自对话" if item["session_id"] else "学习笔记") if item["type"] == "note" else "来自学习小结"
        items.append(ArchiveItem(**item))
    return ArchivePage(items=items, total=total, limit=limit, offset=offset,
                       has_more=offset + len(items) < total)


@router.delete("/archive/{event_id}")
def delete_note(event_id: str, db: Session = Depends(get_db)):
    result = db.execute(delete(LearningEvent).where(
        LearningEvent.id == event_id, LearningEvent.user_id == current_user_id(),
        LearningEvent.kind == "note",
    ))
    if not result.rowcount:
        raise HTTPException(404, "未找到指定笔记")
    db.commit()
    return {"deleted": True, "event_id": event_id}


@router.post("/generate", response_model=NoteOut)
def generate_note(body: GenerateNote, db: Session = Depends(get_db)):
    return notes_agent.generate(db, current_user_id(), body)


@router.get("", response_model=NotePage)
def list_notes(q: str = Query("", max_length=180), origin: Literal["ai_draft"] | None = None, subject_id: str | None = None, course_id: str | None = None,
               lesson_id: str | None = None, status: Literal["draft", "confirmed"] | None = None,
               limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0),
               db: Session = Depends(get_db)):
    statement = select(AiNote).where(AiNote.user_id == current_user_id(),
                                    AiNote.generation_token.is_(None))
    for field, value in (("subject_id", subject_id), ("course_id", course_id),
                         ("lesson_id", lesson_id), ("status", status)):
        if value is not None:
            statement = statement.where(getattr(AiNote, field) == value)
    if q.strip():
        from ...services.materials.learning_index import search
        hits = search(db, current_user_id(), q, [subject_id] if subject_id else None, include_drafts=True, notes_only=True)
        statement = statement.where(AiNote.id.in_([hit.source_id for hit in hits]))
    auto = AiNote.scope_json["origin"].as_string() == "ai_draft"
    pending = db.scalar(select(func.count()).select_from(statement.where(auto, AiNote.status == "draft").subquery()))
    if origin:
        statement = statement.where(auto)
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    notes = db.scalars(statement.order_by(AiNote.updated_at.desc(), AiNote.id).offset(offset).limit(limit))
    items = []
    for note in notes:
        # 列表同样不成为活动测验的资料旁路；锁定范围直接拒绝该次读取。
        items.append(notes_agent.public_note(notes_agent.get_note(db, note.id, note.user_id)))
    return NotePage(pending_auto_draft_count=pending, items=items, total=total, limit=limit, offset=offset)


@router.post("/merge-subject", response_model=SubjectMergeOut,
             responses={200: {"content": {"text/markdown": {}}}})
def merge_subject(body: SubjectMergeIn, format: Literal["json", "md"] = "json", db: Session = Depends(get_db)):
    result = notes_merge.merge_subject_notes(db, current_user_id(), body)
    if format == "md":
        filename = quote(f"{result.title}.md", safe="")
        return PlainTextResponse(result.markdown, media_type="text/markdown", headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
        })
    return result


@router.get("/{note_id}", response_model=NoteOut)
def read_note(note_id: str, db: Session = Depends(get_db)):
    return notes_agent.public_note(notes_agent.get_note(db, note_id, current_user_id()))


@router.get("/review/{item_id}", response_model=NoteOut)
def read_review_note(item_id: str, db: Session = Depends(get_db)):
    user_id = current_user_id()
    item = notes_agent.owned(db, ReviewItem, item_id, user_id)
    if not item.note_id:
        raise HTTPException(404, "此复习项尚未关联笔记")
    note = notes_agent.get_note(db, item.note_id, user_id)
    if note.status != "confirmed":
        raise HTTPException(409, "复习只能引用定稿笔记")
    return notes_agent.public_note(note)


@router.patch("/{note_id}", response_model=NoteOut)
def edit_note(note_id: str, body: EditNote, db: Session = Depends(get_db)):
    return notes_agent.edit(db, note_id, current_user_id(), body)


@router.post("/{note_id}/confirm", response_model=NoteOut)
def confirm_note(note_id: str, db: Session = Depends(get_db)):
    return notes_agent.confirm(db, note_id, current_user_id())


@router.post("/{note_id}/review/{item_id}")
def link_note_review(note_id: str, item_id: str, db: Session = Depends(get_db)):
    return notes_agent.link_review(db, note_id, item_id, current_user_id())


@router.delete("/{note_id}")
def delete_ai_note(note_id: str, db: Session = Depends(get_db)):
    note = notes_agent.owned(db, AiNote, note_id, current_user_id())
    # 删除允许取消正在生成的笔记；迟到写入受 generation_token 条件保护。
    db.delete(note)
    db.commit()
    return {"deleted": True, "note_id": note_id}
