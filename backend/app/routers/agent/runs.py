"""Owner-scoped action history and decisions."""
from typing import Literal
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session
from ...db import get_db
from ...services.agent import action_store as store, action_executor
from ...services.teaching.exam_guard import guard_output

router = APIRouter(prefix="/agent/runs", tags=["agent"])


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation_id: str
    decision: Literal["approve", "cancel"]


class StepRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step_id: str


@router.get("")
def list_runs(session_id: str | None = None, status: str | None = None,
              limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    guard_output(db)
    return {"runs": store.recent(db, session_id, status, limit)}


@router.get("/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db)):
    guard_output(db)
    return store.describe(db, store.owned(db, run_id))


@router.get("/{run_id}/events")
def get_events(run_id: str, after: int = Query(0, ge=0), db: Session = Depends(get_db)):
    guard_output(db)
    return {"events": store.events(db, store.owned(db, run_id), after)}


@router.post("/{run_id}/confirm")
def confirm(run_id: str, body: Confirm, db: Session = Depends(get_db)):
    return action_executor.execute(db, run_id, token=body.confirmation_id, cancel=body.decision == "cancel")


@router.post("/{run_id}/cancel")
def cancel(run_id: str, db: Session = Depends(get_db)):
    return action_executor.execute(db, run_id, cancel=True)


@router.post("/{run_id}/undo")
def undo(run_id: str, body: StepRequest, db: Session = Depends(get_db)):
    return action_executor.execute(db, run_id, undo_step=body.step_id)


@router.post("/{run_id}/retry")
def retry(run_id: str, body: StepRequest, db: Session = Depends(get_db)):
    return action_executor.retry(db, run_id, body.step_id)
