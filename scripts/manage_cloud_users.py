"""MindNook 云端运维 CLI：在服务器或容器内直接签发邀请码、查看账号或重置密码。"""
from __future__ import annotations

import argparse
from datetime import timedelta
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MindNook 云端账号应急管理工具")
    sub = parser.add_subparsers(dest="command", required=True)

    inv = sub.add_parser("create-invite", help="签发内测邀请码")
    inv.add_argument("--code", default=None, help="自定义邀请码（留空随机生成）")
    inv.add_argument("--label", default="", help="邀请码备注")
    inv.add_argument("--max-uses", type=int, default=10, help="最大可用次数")
    inv.add_argument("--days", type=int, default=None, help="有效天数（留空永久）")

    sub.add_parser("list-users", help="列出全部账号与用量")

    rst = sub.add_parser("reset-password", help="重置指定用户名密码")
    rst.add_argument("username", help="要重置密码的用户名")
    rst.add_argument("new_password", help="新密码（至少 8 位）")

    args = parser.parse_args(argv)

    from sqlalchemy import select
    from app import db
    from app.models.auth_models import AuthAccount
    from app.models import now
    from app.services.platform import auth_admin, auth_context

    db.init_db()
    with db.SessionLocal() as session:
        if args.command == "create-invite":
            expires = now() + timedelta(days=args.days) if args.days else None
            with auth_context.bind_user_context("cli-ops", "admin"):
                created = auth_admin.create_invite(
                    session,
                    code=args.code,
                    label=args.label,
                    max_uses=args.max_uses,
                    expires_at=expires,
                )
            print(f"邀请码已创建: {created['code']} (max_uses={created['max_uses']})")
            return 0

        if args.command == "list-users":
            rows = auth_admin.overview(session)["users"]
            for row in rows:
                status = "启用" if row["is_active"] else "停用"
                print(
                    f"{row['username']} ({row['role']}, {status}) "
                    f"docs={row['documents_count']} chats={row['sessions_count']} "
                    f"today_chat={row['daily_chat_used']}/{row['daily_chat_limit'] or '∞'}"
                )
            return 0

        if args.command == "reset-password":
            if len(args.new_password) < 8:
                raise SystemExit("新密码长度至少 8 位")
            account = session.scalar(
                select(AuthAccount).where(AuthAccount.username == args.username.strip().lower())
            )
            if account is None:
                raise SystemExit(f"未找到账号：{args.username}")
            with auth_context.bind_user_context("cli-ops", "admin"):
                auth_admin.update_user(session, account.user_id, {"new_password": args.new_password})
            print(f"已重置 {account.username} 的密码并吊销旧登录态。")
            return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
