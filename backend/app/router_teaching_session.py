"""Beta 1.20 teaching sessions. All public payloads are built by the controller."""
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .services import idempotency, session_machine as machine

router = APIRouter(prefix="/teaching/sessions", tags=["教学会话"])


class CreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject_id: str = Field(min_length=1, max_length=36)
    block_id: str = Field(min_length=1, max_length=36)


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str = Field(max_length=12000)
    hint_level_used: int | None = Field(default=None, ge=0, le=3, strict=True)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)


class RevealIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(default=None, max_length=1000)


def mutate(db, action):
    try:
        result = action()
        db.commit()
        return result
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "会话已被另一请求更新，请重试") from exc


@router.post("")
def create(body: CreateIn, db: Session = Depends(get_db)):
    return mutate(db, lambda: machine.create(db, body.subject_id, body.block_id, get_settings().default_user_id))


@router.post("/{session_id}/answer")
def answer(session_id: str, body: AnswerIn, db: Session = Depends(get_db),
           idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")):
    user_id = get_settings().default_user_id
    machine.owned_session(db, session_id, user_id)  # Authorize before cached response lookup.
    key = idempotency.request_key(idempotency_key, body.idempotency_key)
    payload = body.model_dump(exclude={"idempotency_key"})
    return mutate(db, lambda: idempotency.execute(
        db, f"teaching-answer:{session_id}", key, payload,
        lambda: machine.answer(db, machine.owned_session(db, session_id, user_id), body.answer, body.hint_level_used),
    ))


@router.post("/{session_id}/reveal")
def reveal(session_id: str, body: RevealIn, db: Session = Depends(get_db)):
    row = machine.owned_session(db, session_id, get_settings().default_user_id)
    return mutate(db, lambda: machine.reveal(db, row, body.reason))


@router.post("/{session_id}/resume")
def resume(session_id: str, db: Session = Depends(get_db)):
    row = machine.owned_session(db, session_id, get_settings().default_user_id)
    return mutate(db, lambda: machine.resume(db, row))


@router.get("/{session_id}")
def detail(session_id: str, db: Session = Depends(get_db)):
    return machine.detail(db, machine.owned_session(db, session_id, get_settings().default_user_id))


@router.post("/{session_id}/finish")
def finish(session_id: str, db: Session = Depends(get_db)):
    row = machine.owned_session(db, session_id, get_settings().default_user_id)
    return mutate(db, lambda: machine.finish(db, row))
