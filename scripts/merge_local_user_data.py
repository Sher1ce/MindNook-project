"""Non-destructive migration script: merge local MindNook study.db & uploads into one cloud user."""

from __future__ import annotations

import argparse
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

SKIP_TABLES = {
    "users",
    "user_settings",
    "user_llm_secrets",
    "auth_accounts",
    "auth_invite_codes",
    "auth_daily_usage",
    "auth_user_secrets",
    "auth_sessions",
    "user_feedback",
    "idempotent_requests",
    "daily_quotes",
}


def _table_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')]


def _table_names(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )
    return [row[0] for row in rows]


def _copy_uploads(source_uploads: Path | None, target_uploads: Path | None) -> tuple[int, int]:
    if not source_uploads or not target_uploads or not source_uploads.exists():
        return 0, 0
    copied = 0
    skipped = 0
    for src in source_uploads.rglob("*"):
        if not src.is_file():
            continue
        rel = src.relative_to(source_uploads)
        dst = target_uploads / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            skipped += 1
        else:
            shutil.copy2(src, dst)
            copied += 1
    return copied, skipped


def merge_user_data(
    source_db: Path,
    target_db: Path,
    username: str = "admin",
    source_uploads: Path | None = None,
    target_uploads: Path | None = None,
) -> dict[str, object]:
    if not source_db.exists():
        raise FileNotFoundError(f"Source DB not found: {source_db}")
    if not target_db.exists():
        raise FileNotFoundError(f"Target DB not found: {target_db}")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = target_db.with_name(f"{target_db.name}.pre-merge-{stamp}.bak")
    shutil.copy2(target_db, backup_path)

    src = sqlite3.connect(str(source_db))
    dst = sqlite3.connect(str(target_db))
    inserted_by_table: dict[str, int] = {}
    try:
        dst_tables_set = set(_table_names(dst))
        if "auth_accounts" in dst_tables_set:
            user_row = dst.execute("SELECT user_id FROM auth_accounts WHERE username = ?", (username,)).fetchone()
            if user_row is None:
                existing = [r[0] for r in dst.execute("SELECT username FROM auth_accounts ORDER BY username")]
                raise ValueError(f"User '{username}' not found in auth_accounts. Existing users: {existing}")
            target_user_id = user_row[0]
        else:
            user_row = dst.execute("SELECT user_id FROM users LIMIT 1").fetchone()
            if user_row is None:
                raise ValueError("No auth_accounts or users row found in target DB.")
            target_user_id = user_row[0]

        src_tables = set(_table_names(src))
        dst_tables = _table_names(dst)
        dst.execute("PRAGMA foreign_keys = OFF")
        with dst:
            for table in dst_tables:
                if table in SKIP_TABLES or table.startswith("chunk_fts") or table not in src_tables:
                    continue
                src_cols = _table_columns(src, table)
                dst_cols = set(_table_columns(dst, table))
                shared = [col for col in src_cols if col in dst_cols]
                if not shared:
                    continue
                uid_idx = shared.index("user_id") if "user_id" in shared else -1
                quoted_cols = ", ".join(f'"{c}"' for c in shared)
                placeholders = ", ".join("?" for _ in shared)
                rows = src.execute(f'SELECT {quoted_cols} FROM "{table}"').fetchall()
                if not rows:
                    continue
                payload = []
                for row in rows:
                    if uid_idx >= 0:
                        items = list(row)
                        items[uid_idx] = target_user_id
                        payload.append(tuple(items))
                    else:
                        payload.append(row)
                before = dst.total_changes
                dst.executemany(
                    f'INSERT OR IGNORE INTO "{table}" ({quoted_cols}) VALUES ({placeholders})',
                    payload,
                )
                inserted = dst.total_changes - before
                if inserted > 0:
                    inserted_by_table[table] = inserted
            if "chunk_fts" in set(dst_tables):
                dst.execute("INSERT INTO chunk_fts(chunk_fts) VALUES('rebuild')")
        dst.execute("PRAGMA foreign_keys = ON")
    finally:
        src.close()
        dst.close()

    copied_files, skipped_files = _copy_uploads(source_uploads, target_uploads)
    return {
        "backup": str(backup_path),
        "username": username,
        "target_user_id": target_user_id,
        "inserted_by_table": inserted_by_table,
        "copied_files": copied_files,
        "skipped_files": skipped_files,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge local MindNook DB & uploads into a cloud user.")
    parser.add_argument("--source-db", required=True, type=Path)
    parser.add_argument("--target-db", required=True, type=Path)
    parser.add_argument("--username", default="admin")
    parser.add_argument("--source-uploads", type=Path, default=None)
    parser.add_argument("--target-uploads", type=Path, default=None)
    args = parser.parse_args()

    result = merge_user_data(
        source_db=args.source_db,
        target_db=args.target_db,
        username=args.username,
        source_uploads=args.source_uploads,
        target_uploads=args.target_uploads,
    )
    print(f"[OK] Backup created: {result['backup']}")
    print(f"[OK] Merged into user '{result['username']}' (id={result['target_user_id']})")
    for table, count in sorted(result["inserted_by_table"].items()):
        print(f"  + {table}: {count} rows")
    print(f"[OK] Uploads copied={result['copied_files']}, skipped_existing={result['skipped_files']}")


if __name__ == "__main__":
    main()
