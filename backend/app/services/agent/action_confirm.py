"""Opaque single-use IDs with immutable server-side approval bindings."""
from datetime import timedelta
from hashlib import sha256
import json
from fastapi import HTTPException
from sqlalchemy import select
from ...models import AgentConfirmation, AgentStep, new_id, now
from .action_verify import restore, version


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def binding(c):
    return digest([c.id, c.run_id, c.step_id, c.user_id, c.session_id, c.action_id, c.tool_name,
                   c.args_hash, c.expected_version, c.expires_at.isoformat(), c.preview_json])


def issue(db, run, step, args, preview):
    step.id = step.id or new_id()
    c = AgentConfirmation(id=new_id(), run_id=run.id, step_id=step.id, user_id=run.user_id,
                          session_id=run.session_id, action_id=new_id(), tool_name=step.tool_name,
                          args_json=args, args_hash=digest(args), expected_version=preview["expected_version"],
                          preview_json=preview, expires_at=now() + timedelta(minutes=15), status="pending")
    step.idempotency_key = binding(c)
    db.add(step)
    db.flush()
    db.add(c)
    return c


def consume(db, run, token, cancel):
    # Caller holds SQLite writer lock through commit, including status check.
    c = db.scalar(select(AgentConfirmation).where(AgentConfirmation.run_id == run.id,
                                                  AgentConfirmation.status == "pending"))
    if not c or (token is not None and token != c.id) or c.consumed_at or run.status != "waiting_confirmation":
        raise HTTPException(409, "Confirmation unavailable")
    step = db.get(AgentStep, c.step_id)
    if (not step or step.run_id != run.id or step.status != run.status or step.tool_name != c.tool_name
            or c.user_id != run.user_id or c.session_id != run.session_id or binding(c) != step.idempotency_key
            or digest(c.args_json) != c.args_hash or step.args_hash != c.args_hash
            or version(restore(step)) != c.expected_version or step.entity_ref != c.preview_json.get("path", c.preview_json.get("target_label"))
            or step.result_hash != c.preview_json.get("result_hash")
            or (not cancel and (token is None or now() >= c.expires_at))):
        raise HTTPException(409, "Invalid or expired confirmation")
    c.status = "cancelled" if cancel else "approved"
    c.consumed_at = now()
    return step, c
