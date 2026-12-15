"""Run-scoped persistence. Mutations are serialized by the executor."""
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import load_only, defer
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


def _steps(db, ids):
    return db.execute(select(AgentStep, AgentConfirmation).options(
        load_only(AgentStep.id, AgentStep.run_id, AgentStep.seq, AgentStep.status,
                  AgentStep.tool_name, AgentStep.entity_ref),
        load_only(AgentConfirmation.id, AgentConfirmation.status, AgentConfirmation.expires_at)
    ).join(
        AgentRun, AgentRun.id == AgentStep.run_id).outerjoin(
        AgentConfirmation, (AgentConfirmation.step_id == AgentStep.id)
        & (AgentConfirmation.run_id == AgentRun.id) & (AgentConfirmation.user_id == AgentRun.user_id)
    ).where(AgentRun.id.in_(ids)).order_by(AgentStep.seq))


def describe(db, run):
    timeline = events(db, run, 0)
    receipts = {e["payload"]["step_id"]: e["payload"] for e in timeline if e["event_type"] == "verification_result"}
    steps = []
    pending = status = verification = None
    for step, c in _steps(db, [run.id]):
        steps.append(dict(step_id=step.id, seq=step.seq, tool_name=step.tool_name, status=step.status,
                          entity_ref=step.entity_ref, confirmation_status=_status(c) if c else None,
                          verification=receipts.get(step.id)))
        if step.status != "pending":
            status = _status(c) if c else None
            verification = receipts.get(step.id)
        if c and _status(c) == "pending" and run.status == "waiting_confirmation":
            pending = next((e["payload"] for e in reversed(timeline)
                            if e["payload"].get("confirmation_id") == c.id), None)
    return dict(**metadata(run), steps=steps, events=timeline, pending_confirmation=pending,
                steps_total=len(steps), steps_completed=sum(s["status"] == "completed" for s in steps),
                confirmation_status=status, verification=verification)


def message_states(db, session):
    runs = {r.id: r for r in db.scalars(select(AgentRun).options(defer(AgentRun.budget_json)).where(
        AgentRun.session_id == session.id, AgentRun.user_id == current_user_id(),
        AgentRun.message_id.is_not(None)))}
    if not runs:
        return {}
    states = {}
    active = {}
    for step, c in _steps(db, list(runs)):
        run = runs[step.run_id]
        state = states.setdefault(run.message_id, dict(run_id=run.id, run_status=run.status,
                                                       steps_total=0, steps_completed=0))
        state["steps_total"] += 1
        state["steps_completed"] += int(step.status == "completed")
        if step.status != "pending":
            state["confirmation_status"] = _status(c) if c else None
        if c and _status(c) == "pending" and run.status == "waiting_confirmation":
            active[run.id] = c.id
    for event in db.scalars(select(AgentEvent).where(
            AgentEvent.run_id.in_(list(runs)), AgentEvent.event_type.in_(
                ("confirmation_required", "verification_result"))).order_by(AgentEvent.seq)):
        state = states[runs[event.run_id].message_id]
        if event.event_type == "verification_result":
            state["verification"] = event.payload_json
        elif event.payload_json["confirmation_id"] == active.get(event.run_id):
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
                            AgentEvent.event_type == "confirmation_required").order_by(AgentEvent.seq.desc()))
