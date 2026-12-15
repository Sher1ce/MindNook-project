"""Cloud account and invite administration."""
import logging
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from shutil import rmtree

from fastapi import HTTPException
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...models.auth_models import AuthAccount, AuthDailyUsage, AuthInviteCode
from ...config import ROOT_DIR
from ...models import ChatMessage, ChatSession, Document, KnowledgePoint, User, now
from .auth_context import current_user_id, safe_user_slug
from .auth_service import account_payload, hash_password, quota_payload, today
from .user_llm_secrets import delete_user_secret

logger = logging.getLogger(__name__)


def _unexpired(stamp):
    return AuthInviteCode.expires_at.is_(None) | (AuthInviteCode.expires_at > stamp)


def _invite_payload(invite: AuthInviteCode) -> dict:
    return {name: getattr(invite, name) for name in (
        "code", "label", "max_uses", "used_count", "expires_at", "created_by", "is_active", "created_at",
    )}


def list_invites(db: Session) -> list[dict]:
    return [_invite_payload(invite) for invite in db.scalars(
        select(AuthInviteCode).order_by(AuthInviteCode.created_at.desc())
    )]


def create_invite(db: Session, *, code: str | None, label: str,
                  max_uses: int, expires_at: datetime | None) -> dict:
    code = code.strip() if code is not None else secrets.token_urlsafe(18)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", code):
        raise HTTPException(400, "邀请码须为 1–64 位英文字母、数字、下划线或连字符")
    if expires_at is not None:
        if expires_at.tzinfo is not None:
            expires_at = expires_at.astimezone(timezone.utc).replace(tzinfo=None)
        if expires_at <= now():
            raise HTTPException(400, "过期时间须晚于当前时间")
    invite = AuthInviteCode(code=code, label=label.strip(), max_uses=max_uses,
                            expires_at=expires_at, created_by=current_user_id())
    db.add(invite)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "邀请码已存在") from exc
    return _invite_payload(invite)


def update_invite(db: Session, code: str, *, updates: dict) -> dict:
    """调整现有邀请码的有效期、可用次数或启用状态。"""
    invite = db.get(AuthInviteCode, code)
    if invite is None:
        raise HTTPException(404, "邀请码不存在")
    if "expires_at" in updates:
        expires_at = updates["expires_at"]
        if expires_at is not None:
            if expires_at.tzinfo is not None:
                expires_at = expires_at.astimezone(timezone.utc).replace(tzinfo=None)
            if expires_at <= now():
                raise HTTPException(400, "过期时间须晚于当前时间")
        invite.expires_at = expires_at
    if updates.get("max_uses") is not None:
        max_uses = updates["max_uses"]
        if max_uses < invite.used_count:
            raise HTTPException(400, f"可用次数不能小于已使用次数（{invite.used_count}）")
        invite.max_uses = max_uses
    if updates.get("is_active") is not None:
        invite.is_active = bool(updates["is_active"])
    db.commit()
    return _invite_payload(invite)


def revoke_invite(db: Session, code: str) -> None:
    invite = db.get(AuthInviteCode, code)
    if invite is None:
        raise HTTPException(404, "邀请码不存在")
    # Preserve redemption history and prevent the bootstrap code being recreated.
    invite.is_active = False
    db.commit()


def _accounts(db: Session):
    return db.scalars(select(AuthAccount).order_by(AuthAccount.created_at, AuthAccount.user_id))


def list_users(db: Session) -> list[dict]:
    return [_user_payload(account) for account in _accounts(db)]


def _user_payload(account: AuthAccount) -> dict:
    return {**account_payload(account), "daily_chat_limit": account.daily_chat_limit,
            "daily_web_limit": account.daily_web_limit}


def _locked_account(db: Session, user_id: str) -> AuthAccount:
    db.execute(text("BEGIN IMMEDIATE"))
    account = db.get(AuthAccount, user_id)
    if account is None:
        raise HTTPException(404, "用户不存在")
    return account


def _preserve_admin(db: Session, account: AuthAccount) -> None:
    if account.role == "admin" and account.is_active and db.scalar(select(AuthAccount.user_id).where(
        AuthAccount.user_id != account.user_id, AuthAccount.role == "admin", AuthAccount.is_active,
    ).limit(1)) is None:
        raise HTTPException(400, "必须保留至少一名启用的管理员")


def update_user(db: Session, user_id: str, changes: dict) -> dict:
    account = _locked_account(db, user_id)
    new_password = changes.pop("new_password", None)
    role = changes.get("role", account.role)
    active = changes.get("is_active", account.is_active)
    if role != "admin" or not active:
        _preserve_admin(db, account)
    if new_password is not None:
        account.password_hash = hash_password(new_password)
        account.token_version += 1
    elif role != account.role or active != account.is_active:
        account.token_version += 1
    for name, value in changes.items():
        setattr(account, name, value)
    db.commit()
    return _user_payload(account)


def _owned_directories(user_id: str) -> tuple[Path, Path, Path]:
    slug = safe_user_slug(user_id)
    data = (ROOT_DIR / "data").resolve()
    paths = (
        data / "workspace" / "users" / slug,
        data / "uploads" / "chat_images" / slug,
        data / "uploads" / slug,
    )
    if any(path.resolve() != path for path in paths):
        raise HTTPException(409, "用户存储目录包含链接，无法删除")
    return paths


def delete_user(db: Session, user_id: str) -> None:
    if user_id == current_user_id():
        raise HTTPException(400, "不能删除当前登录用户")
    account = _locked_account(db, user_id)
    _preserve_admin(db, account)
    paths = _owned_directories(account.user_id)
    db.delete(account)
    delete_user_secret(db, user_id)
    db.execute(delete(AuthDailyUsage).where(AuthDailyUsage.user_id == user_id))
    db.execute(delete(User).where(User.id == user_id, User.user_id == user_id))
    # Historical learning rows retain their original owner ID, which is never reused.
    db.commit()
    failed = False
    for path in paths:
        try:
            rmtree(path)
        except FileNotFoundError:
            pass
        except OSError:
            logger.exception("无法清理已删除账号的存储目录 user_id=%s", user_id)
            failed = True
    if failed:
        raise HTTPException(500, "账号已删除，部分存储目录清理失败")


def _storage_bytes(root: Path) -> int:
    total = 0
    for path, dirs, files in os.walk(root):
        directory = Path(path)
        dirs[:] = [name for name in dirs if (directory / name).resolve() == directory / name]
        for name in files:
            item = directory / name
            try:
                if item.is_file() and item.resolve() == item:
                    total += item.stat().st_size
            except OSError:
                continue
    return total


def _db_bytes(db: Session) -> int:
    database = db.get_bind().url.database
    if database and database != ":memory:":
        try:
            return Path(database).stat().st_size
        except OSError:
            pass
    return 0


def overview(db: Session) -> dict:
    accounts = list(_accounts(db))
    stamp = now()
    storage = {
        "users": len(accounts),
        "active_users": sum(account.is_active for account in accounts),
        "invites_active": db.scalar(select(func.count()).select_from(AuthInviteCode).where(
            AuthInviteCode.is_active, AuthInviteCode.used_count < AuthInviteCode.max_uses, _unexpired(stamp),
        )),
        "db_bytes": _db_bytes(db),
        "uploads_bytes": _storage_bytes((ROOT_DIR / "data").resolve() / "uploads"),
    }
    counts = {}
    for total_key, user_key, model in (
        ("documents", "documents_count", Document), ("chat_sessions", "sessions_count", ChatSession),
        ("chat_messages", "messages_count", ChatMessage), ("knowledge_points", "knowledge_points_count", KnowledgePoint),
    ):
        by_user = dict(db.execute(select(model.user_id, func.count()).group_by(model.user_id)).tuples().all())
        storage[total_key] = sum(by_user.values())
        counts[user_key] = by_user
    usage = {}
    for user_id, kind, count in db.execute(select(
        AuthDailyUsage.user_id, AuthDailyUsage.kind, AuthDailyUsage.count,
    ).where(AuthDailyUsage.date == today())):
        usage.setdefault(user_id, {})[kind] = count
    users = [
        {**account_payload(account), **quota_payload(account, usage.get(account.user_id, {})),
         **{key: by_user.get(account.user_id, 0) for key, by_user in counts.items()}}
        for account in accounts
    ]
    return {"totals": storage, "users": users}
