"""Persist request ownership and commit the result with its business records."""
from datetime import timedelta
import hashlib
import json
from time import monotonic, sleep

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.sqlite import insert

from ...config import get_settings
from ...models import IdempotentRequest, new_id, now
from .auth_context import current_user_id

WAIT_SECONDS = 120
LEASE_SECONDS = 900


def event_key(user_id: str, key: str | None) -> str | None:
    """Scope user-supplied LearningEvent idempotency keys per cloud user."""
    if not key:
        return None
    return f"{user_id}:{key}" if get_settings().auth_enabled else key


def request_key(header, body_key):
    if header is not None and body_key is not None and header != body_key:
        raise HTTPException(422, "请求头与正文中的幂等键不一致")
    key = header if header is not None else body_key
    if key is not None and (not key.strip() or len(key) > 200):
        raise HTTPException(422, "幂等键必须为 1–200 个字符")
    return key


def _insert_claim(db, user_id, scope, key, fingerprint, token):
    inserted = db.execute(insert(IdempotentRequest).values(
        id=new_id(), user_id=user_id, scope=scope, key=key, payload_hash=fingerprint,
        token=token, lease_expires_at=now() + timedelta(seconds=LEASE_SECONDS), status="running",
    ).on_conflict_do_nothing(index_elements=["user_id", "scope", "key"]))
    db.commit()
    return inserted.rowcount == 1


def fingerprint(payload):
    return hashlib.sha256(json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()


def completed(db, scope, key):
    return db.scalar(select(IdempotentRequest).where(
        IdempotentRequest.user_id == current_user_id(), IdempotentRequest.scope == scope,
        IdempotentRequest.key == key, IdempotentRequest.status == "completed",
    ))


def save_completed(db, scope, key, payload_hash, result, *, identifier=None):
    """Persist a receipt while the caller holds the write lock and owns the transaction."""
    row = IdempotentRequest(
        id=identifier or new_id(), user_id=current_user_id(), scope=scope, key=key,
        payload_hash=payload_hash, token=new_id(), status="completed", lease_expires_at=now(),
        response=jsonable_encoder(result),
    )
    db.add(row)
    return row


def execute(db, scope, key, payload, action):
    if key is None:
        result = action()
        db.commit()
        return result
    user_id = current_user_id()
    payload_hash = fingerprint(payload)
    token = new_id()
    identity = (IdempotentRequest.user_id == user_id, IdempotentRequest.scope == scope,
                IdempotentRequest.key == key)
    db.commit()
    if not _insert_claim(db, user_id, scope, key, payload_hash, token):
        deadline = monotonic() + WAIT_SECONDS
        while True:
            existing = db.scalar(select(IdempotentRequest).where(*identity)
                                 .execution_options(populate_existing=True))
            db.commit()
            if existing is None:
                if _insert_claim(db, user_id, scope, key, payload_hash, token):
                    break
            elif existing.payload_hash != payload_hash:
                raise HTTPException(409, "该幂等键已用于不同的请求内容")
            elif existing.status == "completed":
                return existing.response
            elif existing.lease_expires_at <= now():
                claimed = db.execute(update(IdempotentRequest).where(
                    *identity, IdempotentRequest.status == "running",
                    IdempotentRequest.lease_expires_at <= now(),
                ).values(token=token, lease_expires_at=now() + timedelta(seconds=LEASE_SECONDS)))
                db.commit()
                if claimed.rowcount:
                    break
            if monotonic() >= deadline:
                raise HTTPException(409, "相同请求仍在处理中，请使用原幂等键重试", headers={"Retry-After": "2"})
            sleep(0.05)
    try:
        result = action()
        encoded = jsonable_encoder(result)
        changed = db.execute(update(IdempotentRequest).where(
            *identity, IdempotentRequest.token == token, IdempotentRequest.status == "running",
            IdempotentRequest.lease_expires_at > now(),
        ).values(response=encoded, status="completed"))
        if changed.rowcount != 1:
            raise HTTPException(409, "请求租约已过期，请使用原幂等键重试")
        db.commit()
        return result
    except Exception:
        db.rollback()
        db.execute(delete(IdempotentRequest).where(
            *identity, IdempotentRequest.token == token, IdempotentRequest.status == "running",
        ))
        db.commit()
        raise
