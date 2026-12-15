"""Run-scoped persistence. Mutations are serialized by the executor."""
from fastapi import HTTPException
from sqlalchemy import select, func
from ...models import AgentRun, AgentStep, AgentEvent, ChatSession, now
from ..platform.auth_context import current_user_id


def check_session(db, session_id, user_id):
    session = db.get(ChatSession, session_id) if session_id else None
    if not session or session.user_id != user_id or user_id != current_user_id():
        raise HTTPException(404, "Session unavailable")


def owned(db, run_id):
    run = db.get(AgentRun, run_id)
    if not run or run.user_id != current_user_id():
        raise HTTPException(404, "Run unavailable")
    check_session(db, run.session_id, run.user_id)
    return run


def start(db, session_id, user_id, goal, tool, path, fingerprint, snapshot, result_hash):
    run = AgentRun(session_id=session_id, user_id=user_id, goal=goal, status="waiting_confirmation")
    db.add(run)
    db.flush()
    step = AgentStep(run_id=run.id, seq=1, tool_name=tool, args_hash=fingerprint,
                     status=run.status, entity_ref=path, snapshot=snapshot, result_hash=result_hash)
    return run, step


def describe(db, run):
    steps = db.scalars(select(AgentStep).where(AgentStep.run_id == run.id).order_by(AgentStep.seq))
    return dict(run_id=run.id, session_id=run.session_id, goal=run.goal, status=run.status,
                summary=run.summary, steps=[dict(step_id=s.id, seq=s.seq, tool_name=s.tool_name,
                                                 status=s.status, entity_ref=s.entity_ref) for s in steps])


def emit(db, run, step, kind, **data):
    db.flush()
    seq = db.scalar(select(func.max(AgentEvent.seq)).where(AgentEvent.run_id == run.id)) or 0
    payload = dict(run_id=run.id, step_id=step.id, tool_name=step.tool_name, **data)
    db.add(AgentEvent(run_id=run.id, step_id=step.id, seq=seq + 1, event_type=kind, payload_json=payload))
    run.updated_at = now()
    return dict(seq=seq + 1, event_type=kind, payload=payload)


def events(db, run, after):
    rows = db.scalars(select(AgentEvent).where(AgentEvent.run_id == run.id, AgentEvent.seq > after)
                      .order_by(AgentEvent.seq))
    return [dict(seq=e.seq, event_type=e.event_type, payload=e.payload_json) for e in rows]


def pending_for_message(db, assistant):
    from ...models import AgentConfirmation
    return db.scalar(select(AgentEvent.payload_json)
                     .join(AgentRun, AgentRun.id == AgentEvent.run_id)
                     .join(AgentConfirmation, AgentConfirmation.step_id == AgentEvent.step_id)
                     .where(AgentRun.message_id == assistant.id, AgentRun.session_id == assistant.session_id,
                            AgentRun.user_id == current_user_id(), AgentRun.status == "waiting_confirmation",
                            AgentConfirmation.expires_at > now(), AgentConfirmation.status == "pending",
                            AgentEvent.event_type == "confirmation_required"))
