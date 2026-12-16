"""Owner-scoped action history and decisions."""
from typing import Literal
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session
from ...db import get_db
from ...services.agent import action_store as store, action_executor
from ...services.teaching.exam_guard import guard_output

router = APIRouter(tags=["agent"])


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation_id: str
    decision: Literal["approve", "cancel"]


class StepRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step_id: str


@router.get("/agent/runs")
def list_runs(session_id: str | None = None, status: str | None = None,
              limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    guard_output(db)
    return {"runs": store.recent(db, session_id, status, limit)}


@router.get("/agent/runs/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db)):
    guard_output(db)
    return store.describe(db, store.owned(db, run_id))


@router.get("/agent/runs/{run_id}/events")
def get_events(run_id: str, after: int = Query(0, ge=0), db: Session = Depends(get_db)):
    guard_output(db)
    return {"events": store.events(db, store.owned(db, run_id), after)}


@router.post("/agent/runs/{run_id}/confirm")
def confirm(run_id: str, body: Confirm, db: Session = Depends(get_db)):
    return action_executor.execute(db, run_id, token=body.confirmation_id, cancel=body.decision == "cancel")


@router.post("/agent/runs/{run_id}/cancel")
def cancel(run_id: str, db: Session = Depends(get_db)):
    return action_executor.execute(db, run_id, cancel=True)


@router.post("/agent/runs/{run_id}/undo")
def undo(run_id: str, body: StepRequest, db: Session = Depends(get_db)):
    return action_executor.execute(db, run_id, undo_step=body.step_id)


@router.post("/agent/runs/{run_id}/retry")
def retry(run_id: str, body: StepRequest, db: Session = Depends(get_db)):
    return action_executor.retry(db, run_id, body.step_id)


class Revise(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation_id: str
    expected_revision: str
    override_payload: dict[str, str]


@router.post("/agent/runs/{run_id}/revise")
def revise(run_id: str, body: Revise, db: Session = Depends(get_db)):
    return action_executor.revise(db, run_id, body)


@router.get("/workflows")
def workflows(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    guard_output(db)
    return {"items": store.workflows(db, limit)}


@router.get("/workflows/{workflow_id}")
def workflow(workflow_id: str, db: Session = Depends(get_db)):
    guard_output(db)
    return store.workflows(db, 1, workflow_id)[0]


class ArtifactBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str | dict


class ArtifactCreate(ArtifactBody):
    kind: Literal["workspace-document", "note-draft", "lecture", "interactive-html", "viz-scene"]
    title: str


class ArtifactSave(ArtifactBody):
    base_revision_id: str


@router.post("/artifacts")
def create_artifact(body: ArtifactCreate, db: Session = Depends(get_db)):
    guard_output(db)
    return store.save_artifact(db, body)


@router.post("/artifacts/{artifact_id}/revisions")
def save_revision(artifact_id: str, body: ArtifactSave, db: Session = Depends(get_db)):
    guard_output(db)
    return store.save_artifact(db, body, artifact_id)


@router.get("/artifacts/{artifact_id}/revisions")
def revisions(artifact_id: str, db: Session = Depends(get_db)):
    guard_output(db)
    return store.revisions(db, artifact_id)


@router.get("/artifacts/{artifact_id}/revisions/{revision_id}")
def revision(artifact_id: str, revision_id: str, db: Session = Depends(get_db)):
    guard_output(db)
    return store.revisions(db, artifact_id, revision_id)


@router.get("/agent/turns/{turn_id}/stream")
def resume(turn_id: str, after: int = Query(0, ge=0), db: Session = Depends(get_db)):
    from fastapi.responses import StreamingResponse
    from ...services.agent.chat_router_helpers import resume_turn
    from ...services.platform.auth_context import current_user_id
    guard_output(db)
    return StreamingResponse(resume_turn(db, current_user_id(), turn_id, after),
                             media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
