"""Cloud authentication and account administration API."""
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from ...db import get_db
from ...schemas import OK
from ...services.platform import auth_admin, auth_service
from ...services.platform.auth_context import require_admin

router = APIRouter(prefix="/auth", tags=["账号"])
Db = Annotated[Session, Depends(get_db)]


def _admin():
    auth_service.require_cloud()
    require_admin()


class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=1024)


class RegisterIn(LoginIn):
    invite_code: str = Field(max_length=64)
    display_name: str = Field(default="", max_length=64)


class PasswordIn(BaseModel):
    old_password: str = Field(max_length=1024)
    new_password: str = Field(max_length=1024)


class ProfilePatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str | None = Field(default=None, min_length=3, max_length=32)
    display_name: str | None = Field(default=None, min_length=1, max_length=64)


class InviteIn(BaseModel):
    code: str | None = Field(default=None, max_length=64)
    label: str = Field(default="", max_length=100)
    max_uses: int = Field(default=10, ge=1)
    expires_at: datetime | None = None


class InvitePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expires_at: datetime | None = None
    max_uses: int | None = Field(default=None, ge=1)
    is_active: bool | None = None


class AccountPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=64)
    role: Literal["admin", "member"] | None = None
    is_active: bool | None = None
    daily_chat_limit: int | None = Field(default=None, ge=1, le=10000)
    daily_web_limit: int | None = Field(default=None, ge=0, le=10000)
    new_password: str | None = Field(default=None, min_length=8, max_length=1024)


@router.get("/status")
def status(request: Request, response: Response, db: Db):
    response.headers["Cache-Control"] = "no-store"
    return auth_service.auth_status_payload(db, request.cookies.get(auth_service.COOKIE_NAME))


@router.post("/register")
def register(body: RegisterIn, request: Request, response: Response, db: Db):
    auth_service.require_cloud()
    with auth_service.credential_attempt(request, body.username):
        account = auth_service.register_with_invite(db, **body.model_dump())
    auth_service.set_session_cookie(response, account)
    return auth_service.session_payload(db, account)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Db):
    auth_service.require_cloud()
    with auth_service.credential_attempt(request, body.username):
        account = auth_service.login(db, body.username, body.password)
    auth_service.set_session_cookie(response, account)
    return auth_service.session_payload(db, account)


@router.post("/logout", response_model=OK)
def logout(request: Request, response: Response, db: Db):
    auth_service.require_cloud()
    auth_service.revoke_session(db, request.cookies.get(auth_service.COOKIE_NAME))
    auth_service.clear_session_cookie(response)
    return OK()


@router.post("/password", response_model=OK)
def password(body: PasswordIn, response: Response, db: Db):
    auth_service.require_cloud()
    auth_service.change_password(db, body.old_password, body.new_password)
    auth_service.clear_session_cookie(response)
    return OK()


@router.post("/avatar")
async def upload_avatar(db: Db, file: UploadFile = File(...)):
    auth_service.require_cloud()
    raw = await file.read(2 * 1024 * 1024 + 1)
    account = auth_service.save_user_avatar(db, raw)
    return auth_service.account_payload(account)


@router.delete("/avatar")
def remove_avatar(db: Db):
    auth_service.require_cloud()
    account = auth_service.delete_user_avatar(db)
    return auth_service.account_payload(account)


@router.patch("/profile")
def update_profile(body: ProfilePatchIn, db: Db):
    auth_service.require_cloud()
    account = auth_service.update_profile(db, username=body.username, display_name=body.display_name)
    return auth_service.account_payload(account)


@router.get("/avatar/{filename}")
def get_avatar(filename: str):
    auth_service.require_cloud()
    path = auth_service.resolve_avatar_file(filename)
    return FileResponse(path, headers={"Cache-Control": "public, max-age=86400"})


@router.get("/invites", dependencies=[Depends(_admin)])
def invites(db: Db):
    return auth_admin.list_invites(db)


@router.post("/invites", dependencies=[Depends(_admin)])
def create_invite(body: InviteIn, db: Db):
    return auth_admin.create_invite(db, **body.model_dump())


@router.patch("/invites/{code}", dependencies=[Depends(_admin)])
def update_invite(code: str, body: InvitePatch, db: Db):
    return auth_admin.update_invite(db, code, updates=body.model_dump(exclude_unset=True))


@router.delete("/invites/{code}", dependencies=[Depends(_admin)], response_model=OK)
def delete_invite(code: str, db: Db):
    auth_admin.revoke_invite(db, code)
    return OK()


@router.get("/users", dependencies=[Depends(_admin)])
def users(db: Db):
    return auth_admin.list_users(db)


@router.patch("/users/{user_id}", dependencies=[Depends(_admin)])
def update_user(user_id: str, body: AccountPatch, db: Db):
    changes = body.model_dump(exclude_unset=True)
    if any(name in changes and changes[name] is None for name in ("display_name", "role", "is_active", "new_password")):
        raise HTTPException(400, "显示名称、角色、启用状态和新密码不能为空")
    return auth_admin.update_user(db, user_id, changes)


@router.delete("/users/{user_id}", dependencies=[Depends(_admin)], response_model=OK)
def delete_user(user_id: str, db: Db):
    auth_admin.delete_user(db, user_id)
    return OK()


@router.get("/admin/overview", dependencies=[Depends(_admin)])
def overview(db: Db):
    return auth_admin.overview(db)
