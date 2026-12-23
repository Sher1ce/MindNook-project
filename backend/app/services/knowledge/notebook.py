"""Read-only subject notebook summaries."""

from sqlalchemy import func, select
from sqlalchemy.orm import load_only

from ...models import AiNote, ChatMessage, ChatSession, Document
from ..materials.pdf_context import original


def notebook_contents(db, uid, sid):
    recent = (
        select(ChatSession.id, ChatSession.title, ChatSession.updated_at, ChatSession.scope_mode)
        .where(ChatSession.user_id == uid, ChatSession.subject_id == sid, ChatSession.deleted_at.is_(None))
        .order_by(ChatSession.updated_at.desc(), ChatSession.id.desc())
        .limit(20)
        .subquery()
    )
    sessions = db.execute(
        select(recent, func.count(ChatMessage.id).label("message_count"))
        .outerjoin(ChatMessage, (ChatMessage.session_id == recent.c.id) & (ChatMessage.user_id == uid))
        .group_by(*recent.c)
        .order_by(recent.c.updated_at.desc(), recent.c.id.desc())
    ).mappings()
    documents = db.scalars(
        select(Document)
        .options(load_only(Document.id, Document.title, Document.status, Document.created_at,
                           Document.source_type, Document.file_path, Document.user_id,
                           Document.ocr_state))
        .where(Document.user_id == uid, Document.subject_id == sid)
        .order_by(Document.created_at.desc(), Document.id.desc())
        .limit(30)
    )
    total, drafts = db.execute(
        select(func.count(), func.count().filter(
            AiNote.status == "draft", AiNote.scope_json["origin"].as_string() == "ai_draft"
        )).select_from(AiNote).where(AiNote.user_id == uid, AiNote.subject_id == sid)
    ).one()
    return dict(
        sessions=[dict(row) for row in sessions],
        materials=[
            dict(id=d.id, title=d.title, status=d.status, created_at=d.created_at,
                 has_pdf=bool(original(d)),
                 page_count=(d.ocr_state or {}).get("total_pages"))
            for d in documents
        ],
        notes_count=total,
        ai_draft_notes_count=drafts,
    )
