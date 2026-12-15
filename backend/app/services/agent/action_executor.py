"""Serialize approvals and undo with exam changes and ordinary workspace writes."""
from contextlib import contextmanager, ExitStack
from fastapi import HTTPException
from ...models import AgentStep, AgentConfirmation
from sqlalchemy import select
from ..teaching import exam_mode
from . import action_confirm, action_store as store, action_verify as check, ai_tool_workspace as tools, workspace
from .action_policy import enforce
from . import action_database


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


def propose(db, session_id, user_id, goal, tool, args, *, restricted=False, scope=None):
    with transaction(db):
        policy = enforce(db, tool, restricted)
        store.check_session(db, session_id, user_id)
        if policy.verifier == "database":
            args, before, preview = action_database.prepare(db, user_id, tool, args, policy, scope)
            path = preview["target_label"]
        else:
            path = args["path"]
            before = check.read(path, user_id)
            after = tools.render(tool, args, before)
            preview = tools.preview(path, before, after)
        run, step = store.start(db, session_id, user_id, goal, tool, path, action_confirm.digest(args),
                                before, preview["result_hash"])
        c = action_confirm.issue(db, run, step, args, preview)
        event = store.emit(db, run, step, "confirmation_required", confirmation_id=c.id,
                           action_id=c.action_id, preview=preview, expires_at=c.expires_at.isoformat() + "Z")
        db.commit()
        return event["payload"]


def _write(path, user_id, content):
    if content is None:
        workspace.delete_file(path, user_id)
    else:
        workspace.write_file(path, content, user_id)


def execute(db, run_id, *, token=None, cancel=False, undo_step=None):
    with ExitStack() as mirrors, transaction(db):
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
                    or check.version(step.snapshot) != approved.expected_version
                    or approved.preview_json["result_hash"] != step.result_hash
                    or approved.preview_json["path"] != step.entity_ref):
                raise HTTPException(409, "Undo snapshot conflict")
            expected, content = step.result_hash, step.snapshot
        else:
            step, c = action_confirm.consume(db, run, token, cancel)
            if cancel:
                run.status = step.status = "cancelled"
                event = store.emit(db, run, step, "cancelled")
                db.commit()
                return dict(status="cancelled", events=[event])
            if enforce(db, step.tool_name).verifier == "database":
                mirror = (run.user_id, step.tool_name, c.args_json["changes"])
                response = action_database.execute(db, run, step, c)
                if mirror[1] in ("remember_learner_memory", "save_note_or_card_draft"):
                    mirrors.callback(action_database.sync_mirror, db, *mirror)
                return response
            expected = c.expected_version
            content = tools.render(step.tool_name, c.args_json, step.snapshot)
            if check.version(content) != step.result_hash:
                raise HTTPException(409, "Result hash conflict")
        path, user = step.entity_ref, run.user_id
        before = check.read(path, user)
        if check.version(before) != expected:
            raise HTTPException(409, "Version conflict")
        result = check.version(content)
        _write(path, user, content)
        try:
            receipt = check.verify(path, user, result)
            if not receipt["verified"]:
                raise HTTPException(409, "Verification failed")
            state = "undone" if undo else "completed"
            run.status = step.status = state
            events = [store.emit(db, run, step, "artifact_changed", path=path, hash=result, undo=undo),
                      store.emit(db, run, step, "verification_result", **receipt)]
            db.commit()
        except Exception:
            if check.version(check.read(path, user)) == result:
                _write(path, user, before)
            raise
        return dict(status=state, events=events, verification=receipt)
