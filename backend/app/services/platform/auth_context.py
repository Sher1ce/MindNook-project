"""Request and worker ownership for cloud mode."""
from __future__ import annotations

import re
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Callable, Iterator

from fastapi import HTTPException

from ...config import get_settings

if TYPE_CHECKING:
    from .user_llm_secrets import UserLLMOverride

_identity: ContextVar[tuple[str, str, int | None, int | None] | None] = ContextVar(
    "auth_identity", default=None,
)
_USER_SLUG = re.compile(r"[A-Za-z0-9_-]{1,64}")
_user_llm_override: ContextVar[UserLLMOverride | Callable[[], UserLLMOverride | None] | None] = ContextVar(
    "user_llm_override", default=None,
)


def bound_user_id() -> str | None:
    identity = _identity.get()
    return identity[0] if identity else None


def bound_user_llm_override() -> UserLLMOverride | None:
    override = _user_llm_override.get()
    return override() if callable(override) else override


def has_bound_user_llm_override() -> bool:
    return _user_llm_override.get() is not None


@contextmanager
def bind_user_llm_context(
    override: UserLLMOverride | Callable[[], UserLLMOverride | None] | None,
) -> Iterator[None]:
    token = _user_llm_override.set(override)
    try:
        yield
    finally:
        _user_llm_override.reset(token)


def current_user_id(*, allow_default: bool = False) -> str:
    user_id = bound_user_id()
    if user_id is not None:
        return user_id
    settings = get_settings()
    if settings.auth_enabled and not allow_default:
        raise HTTPException(401, "请先登录")
    return settings.default_user_id


def current_user_role() -> str:
    identity = _identity.get()
    if not get_settings().auth_enabled:
        return "admin"
    return identity[1] if identity else "anonymous"


def current_user_limits() -> tuple[int | None, int | None]:
    identity = _identity.get()
    return (identity[2], identity[3]) if identity else (None, None)


def is_admin() -> bool:
    return current_user_role() == "admin"


def require_admin() -> None:
    if not is_admin():
        raise HTTPException(403, "仅管理员可执行此操作")


def safe_user_slug(user_id: str) -> str:
    if not _USER_SLUG.fullmatch(user_id):
        raise ValueError("无效的用户 ID")
    return user_id


@contextmanager
def bind_user_context(
    user_id: str, role: str = "member", *, chat_limit: int | None = None,
    web_limit: int | None = None, llm_override: UserLLMOverride | Callable[[], UserLLMOverride | None] | None = None,
) -> Iterator[None]:
    token = _identity.set((user_id, role, chat_limit, web_limit))
    try:
        with bind_user_llm_context(llm_override):
            yield
    finally:
        _identity.reset(token)
