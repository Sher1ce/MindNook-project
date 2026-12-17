"""Run-scoped persistence. Mutations are serialized by the executor."""
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import load_only, defer
from ...models import AgentConfirmation, AgentRun, AgentStep, AgentEvent, ChatSession, now
from ..platform.auth_context import current_user_id


def check_session(db, session_id, user_id):
    session = db.get(ChatSession, session_id) if session_id else None
    if not session or session.deleted_at is not None or session.user_id != user_id or user_id != current_user_id():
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
        ChatSession.user_id == current_user_id(), ChatSession.deleted_at.is_(None), AgentRun.user_id == current_user_id())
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


def _artifact(db, key):
    from ...models import Artifact
    row = db.scalar(select(Artifact).where(Artifact.id == key, Artifact.user_id == current_user_id()))
    if not row:
        raise HTTPException(404, "Artifact unavailable")
    return row


def save_artifact(db, body, key=None):
    from sqlalchemy import update
    from ...models import Artifact, ArtifactRevision, new_id
    user, revision = current_user_id(), new_id()
    if key is None:
        item = Artifact(id=new_id(), user_id=user, kind=body.kind, title=body.title,
                        current_revision_id=revision)
        db.add(item)
        db.flush()
        base = None
    else:
        item = _artifact(db, key)
        base = body.base_revision_id
        changed = db.execute(update(Artifact).where(
            Artifact.id == key, Artifact.user_id == user, Artifact.current_revision_id == base
        ).values(current_revision_id=revision))
        if not changed.rowcount:
            db.rollback()
            raise HTTPException(409, "Stale artifact revision")
    db.add(ArtifactRevision(id=revision, user_id=user, artifact_id=item.id,
                            base_revision_id=base, content=body.content))
    result = dict(id=item.id, kind=item.kind, title=item.title, current_revision_id=revision)
    db.commit()
    return result


def revisions(db, key, revision=None):
    from ...models import ArtifactRevision as R
    item = _artifact(db, key)
    query = select(R.id, R.base_revision_id, R.created_at).where(
        R.artifact_id == key, R.user_id == current_user_id())
    if revision:
        row = db.execute(query.add_columns(R.content).where(R.id == revision)).mappings().first()
        if not row:
            raise HTTPException(404, "Revision unavailable")
        return dict(row)
    return dict(id=key, title=item.title, kind=item.kind, current_revision_id=item.current_revision_id,
                revisions=[dict(row) for row in db.execute(query.order_by(R.created_at.desc())).mappings()])


def workflows(db, limit, workflow_id=None):
    from ...models import Course, CourseLesson, Document
    user = current_user_id()
    items = []
    kind_filter, _, key = (workflow_id or "").partition(":")

    def rows(kind, model, query, stamp):
        if workflow_id and kind != kind_filter:
            return []
        query = query.where(model.user_id == user)
        if workflow_id:
            query = query.where(model.id == key)
        return db.execute(query.order_by(stamp.desc(), model.id.desc()).limit(limit))

    def emit(kind, identifier, title, stage, stamp, origin, completed=None, total=1, **flags):
        status = {"ready": "succeeded", "completed": "succeeded", "indexed": "succeeded",
                  "pending": "queued", "undone": "cancelled", "expired": "needs_attention",
                  "ocr_pending": "needs_attention", "error": "failed", "draft": "queued"}.get(stage, stage)
        if status not in {"succeeded", "failed", "cancelled", "queued", "waiting_confirmation", "needs_attention"}:
            status = "running"
        caps = dict(cancel=False, retry=False, confirm=False, undo=False, open=True)
        caps.update(flags)
        if completed is None:
            completed = int(status == "succeeded")
        items.append(dict(id=f"{kind}:{identifier}", kind=kind, title=title, status=status, stage=stage,
                          progress=dict(completed=completed, total=total), origin=origin,
                          capabilities=caps, updated_at=stamp))

    runs = select(AgentRun).options(defer(AgentRun.budget_json)).join(
        ChatSession, ChatSession.id == AgentRun.session_id).where(ChatSession.user_id == user)
    agents = [r for r, in rows("agent_run", AgentRun, runs, AgentRun.updated_at)]
    steps = {r.id: [] for r in agents}
    if steps:
        for step, confirmation in _steps(db, list(steps)):
            steps[step.run_id].append((step, confirmation))
    for run in agents:
        plan = steps[run.id]
        expired = any(c and _status(c) == "expired" for s, c in plan)
        waiting = run.status == "waiting_confirmation"
        emit("agent_run", run.id, run.goal, "expired" if expired else run.status, run.updated_at,
             dict(run_id=run.id, session_id=run.session_id), sum(s.status == "completed" for s, c in plan),
             len(plan), cancel=waiting, confirm=waiting and not expired, retry=expired or run.status == "failed",
             undo=run.status == "completed" and bool(plan) and plan[-1][0].tool_name in
             {"workspace_write", "workspace_patch", "export_study_document"})

    lesson = CourseLesson
    courses = list(rows("course", Course, select(Course.id, Course.title, Course.status, Course.updated_at),
                        Course.updated_at))
    grouped = {cid: [] for cid, *_ in courses}
    if grouped:
        for cid, state in db.execute(select(lesson.course_id, lesson.gen_status).where(
                lesson.user_id == user, lesson.course_id.in_(list(grouped)))):
            grouped[cid].append(state)
    for cid, title, stage, stamp in courses:
        states = grouped[cid]
        if states:
            stage = ("failed" if "failed" in states else "ready" if all(s == "ready" for s in states)
                     else "pending" if all(s == "pending" for s in states) else "running")
        emit("course", cid, title, stage, stamp, dict(course_id=cid), states.count("ready"), len(states))

    lessons = select(lesson.id, lesson.course_id, lesson.title, lesson.gen_status, Course.updated_at).join(
        Course, Course.id == lesson.course_id).where(Course.user_id == user, Course.engine_version == 4)
    for lid, cid, title, stage, stamp in rows("lesson", lesson, lessons, Course.updated_at):
        emit("lesson", lid, title, stage, stamp, dict(course_id=cid, lesson_id=lid), retry=stage == "failed")

    from ..materials.document_ingest import waiting_documents
    waiting_ids = waiting_documents()
    docs = select(Document.id, Document.title, Document.status, Document.updated_at, Document.ocr_state)
    for did, title, stage, stamp, ocr in rows("document", Document, docs, Document.updated_at):
        ocr = ocr or {}
        if stage == "processing" and did in waiting_ids:
            stage = "queued"
        elif ocr.get("pending_pages") or ocr.get("ocr_status") == "pending":
            stage = "ocr_pending"
        emit("document", did, title, stage, stamp, dict(document_id=did),
             ocr.get("indexed_pages"), ocr.get("total_pages", 1), retry=stage == "ocr_pending")
    if workflow_id and not items:
        raise HTTPException(404, "Workflow unavailable")
    return sorted(items, key=lambda x: (x["updated_at"], x["id"]), reverse=True)[:limit]
