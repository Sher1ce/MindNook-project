"""Cloud authentication tables registered by app.db."""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .base import Base, Created, Identity, Owned, now


class AuthAccount(Base):
    __tablename__ = "auth_accounts"

    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(64))
    avatar_url: Mapped[str | None] = mapped_column(String(300), default=None)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="member")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=1)
    daily_chat_limit: Mapped[int | None] = mapped_column(Integer)
    daily_web_limit: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)


class AuthInviteCode(Base):
    __tablename__ = "auth_invite_codes"

    code: Mapped[str] = mapped_column(String(64), primary_key=True)
    label: Mapped[str] = mapped_column(String(100), default="")
    max_uses: Mapped[int] = mapped_column(Integer, default=10)
    used_count: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())


class AuthDailyUsage(Base):
    __tablename__ = "auth_daily_usage"

    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    date: Mapped[str] = mapped_column(String(10), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)


class AuthUserSecret(Base):
    __tablename__ = "auth_user_secrets"

    user_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    deepseek_api_key_enc: Mapped[str] = mapped_column(Text, default="")
    deepseek_base_url: Mapped[str] = mapped_column(String(300), default="")
    deepseek_model: Mapped[str] = mapped_column(String(120), default="")
    deepseek_fast_model: Mapped[str] = mapped_column(String(120), default="")
    vision_model: Mapped[str] = mapped_column(String(120), default="")
    tavily_api_key_enc: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: now())


class UserFeedback(Identity, Owned, Created, Base):
    __tablename__ = "user_feedback"

    username: Mapped[str] = mapped_column(String(64))
    category: Mapped[str] = mapped_column(String(64))
    content: Mapped[str] = mapped_column(Text)
    page_path: Mapped[str] = mapped_column(String(2048), default="")
    images_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="open", server_default="open")

    @classmethod
    def submit(cls, db: Session, user_id: str, *, category: str, content: str,
               page_path: str, images: list[str]):
        account = db.get(AuthAccount, user_id)
        feedback = cls(
            user_id=user_id, username=account.username if account else user_id,
            category=category, content=content, page_path=page_path, images_json=images,
        )
        db.add(feedback)
        db.commit()
        return feedback

    @classmethod
    def newest_first(cls, db: Session):
        return db.scalars(select(cls).order_by(cls.created_at.desc(), cls.id.desc())).all()

    @classmethod
    def update_status(cls, db: Session, feedback_id: str, status: str):
        feedback = db.get(cls, feedback_id)
        if feedback is not None:
            feedback.status = status
            db.commit()
        return feedback
