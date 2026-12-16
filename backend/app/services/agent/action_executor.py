"""Serialize approvals and undo with exam changes and ordinary workspace writes."""
from contextlib import contextmanager, ExitStack
from fastapi import HTTPException
from ...models import AgentStep, AgentConfirmation
from sqlalchemy import select
from ..teaching import exam_mode
from . import action_confirm, action_store as store, action_verify as check, ai_tool_workspace as tools, workspace
from .action_policy import enforce
from . import action_database, study_doc_export as export


@contextmanager
def transaction(db):
    try:
        exam_mode.lock(db)
        with workspace.transaction_lock:
            yield
    except workspace.WorkspaceError as exc:
        db.rollback()
        raise HTTPException(exc.status_code, str(exc)) from exc
    except Exception:
        db.rollback()
        raise


def propose(db, session_id, user_id, goal, tool, args, **options):
    return propose_plan(db, session_id, user_id, goal, [dict(tool_name=tool, args=args)], **options)


def _prepare(db, user, tool, args, restricted=False, scope=None):
    policy = enforce(db, tool, restricted)
    if policy.verifier == "database":
        return action_database.prepare(db, user, tool, args, policy, scope)
    if tool == "export_study_document":
        return export.prepare(args, user)
    path = args["path"]
    before = check.read(path, user)
    return args, before, tools.preview(path, before, tools.render(tool, args, before))


def _refresh(step, args, before, preview):
    step.args_hash = action_confirm.digest(args)
    step.snapshot = check.snapshot(before)
    step.result_hash = preview["result_hash"]
    step.entity_ref = preview.get("path", preview.get("target_label"))


def _issue(db, run, step, args, preview):
    run.status = step.status = "waiting_confirmation"
    c = action_confirm.issue(db, run, step, args, preview)
    return store.emit(db, run, step, "confirmation_required", confirmation_id=c.id,
                      action_id=c.action_id, revision=c.args_hash, preview=preview, expires_at=c.expires_at.isoformat() + "Z")


def propose_plan(db, session_id, user_id, goal, steps_spec, *, restricted=False, scope=None):
    from ...models import AgentRun, new_id
    if not steps_spec:
        raise HTTPException(422, "Empty plan")
    with transaction(db):
        store.check_session(db, session_id, user_id)
        run = AgentRun(session_id=session_id, user_id=user_id, goal=goal, status="waiting_confirmation")
        db.add(run)
        db.flush()
        queued = {}
        for seq, spec in enumerate(steps_spec, 1):
            tool = spec["tool_name"]
            args, before, preview = _prepare(db, user_id, tool, spec["args"], restricted, scope)
            step = AgentStep(id=new_id(), run_id=run.id, seq=seq, tool_name=tool,
                             status="pending", idempotency_key=new_id())
            _refresh(step, args, before, preview)
            if seq == 1:
                first = _issue(db, run, step, args, preview)
            else:
                db.add(step)
                queued[step.id] = dict(args=args, preview=preview)
        if queued:
            run.budget_json = {"queued": queued}
        db.commit()
        return first["payload"]


def _activate(db, run, step, args):
    from types import SimpleNamespace
    if action_confirm.digest(args) != step.args_hash:
        raise HTTPException(409, "Invalid step arguments")
    database = enforce(db, step.tool_name).verifier == "database"
    scope = SimpleNamespace(subject_id=None, document_ids=args.get("allowed_ids"))
    bound, before, preview = _prepare(db, run.user_id, step.tool_name,
                                      args["changes"] if database else args, scope=scope)
    if action_confirm.digest(bound) != step.args_hash:
        raise HTTPException(409, "Changed step arguments")
    _refresh(step, bound, before, preview)
    return _issue(db, run, step, bound, preview)


def _finish(db, run, step, events, receipt):
    following = db.scalar(select(AgentStep).where(AgentStep.run_id == run.id, AgentStep.seq == step.seq + 1))
    next_confirmation = None
    if following:
        if following.status != "pending":
            raise HTTPException(409, "Invalid plan order")
        try:
            event = _activate(db, run, following, run.budget_json["queued"][following.id]["args"])
        except (HTTPException, workspace.WorkspaceError):
            run.status = following.status = "failed"
            event = store.emit(db, run, following, "step_failed")
        else:
            next_confirmation = event["payload"]
        events.append(event)
    elif step.seq > 1:
        run.summary = f"{step.seq}/{step.seq} steps verified"
        events.append(store.emit(db, run, step, "run_completed", summary=run.summary))
    response = dict(status=run.status, events=events, verification=receipt)
    if run.budget_json.get("queued"):
        response["next_confirmation"] = next_confirmation
    db.commit()
    return response


def retry(db, run_id, step_id):
    from ...models import now
    with transaction(db):
        run = store.owned(db, run_id)
        step = db.get(AgentStep, step_id)
        if not step or step.run_id != run.id:
            raise HTTPException(404, "Step unavailable")
        enforce(db, step.tool_name)
        c = db.scalar(select(AgentConfirmation).where(AgentConfirmation.step_id == step.id))
        expired = (c and c.status == "pending" and c.expires_at <= now()
                   and step.status == run.status == "waiting_confirmation")
        if not expired and not (step.status == run.status == "failed"):
            raise HTTPException(409, "Retry unavailable")
        if c:
            if (c.run_id != run.id or c.user_id != run.user_id or c.session_id != run.session_id
                    or c.tool_name != step.tool_name or c.consumed_at):
                raise HTTPException(409, "Invalid confirmation")
            args = c.args_json
            db.delete(c)
            db.flush()
        else:
            args = run.budget_json["queued"][step.id]["args"]
        events = [store.emit(db, run, step, "step_retried")]
        events.append(_activate(db, run, step, args))
        db.commit()
        return dict(status="waiting_confirmation", events=events, next_confirmation=events[-1]["payload"])


def _write(path, user_id, content):
    if content is None:
        workspace.delete_file(path, user_id)
    elif isinstance(content, bytes):
        workspace.write_binary_file(path, content, user_id=user_id)
    else:
        workspace.write_file(path, content, user_id)


@contextmanager
def _record_failure(db, run_id, token):
    """Only a validated multi-step approval may leave a retryable breakpoint."""
    attempted = []
    try:
        yield attempted
    except (HTTPException, workspace.WorkspaceError):
        if attempted:
            db.rollback()
            with transaction(db):
                run = store.owned(db, run_id)
                c = db.get(AgentConfirmation, token)
                # Another approver may have won while the writer lock was released.
                if (c and c.run_id == run.id and c.step_id == attempted[0] and c.status == "pending"
                        and run.status == "waiting_confirmation"):
                    step = db.get(AgentStep, c.step_id)
                    run.status = step.status = c.status = "failed"
                    store.emit(db, run, step, "step_failed")
                    db.commit()
        raise


def execute(db, run_id, *, token=None, cancel=False, undo_step=None):
    with ExitStack() as mirrors, transaction(db), _record_failure(db, run_id, token) as attempted:
        run = store.owned(db, run_id)
        undo = undo_step is not None
        if undo:
            step = db.get(AgentStep, undo_step)
            if not step or step.run_id != run.id or step.status != "completed" or run.status != "completed":
                raise HTTPException(409, "Undo unavailable")
            if not enforce(db, step.tool_name).reversible:
                raise HTTPException(403, "Not reversible")
            approved = db.scalar(select(AgentConfirmation).where(AgentConfirmation.step_id == step.id))
            if (not approved or approved.status != "approved" or approved.run_id != run.id
                    or action_confirm.binding(approved) != step.idempotency_key
                    or check.version(check.restore(step)) != approved.expected_version
                    or approved.preview_json["result_hash"] != step.result_hash
                    or approved.preview_json["path"] != step.entity_ref):
                raise HTTPException(409, "Undo snapshot conflict")
            expected, content = step.result_hash, check.restore(step)
        else:
            step, c = action_confirm.consume(db, run, token, cancel)
            if cancel:
                run.status = step.status = "cancelled"
                for future in db.scalars(select(AgentStep).where(
                        AgentStep.run_id == run.id, AgentStep.status == "pending")):
                    future.status = "cancelled"
                event = store.emit(db, run, step, "cancelled")
                db.commit()
                return dict(status="cancelled", events=[event])
            policy = enforce(db, step.tool_name)
            if run.budget_json.get("queued"):
                attempted.append(step.id)
            if policy.verifier == "database":
                mirror = (run.user_id, step.tool_name, c.args_json["changes"])
                response = action_database.execute(db, run, step, c, _finish)
                if mirror[1] in ("remember_learner_memory", "save_note_or_card_draft"):
                    mirrors.callback(action_database.sync_mirror, db, *mirror)
                return response
            expected = c.expected_version
            if step.tool_name == "export_study_document":
                content = export.render(c.args_json)
            else:
                content = tools.render(step.tool_name, c.args_json, step.snapshot)
            if check.version(content) != step.result_hash:
                raise HTTPException(409, "Result hash conflict")
        path, user = step.entity_ref, run.user_id
        binary = step.tool_name == "export_study_document" and path.lower().endswith((".pdf", ".docx"))
        before = check.read(path, user, binary=binary)
        if check.version(before) != expected:
            raise HTTPException(409, "Version conflict")
        result = check.version(content)
        _write(path, user, content)
        try:
            receipt = check.verify(path, user, result)
            if binary and not undo:
                export.check_magic(path, workspace.read_binary_file(path, user_id=user))
            if not receipt["verified"]:
                raise HTTPException(409, "Verification failed")
            state = "undone" if undo else "completed"
            run.status = step.status = state
            events = [store.emit(db, run, step, "artifact_changed", path=path, hash=result, undo=undo),
                      store.emit(db, run, step, "verification_result", **receipt)]
            if not undo:
                return _finish(db, run, step, events, receipt)
            db.commit()
        except Exception:
            if check.version(check.read(path, user, binary=binary)) == result:
                _write(path, user, before)
            raise
        return dict(status=state, events=events, verification=receipt)


EDITABLE = {
    "workspace_write": {"content"},
    "workspace_patch": {"replacement"},
    "save_note_or_card_draft": {"title", "content", "back"},
    "upsert_lesson_content": {"title", "content_md"},
}


def revise(db, run_id, body):
    from ...models import now
    with transaction(db):
        run = store.owned(db, run_id)
        step, old = action_confirm.consume(db, run, body.confirmation_id, False)
        if body.expected_revision != old.args_hash:
            raise HTTPException(409, "Stale revision")
        changes = body.override_payload
        if not changes or not changes.keys() <= EDITABLE.get(step.tool_name, set()):
            raise HTTPException(422, "Fields cannot be edited")
        policy = enforce(db, step.tool_name)
        raw = old.args_json["changes"] if policy.verifier == "database" else old.args_json
        args, before, preview = _prepare(db, run.user_id, step.tool_name, raw | changes)
        if preview["expected_version"] != old.expected_version:
            raise HTTPException(409, "Target changed")
        if action_confirm.digest(args) == old.args_hash:
            raise HTTPException(409, "No changes")
        db.delete(old)
        db.flush()
        _refresh(step, args, before, preview)
        run.updated_at = now()
        event = _issue(db, run, step, args, preview)
        db.commit()
        return event["payload"]
