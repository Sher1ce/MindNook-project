"""Encrypted per-user provider credentials and request-scoped provider selection."""

import base64
import binascii
import hmac
import logging
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from threading import Lock
from typing import Literal
from urllib.parse import urlsplit

from sqlalchemy import delete, text
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from ...config import Settings, get_settings
from ...models.auth_models import AuthAccount, AuthUserSecret
from ...models.base import now
from .auth_context import bind_user_context, bound_user_llm_override, current_user_id, has_bound_user_llm_override, is_admin

Source = Literal["personal", "shared", "none"]
_NONCE_SIZE = 16
_TAG_SIZE = 32
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class UserLLMOverride:
    api_key: str = field(default="", repr=False)
    base_url: str = ""
    model: str = ""
    fast_model: str = ""
    vision_model: str = ""
    tavily_api_key: str = field(default="", repr=False)
    configured: bool = False
    tavily_configured: bool = False


@dataclass(frozen=True)
class EffectiveLLMConfig:
    source: Source
    api_key: str = field(repr=False)
    base_url: str
    model: str
    fast_model: str
    vision_model: str
    tavily_api_key: str = field(repr=False)
    tavily_source: Source
    pin_public_endpoint: bool = False


def _derive_keys(scope: bytes) -> tuple[bytes, bytes]:
    from .auth_service import _secret

    root = _secret()
    prefix = b"mindnook/user-llm/v1/"
    return (hmac.digest(root, prefix + b"enc\0" + scope, "sha256"),
            hmac.digest(root, prefix + b"mac\0" + scope, "sha256"))


def _xor_keystream(key: bytes, nonce: bytes, value: bytes) -> bytes:
    stream = b"".join(
        hmac.digest(key, nonce + counter.to_bytes(8, "big"), "sha256")
        for counter in range((len(value) + 31) // 32)
    )
    return bytes(a ^ b for a, b in zip(value, stream))


def encrypt_secret(value: str, *, scope: bytes = b"") -> str:
    enc_key, mac_key = _derive_keys(scope)
    nonce = secrets.token_bytes(_NONCE_SIZE)
    payload = nonce + _xor_keystream(enc_key, nonce, value.encode("utf-8"))
    tag = hmac.digest(mac_key, payload, "sha256")
    return "v1:" + base64.urlsafe_b64encode(payload + tag).decode("ascii")


def decrypt_secret(value: str, *, scope: bytes = b"") -> str:
    if not value.startswith("v1:"):
        raise ValueError("Invalid provider secret version")
    encoded = value[3:]
    try:
        raw = base64.b64decode(encoded, altchars=b"-_", validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Invalid provider secret encoding") from exc
    if len(raw) < _NONCE_SIZE + _TAG_SIZE or base64.urlsafe_b64encode(raw).decode("ascii") != encoded:
        raise ValueError("Invalid provider secret encoding")
    payload, tag = raw[:-_TAG_SIZE], raw[-_TAG_SIZE:]
    enc_key, mac_key = _derive_keys(scope)
    if not hmac.compare_digest(tag, hmac.digest(mac_key, payload, "sha256")):
        raise ValueError("Invalid provider secret authentication")
    return _xor_keystream(enc_key, payload[:_NONCE_SIZE], payload[_NONCE_SIZE:]).decode("utf-8")


def get_user_secret(db: Session, user_id: str) -> AuthUserSecret | None:
    return db.get(AuthUserSecret, user_id)


def _secret_scope(user_id: str, column: str) -> bytes:
    return column.encode("ascii") + b"\0" + user_id.encode("utf-8")


def uses_custom_cloud_url(settings: Settings, base_url: str) -> bool:
    return bool(settings.auth_enabled and not is_admin() and base_url
                and base_url.rstrip("/") != settings.deepseek_base_url.rstrip("/"))


def _validate_endpoint(base_url: str, settings: Settings) -> None:
    try:
        address = urlsplit(base_url)
        if (any(char.isspace() or ord(char) < 32 for char in base_url) or "\\" in base_url
                or address.scheme not in {"http", "https"} or not address.hostname
                or address.username is not None or address.query or address.fragment
                or address.port == 0):
            raise ValueError
    except ValueError as exc:
        raise ValueError("请输入有效的模型 API 地址") from exc
    if uses_custom_cloud_url(settings, base_url) and address.scheme != "https":
        raise ValueError("云端个人模型 API 地址必须使用 HTTPS")


def save_user_secret(
    db: Session, user_id: str, *, api_key: str | None = None, clear_api_key: bool = False,
    base_url: str | None = None, model: str | None = None, fast_model: str | None = None,
    vision_model: str | None = None, tavily_api_key: str | None = None, clear_tavily_key: bool = False,
) -> None:
    settings = get_settings()
    fields = {
        key: value.strip() for key, value in {
            "deepseek_base_url": base_url, "deepseek_model": model,
            "deepseek_fast_model": fast_model, "vision_model": vision_model,
        }.items() if value is not None
    }
    if fields.get("deepseek_base_url"):
        _validate_endpoint(fields["deepseek_base_url"], settings)
    for column, value, clear in (
        ("deepseek_api_key_enc", api_key, clear_api_key),
        ("tavily_api_key_enc", tavily_api_key, clear_tavily_key),
    ):
        if clear:
            fields[column] = ""
        elif value and value.strip():
            fields[column] = encrypt_secret(value.strip(), scope=_secret_scope(user_id, column))
    if not fields:
        return
    if settings.auth_enabled:
        # Serialize with account deletion so a stale request cannot recreate secrets.
        db.execute(text("BEGIN IMMEDIATE"))
        account = db.get(AuthAccount, user_id)
        if account is None or not account.is_active:
            raise LookupError("用户不存在或已停用")
    statement = insert(AuthUserSecret).values(user_id=user_id, **fields, updated_at=now())
    db.execute(statement.on_conflict_do_update(
        index_elements=[AuthUserSecret.user_id],
        set_={key: statement.excluded[key] for key in (*fields, "updated_at")},
    ))


def delete_user_secret(db: Session, user_id: str) -> None:
    db.execute(delete(AuthUserSecret).where(AuthUserSecret.user_id == user_id))


def _read_key(row: AuthUserSecret, column: str) -> str:
    value = getattr(row, column)
    if not value:
        return ""
    try:
        return decrypt_secret(value, scope=_secret_scope(row.user_id, column))
    except ValueError:
        _LOG.warning("Stored provider credential failed authentication: %s", column)
        return ""


def build_user_llm_override(db: Session, user_id: str) -> UserLLMOverride | None:
    row = get_user_secret(db, user_id)
    if row is None:
        return None
    return UserLLMOverride(
        api_key=_read_key(row, "deepseek_api_key_enc"),
        base_url=row.deepseek_base_url,
        model=row.deepseek_model,
        fast_model=row.deepseek_fast_model,
        vision_model=row.vision_model,
        tavily_api_key=_read_key(row, "tavily_api_key_enc"),
        configured=bool(row.deepseek_api_key_enc),
        tavily_configured=bool(row.tavily_api_key_enc),
    )


class RequestLLMOverride:
    """Share one lazy credential read across the request and its copied contexts."""

    def __init__(self, user_id: str):
        self._user_id = user_id
        self._lock = Lock()
        self._loaded = False
        self._override: UserLLMOverride | None = None

    def __call__(self) -> UserLLMOverride | None:
        from ...db import SessionLocal

        with self._lock:
            if not self._loaded:
                with SessionLocal() as db:
                    self._override = build_user_llm_override(db, self._user_id)
                self._loaded = True
            return self._override


@contextmanager
def bind_worker_llm_context(db: Session, user_id: str) -> Iterator[None]:
    """Restore provider credentials for worker entry points that bind only an owner ID."""
    if current_user_id() != user_id or has_bound_user_llm_override():
        yield
        return
    settings = get_settings()
    account = db.get(AuthAccount, user_id) if settings.auth_enabled else None
    override = None
    if not settings.auth_enabled or (account is not None and account.is_active):
        override = build_user_llm_override(db, user_id)
    role = account.role if account is not None and account.is_active else "member"
    with bind_user_context(user_id, role, llm_override=lambda: override):
        yield


def resolve_effective_llm_config(settings: Settings | None = None) -> EffectiveLLMConfig:
    settings = settings if settings is not None else get_settings()
    personal = bound_user_llm_override() or UserLLMOverride()
    allow_shared = not settings.auth_enabled or is_admin() or settings.allow_shared_llm_fallback
    source: Source = "none"
    key = personal.api_key.strip()
    base_url = settings.deepseek_base_url
    model, fast_model = settings.deepseek_model, settings.deepseek_fast_model.strip()
    vision_model = settings.vision_model.strip()
    if key:
        source = "personal"
        base_url = personal.base_url or base_url
        model, fast_model = personal.model or model, personal.fast_model or fast_model
        vision_model = personal.vision_model or vision_model
    elif allow_shared and (key := settings.deepseek_api_key.strip()):
        source = "shared"

    tavily_source: Source = "none"
    tavily = personal.tavily_api_key.strip()
    if tavily:
        tavily_source = "personal"
    elif allow_shared and (tavily := settings.tavily_api_key.strip()):
        tavily_source = "shared"
    return EffectiveLLMConfig(
        source, key, base_url, model, fast_model, vision_model, tavily, tavily_source,
        pin_public_endpoint=source == "personal" and uses_custom_cloud_url(settings, base_url),
    )
