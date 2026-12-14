"""Cloud credentials, sessions, request authentication and quota accounting."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from collections import deque
from contextlib import contextmanager
from datetime import date
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock, Semaphore
from urllib.parse import urlsplit

from fastapi import HTTPException, Request, Response
from sqlalchemy import select, text, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from ...models.auth_models import AuthAccount, AuthDailyUsage, AuthInviteCode
from ...config import ROOT_DIR, get_settings
from ...models import User, new_id, now
from .auth_context import bind_user_context, current_user_id, current_user_limits, is_admin
from .user_llm_secrets import RequestLLMOverride, resolve_effective_llm_config

COOKIE_NAME = "mn_session"
_PUBLIC = frozenset({
    "/api/health", "/api/system/trial-status", "/api/auth/status",
    "/api/auth/login", "/api/auth/register", "/api/auth/logout",
})
_UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_USERNAME = re.compile(r"[a-z0-9_-]{3,32}")
_SCRYPT = Semaphore(2)
_DUMMY_HASH = "00" * 16 + ":" + "00" * 32
_ATTEMPT_WINDOW = 300
_attempt_lock = Lock()
_attempts: dict[tuple[str, ...], deque[float]] = {}
_pending: dict[tuple[str, ...], int] = {}
_last_prune = 0.0


def require_cloud() -> None:
    if not get_settings().auth_enabled:
        raise HTTPException(404, "登录功能未启用")


def _derive(password: str, salt: bytes) -> bytes:
    with _SCRYPT:
        return hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_derive(password, salt).hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        salt, digest = (bytes.fromhex(value) for value in encoded.split(":"))
        if len(salt) != 16 or len(digest) != 32:
            return False
        return hmac.compare_digest(_derive(password, salt), digest)
    except ValueError:
        return False


@lru_cache(maxsize=4)
def _persistent_secret(path: Path) -> bytes:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, prefix=".auth_secret-", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(secrets.token_hex(32).encode("ascii"))
        try:
            os.link(temporary, path)
        except FileExistsError:
            pass
        finally:
            temporary.unlink()
    key = bytes.fromhex(path.read_text(encoding="ascii").strip())
    if len(key) != 32:
        raise ValueError("会话密钥文件无效")
    return key


def _secret() -> bytes:
    configured = get_settings().auth_secret_key
    return configured.encode() if configured else _persistent_secret(ROOT_DIR / "data" / ".auth_secret")


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _sign(encoded: str) -> str:
    return _b64(hmac.digest(_secret(), encoded.encode("ascii"), "sha256"))


def _cookie_options() -> dict:
    return {"httponly": True, "secure": get_settings().auth_cookie_secure, "samesite": "lax", "path": "/"}


def set_session_cookie(response: Response, account: AuthAccount) -> None:
    ttl = get_settings().auth_session_ttl_days * 86400
    payload = {"uid": account.user_id, "tv": account.token_version, "exp": int(time.time()) + ttl}
    encoded = _b64(json.dumps(payload, separators=(",", ":")).encode())
    response.set_cookie(COOKIE_NAME, f"{encoded}.{_sign(encoded)}", max_age=ttl, **_cookie_options())


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, **_cookie_options())


def _session_claims(token: str | None) -> tuple[str, int] | None:
    if not token or not re.fullmatch(r"[A-Za-z0-9_-]{1,400}\.[A-Za-z0-9_-]{43}", token):
        return None
    encoded, signature = token.split(".")
    if not hmac.compare_digest(signature, _sign(encoded)):
        return None
    try:
        claims = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        uid, version, expires = claims["uid"], claims["tv"], claims["exp"]
        if isinstance(uid, str) and type(version) is int and type(expires) is int and expires > time.time():
            return uid, version
    except (ValueError, TypeError, KeyError):
        pass
    return None


def session_account(db: Session, token: str | None) -> AuthAccount | None:
    claims = _session_claims(token)
    if claims is None:
        return None
    user_id, version = claims
    return db.scalar(select(AuthAccount).where(
        AuthAccount.user_id == user_id, AuthAccount.token_version == version, AuthAccount.is_active,
    ))


def revoke_session(db: Session, token: str | None) -> None:
    claims = _session_claims(token)
    if claims is None:
        return
    user_id, version = claims
    db.execute(update(AuthAccount).where(
        AuthAccount.user_id == user_id, AuthAccount.token_version == version, AuthAccount.is_active,
    ).values(token_version=AuthAccount.token_version + 1))
    db.commit()


def _same_origin(request: Request) -> bool:
    headers = request.headers
    host = headers.get("host", "")
    if get_settings().auth_trust_proxy:
        host = headers.get("x-forwarded-host", host).split(",", 1)[0].strip()
    try:
        origin = urlsplit(headers.get("origin", headers.get("referer", "")))
        return (origin.scheme in {"http", "https"} and origin.username is None
                and bool(host) and origin.netloc.casefold() == host.casefold())
    except ValueError:
        return False


def _request_identity(token: str | None) -> tuple[str, str, int | None, int | None] | None:
    from ...db import SessionLocal

    if token:
        with SessionLocal() as db:
            account = session_account(db, token)
            if account is not None:
                return account.user_id, account.role, account.daily_chat_limit, account.daily_web_limit
    return None


class AuthMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        path = scope["path"]
        root_path = scope.get("root_path", "")
        if root_path and path.startswith(root_path + "/"):
            path = path[len(root_path):]
        settings = get_settings()
        if not path.startswith("/api/"):
            await self.app(scope, receive, send)
        elif not settings.auth_enabled:
            user_id = settings.default_user_id
            with bind_user_context(user_id, "admin", llm_override=RequestLLMOverride(user_id)):
                await self.app(scope, receive, send)
        elif request.method in _UNSAFE and not _same_origin(request):
            await JSONResponse({"detail": "请求来源不受信任"}, status_code=403)(scope, receive, send)
        elif path in _PUBLIC:
            await self.app(scope, receive, send)
        else:
            identity = await run_in_threadpool(_request_identity, request.cookies.get(COOKIE_NAME))
            if identity is None:
                await JSONResponse({"detail": "请先登录"}, status_code=401)(scope, receive, send)
                return
            user_id, role, chat_limit, web_limit = identity
            with bind_user_context(user_id, role, chat_limit=chat_limit, web_limit=web_limit,
                                   llm_override=RequestLLMOverride(user_id)):
                await self.app(scope, receive, send)


def _client_ip(request: Request) -> str:
    if get_settings().auth_trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
        if forwarded:
            return forwarded
    return request.client.host if request.client else "unknown"


def _expire_attempts(stamps: deque[float], cutoff: float) -> None:
    while stamps and stamps[0] <= cutoff:
        stamps.popleft()


@contextmanager
def credential_attempt(request: Request, username: str):
    global _last_prune
    ip = _client_ip(request)
    buckets = (((ip,), 20), ((ip, username.strip().lower()), 10))
    with _attempt_lock:
        stamp = time.monotonic()
        cutoff = stamp - _ATTEMPT_WINDOW
        if stamp >= _last_prune + _ATTEMPT_WINDOW:
            for key, stamps in list(_attempts.items()):
                _expire_attempts(stamps, cutoff)
                if not stamps:
                    del _attempts[key]
            _last_prune = stamp
        for key, limit in buckets:
            stamps = _attempts.get(key)
            if stamps is not None:
                _expire_attempts(stamps, cutoff)
            if (len(stamps) if stamps is not None else 0) + _pending.get(key, 0) >= limit:
                raise HTTPException(429, "尝试次数过多，请稍后重试", headers={"Retry-After": "300"})
        for key, _ in buckets:
            _pending[key] = _pending.get(key, 0) + 1
    failed = False
    try:
        yield
    except HTTPException as exc:
        failed = 400 <= exc.status_code < 500
        raise
    finally:
        with _attempt_lock:
            stamp = time.monotonic()
            for key, _ in buckets:
                _pending[key] -= 1
                if not _pending[key]:
                    del _pending[key]
                if failed:
                    _attempts.setdefault(key, deque()).append(stamp)


def _username(value: str) -> str:
    normalized = value.strip().lower()
    if not _USERNAME.fullmatch(normalized):
        raise HTTPException(400, "用户名须为 3–32 位英文字母、数字、下划线或连字符")
    return normalized


def _validate_password(password: str) -> None:
    if not 8 <= len(password) <= 1024:
        raise HTTPException(400, "密码长度须为 8–1024 个字符")


def _new_account(db: Session, username: str, display_name: str, password_hash: str, role: str) -> AuthAccount:
    uid = new_id()
    account = AuthAccount(user_id=uid, username=username, display_name=display_name,
                          password_hash=password_hash, role=role)
    db.add_all([User(id=uid, user_id=uid), account])
    return account


def register_with_invite(db: Session, username: str, password: str, invite_code: str,
                         display_name: str = "") -> AuthAccount:
    username = _username(username)
    _validate_password(password)
    password_hash = hash_password(password)
    db.execute(text("BEGIN IMMEDIATE"))
    if db.scalar(select(AuthAccount.user_id).where(AuthAccount.username == username)) is not None:
        raise HTTPException(409, "用户名已被使用")
    stamp = now()
    redeemed = db.execute(update(AuthInviteCode).where(
        AuthInviteCode.code == invite_code.strip(), AuthInviteCode.is_active,
        AuthInviteCode.used_count < AuthInviteCode.max_uses,
        (AuthInviteCode.expires_at.is_(None) | (AuthInviteCode.expires_at > stamp)),
    ).values(used_count=AuthInviteCode.used_count + 1))
    if redeemed.rowcount != 1:
        raise HTTPException(400, "邀请码无效、已过期或已用完")
    account = _new_account(db, username, display_name.strip() or username, password_hash, "member")
    account.last_login_at = stamp
    db.commit()
    return account


def login(db: Session, username: str, password: str) -> AuthAccount:
    account = db.scalar(select(AuthAccount).where(AuthAccount.username == username.strip().lower()))
    verified = verify_password(password, account.password_hash if account else _DUMMY_HASH)
    if not verified or account is None or not account.is_active:
        raise HTTPException(401, "用户名或密码错误")
    changed = db.execute(update(AuthAccount).where(
        AuthAccount.user_id == account.user_id, AuthAccount.token_version == account.token_version,
        AuthAccount.is_active,
    ).values(last_login_at=now()))
    if changed.rowcount != 1:
        raise HTTPException(401, "用户名或密码错误")
    db.commit()
    return account


def change_password(db: Session, old_password: str, new_password: str) -> None:
    _validate_password(new_password)
    account = db.get(AuthAccount, current_user_id())
    if account is None or not account.is_active:
        raise HTTPException(401, "请先登录")
    if not verify_password(old_password, account.password_hash):
        raise HTTPException(400, "原密码不正确")
    encoded = hash_password(new_password)
    changed = db.execute(update(AuthAccount).where(
        AuthAccount.user_id == account.user_id, AuthAccount.token_version == account.token_version,
        AuthAccount.is_active,
    ).values(password_hash=encoded, token_version=AuthAccount.token_version + 1))
    if changed.rowcount != 1:
        raise HTTPException(409, "账号状态已变更，请重新登录")
    db.commit()


def _reject_placeholder_secrets(settings) -> None:
    checks = (
        ("AUTH_SECRET_KEY", settings.auth_secret_key),
        ("TASK_TOKEN_SECRET", settings.task_token_secret),
        ("ADMIN_PASSWORD", settings.admin_password),
    )
    for name, value in checks:
        cleaned = (value or "").strip()
        if cleaned and cleaned.upper().startswith("CHANGE_ME"):
            raise ValueError(f"检测到未修改的默认占位配置 {name}，请先在 .env 中替换为强随机值后再启动")


def bootstrap_cloud_auth(db: Session) -> None:
    settings = get_settings()
    if not settings.auth_enabled:
        return
    _reject_placeholder_secrets(settings)
    _secret()
    admin = None
    if settings.admin_password:
        username = _username(settings.admin_username)
        if db.scalar(select(AuthAccount.user_id).where(AuthAccount.username == username)) is None:
            _validate_password(settings.admin_password)
            admin = username, hash_password(settings.admin_password)
        db.rollback()
    db.execute(text("BEGIN IMMEDIATE"))
    if admin and db.scalar(select(AuthAccount.user_id).where(AuthAccount.username == admin[0])) is None:
        _new_account(db, admin[0], admin[0], admin[1], "admin")
    code = settings.initial_invite_code.strip()
    if code:
        if len(code) > 64:
            raise ValueError("初始邀请码不能超过 64 个字符")
        db.execute(insert(AuthInviteCode).values(code=code, label="初始邀请码", created_by="system")
                   .on_conflict_do_nothing(index_elements=[AuthInviteCode.code]))
    db.commit()


def today() -> str:
    return date.today().isoformat()


def daily_usage(db: Session, user_id: str) -> dict[str, int]:
    return dict(db.execute(select(AuthDailyUsage.kind, AuthDailyUsage.count).where(
        AuthDailyUsage.user_id == user_id, AuthDailyUsage.date == today(),
    )).tuples().all())


def reserve_daily_usage(db: Session, user_id: str, kind: str, limit: int | None) -> bool:
    if limit is None:
        return True
    if limit <= 0:
        return False
    statement = insert(AuthDailyUsage).values(user_id=user_id, date=today(), kind=kind, count=1)
    statement = statement.on_conflict_do_update(
        index_elements=[AuthDailyUsage.user_id, AuthDailyUsage.date, AuthDailyUsage.kind],
        set_={"count": AuthDailyUsage.count + 1}, where=AuthDailyUsage.count < limit,
    ).returning(AuthDailyUsage.count)
    with Session(db.get_bind()) as reservation:
        count = reservation.scalar(statement)
        reservation.commit()
    return count is not None


def reserve_daily_chat(db: Session, user_id: str, limit: int) -> bool:
    return reserve_daily_usage(db, user_id, "chat", limit)


def check_and_reserve_chat_quota(db: Session) -> None:
    settings = get_settings()
    if not settings.auth_enabled or is_admin():
        return
    if resolve_effective_llm_config().source == "personal":
        return
    user_id = current_user_id()
    chat_limit, _ = current_user_limits()
    limit = settings.member_daily_chat_limit if chat_limit is None else chat_limit
    if not reserve_daily_chat(db, user_id, limit):
        raise HTTPException(429, "今日对话次数已达上限")


def effective_web_limit() -> int | None:
    settings = get_settings()
    if not settings.auth_enabled:
        return settings.web_usage_daily_limit
    if is_admin():
        return None
    _, web_limit = current_user_limits()
    return settings.member_daily_web_limit if web_limit is None else web_limit


def account_payload(account: AuthAccount) -> dict:
    return {name: getattr(account, name) for name in (
        "user_id", "username", "display_name", "avatar_url", "role", "is_active", "created_at", "last_login_at",
    )}


_AVATAR_NAME = re.compile(r"[a-zA-Z0-9_-]+\.(png|jpg|webp)")
_MAX_AVATAR_BYTES = 2 * 1024 * 1024


def avatar_dir() -> Path:
    directory = (ROOT_DIR / "data" / "avatars").resolve()
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _detect_avatar_ext(raw: bytes) -> str | None:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    return None


def _remove_avatar_file(avatar_url: str | None) -> None:
    if not avatar_url:
        return
    name = avatar_url.rsplit("/", 1)[-1]
    if not _AVATAR_NAME.fullmatch(name):
        return
    target = (avatar_dir() / name).resolve()
    if target.parent == avatar_dir() and target.is_file():
        target.unlink(missing_ok=True)


def save_user_avatar(db: Session, raw: bytes) -> AuthAccount:
    if not raw:
        raise HTTPException(400, "请选择头像图片")
    if len(raw) > _MAX_AVATAR_BYTES:
        raise HTTPException(400, "头像图片不能超过 2 MB")
    ext = _detect_avatar_ext(raw)
    if ext is None:
        raise HTTPException(400, "仅支持 PNG、JPG 或 WEBP 格式的头像图片")
    account = db.get(AuthAccount, current_user_id())
    if account is None or not account.is_active:
        raise HTTPException(401, "请先登录")
    filename = f"{account.user_id}_{secrets.token_hex(6)}.{ext}"
    target = avatar_dir() / filename
    with NamedTemporaryFile(dir=avatar_dir(), prefix=".avatar-", delete=False) as handle:
        temp = Path(handle.name)
        handle.write(raw)
    temp.replace(target)
    old_url = account.avatar_url
    account.avatar_url = f"/api/auth/avatar/{filename}"
    db.commit()
    _remove_avatar_file(old_url)
    return account


def delete_user_avatar(db: Session) -> AuthAccount:
    account = db.get(AuthAccount, current_user_id())
    if account is None or not account.is_active:
        raise HTTPException(401, "请先登录")
    old_url = account.avatar_url
    account.avatar_url = None
    db.commit()
    _remove_avatar_file(old_url)
    return account


def update_profile(db: Session, *, username: str | None = None, display_name: str | None = None) -> AuthAccount:
    account = db.get(AuthAccount, current_user_id())
    if account is None or not account.is_active:
        raise HTTPException(401, "请先登录")
    if username is not None:
        normalized = _username(username)
        if normalized != account.username:
            exists = db.scalar(select(AuthAccount.user_id).where(AuthAccount.username == normalized))
            if exists is not None:
                raise HTTPException(409, "用户名已被使用")
            account.username = normalized
    if display_name is not None:
        cleaned = display_name.strip()
        if not cleaned:
            raise HTTPException(400, "显示昵称不能为空")
        account.display_name = cleaned
    db.commit()
    return account


def resolve_avatar_file(filename: str) -> Path:
    if not _AVATAR_NAME.fullmatch(filename):
        raise HTTPException(404, "头像不存在")
    target = (avatar_dir() / filename).resolve()
    if target.parent != avatar_dir() or not target.is_file():
        raise HTTPException(404, "头像不存在")
    return target


def quota_payload(account: AuthAccount, usage: dict[str, int]) -> dict:
    settings = get_settings()
    chat, web = account.daily_chat_limit, account.daily_web_limit
    return {
        "daily_chat_used": usage.get("chat", 0),
        "daily_chat_limit": None if account.role == "admin" else (
            settings.member_daily_chat_limit if chat is None else chat),
        "daily_web_used": usage.get("web", 0),
        "daily_web_limit": None if account.role == "admin" else (
            settings.member_daily_web_limit if web is None else web),
    }


def session_payload(db: Session, account: AuthAccount | None) -> dict:
    return {
        "auth_enabled": get_settings().auth_enabled, "authenticated": account is not None,
        "user": account_payload(account) if account is not None else None,
        "quota": quota_payload(account, daily_usage(db, account.user_id)) if account is not None else None,
    }


def auth_status_payload(db: Session, cookie_token: str | None) -> dict:
    account = session_account(db, cookie_token) if get_settings().auth_enabled else None
    return session_payload(db, account)
