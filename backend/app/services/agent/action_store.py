"""Run-scoped persistence. Mutations are serialized by the executor."""
from fastapi import HTTPException
from sqlalchemy import select, func
from ...models import AgentConfirmation, AgentRun, AgentStep, AgentEvent, ChatSession, now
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


def metadata(run):
    return dict(run_id=run.id, session_id=run.session_id, message_id=run.message_id, goal=run.goal,
                status=run.status, summary=run.summary, created_at=run.created_at, updated_at=run.updated_at)


def recent(db, session_id, status, limit):
    query = select(AgentRun).join(ChatSession, AgentRun.session_id == ChatSession.id).where(
        ChatSession.user_id == current_user_id(), AgentRun.user_id == current_user_id())
    if session_id is not None:
        query = query.where(AgentRun.session_id == session_id)
    if status is not None:
        query = query.where(AgentRun.status == status)
    return [metadata(run) for run in db.scalars(query.order_by(
        AgentRun.updated_at.desc(), AgentRun.id.desc()).limit(limit))]


def _status(c):
    return "expired" if c.status == "pending" and c.expires_at <= now() else c.status


def describe(db, run):
    timeline = events(db, run, 0)
    receipts = {e["payload"]["step_id"]: e["payload"] for e in timeline if e["event_type"] == "verification_result"}
    steps = []
    for step, c in db.execute(select(AgentStep, AgentConfirmation).join(
            AgentConfirmation, AgentConfirmation.step_id == AgentStep.id).where(
            AgentStep.run_id == run.id, AgentConfirmation.run_id == run.id,
            AgentConfirmation.user_id == run.user_id).order_by(AgentStep.seq)):
        steps.append(dict(step_id=step.id, seq=step.seq, tool_name=step.tool_name, status=step.status,
                          entity_ref=step.entity_ref, confirmation_status=_status(c),
                          verification=receipts.get(step.id)))
    return dict(**metadata(run), steps=steps, events=timeline,
                confirmation_status=steps[-1]["confirmation_status"] if steps else None,
                verification=steps[-1]["verification"] if steps else None)


def message_states(db, session):
    states = {}
    rows = db.execute(select(AgentRun, AgentConfirmation, AgentEvent).join(
        AgentConfirmation, AgentConfirmation.run_id == AgentRun.id).join(
        AgentEvent, AgentEvent.step_id == AgentConfirmation.step_id).where(
        AgentRun.session_id == session.id, AgentRun.user_id == current_user_id(),
        AgentRun.message_id.is_not(None), AgentConfirmation.user_id == AgentRun.user_id,
        AgentEvent.run_id == AgentRun.id, AgentEvent.event_type.in_(("confirmation_required", "verification_result"))
    ).order_by(AgentEvent.seq))
    for run, c, event in rows:
        state = states.setdefault(run.message_id, dict(run_id=run.id, run_status=run.status,
                                                       confirmation_status=_status(c)))
        if event.event_type == "verification_result":
            state["verification"] = event.payload_json
        elif _status(c) == "pending" and run.status == "waiting_confirmation":
            state["confirmation_required"] = event.payload_json
    return states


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
    return db.scalar(select(AgentEvent.payload_json)
                     .join(AgentRun, AgentRun.id == AgentEvent.run_id)
                     .join(AgentConfirmation, AgentConfirmation.step_id == AgentEvent.step_id)
                     .where(AgentRun.message_id == assistant.id, AgentRun.session_id == assistant.session_id,
                            AgentRun.user_id == current_user_id(), AgentRun.status == "waiting_confirmation",
                            AgentConfirmation.expires_at > now(), AgentConfirmation.status == "pending",
                            AgentEvent.event_type == "confirmation_required"))
