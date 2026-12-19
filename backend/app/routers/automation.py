import json
from typing import Literal
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from ..db import get_db
from ..models.base import now
from ..models.domain_automation import (
    TeachingSuggestion,
    AutomationJob,
    AutomationEvent,
    RetestTask,
)
from ..services import automation as service
from ..services.archive_note import archive
from ..services.platform.auth_context import current_user_id
from ..services.teaching import exam_guard

router = APIRouter()


@router.get("/teaching-suggestions")
def suggestions(
    kind: str | None = None,
    status: str = "pending",
    subject_id: str | None = None,
    db=Depends(get_db),
):
    query = select(TeachingSuggestion).filter_by(
        user_id=current_user_id(), status=status
    )
    if kind:
        query = query.filter_by(kind=kind)
    if subject_id:
        query = query.filter_by(subject_id=subject_id)
    return {
        "items": list(db.scalars(query.order_by(TeachingSuggestion.created_at.desc())))
    }


@router.post("/teaching-suggestions/{id}/accept")
def accept(id: str, db=Depends(get_db)):
    return service.accept(db, service.owned(db, TeachingSuggestion, id))


@router.post("/teaching-suggestions/{id}/dismiss")
def dismiss(id: str, db=Depends(get_db)):
    row = service.owned(db, TeachingSuggestion, id)
    if row.status == "accepted":
        raise HTTPException(409, "已接受")
    if row.status == "pending":
        row.status = "dismissed"
        row.dismissed_at = now()
        service.emit(db, row, "dismissed")
        db.commit()
    return {"suggestion": row}


class Policy(BaseModel):
    mode: Literal["auto", "normal", "exam", "sprint", "exam_sprint"]


@router.put("/subjects/{id}/exam-policy")
def update(id: str, body: Policy, db=Depends(get_db)):
    from ..services.knowledge.mastery_map import LearningDecisionService
    result = service.policy(db, id, body.mode, len(LearningDecisionService(db, id).active_weaknesses))
    db.commit()
    return result


@router.post("/chat/sessions/{id}/archive-note", status_code=202)
def archive_note(id: str, db=Depends(get_db)):
    return archive(db, id)


@router.get("/automation/jobs/{id}")
def job(id: str, db=Depends(get_db)):
    return service.owned(db, AutomationJob, id)


@router.get("/retests")
def retests(db=Depends(get_db)):
    return {
        "items": list(
            db.scalars(select(RetestTask).filter_by(user_id=current_user_id()))
        )
    }


@router.post("/retests/{id}/start")
def start(id: str, db=Depends(get_db)):
    exam_guard.guard(db)
    return service.start(db, service.owned(db, RetestTask, id))


@router.get("/automation/events")
def events(after: int = 0, last_event_id: int = Header(0), db=Depends(get_db)):
    rows = db.scalars(
        select(AutomationEvent)
        .filter_by(user_id=current_user_id())
        .where(AutomationEvent.id > max(after, last_event_id))
        .order_by(AutomationEvent.id)
        .limit(100)
    )
    frames = [
        f"id: {r.id}\ndata: {json.dumps(dict(id=r.id, kind=r.kind, payload=r.payload))}\n\n"
        for r in rows
    ]
    return StreamingResponse(
        iter(frames or [": heartbeat\n\n"]),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )
