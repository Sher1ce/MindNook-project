"""教域：考试 schema 幂等升级/回滚；只改 schema，不改旧作答内容。"""
import re

from sqlalchemy import inspect, text

ATTEMPT_COLUMNS = {
    "mode": "VARCHAR(20) NOT NULL DEFAULT 'normal'",
    "time_limit_seconds": "INTEGER", "started_at": "DATETIME",
    "submitted_mode": "VARCHAR(20)", "timeout_unanswered": "INTEGER NOT NULL DEFAULT 0",
    "draft_json": "JSON NOT NULL DEFAULT '{}'", "judging_token": "VARCHAR(36)",
    "version": "INTEGER NOT NULL DEFAULT 0",
    "status": "VARCHAR(20) NOT NULL DEFAULT 'submitted'",
    "contract_version": "INTEGER NOT NULL DEFAULT 0",
    "activity_kind": "VARCHAR(20) NOT NULL DEFAULT 'legacy'",
    "timing_choice": "VARCHAR(20)", "deadline_at": "DATETIME",
    "finalized_at": "DATETIME", "draft_saved_at": "DATETIME",
    "question_snapshot": "JSON", "grading_state": "VARCHAR(20) NOT NULL DEFAULT 'complete'",
    "lease_expires_at": "DATETIME", "revealed_at": "DATETIME", "start_key": "VARCHAR(200)",
}
INDEXES = (
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_exam_active_user ON quiz_attempts(user_id) "
    "WHERE status='in_progress' AND contract_version=1",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_exam_start_key ON quiz_attempts(user_id,start_key)",
    "CREATE INDEX IF NOT EXISTS ix_exam_expiry ON quiz_attempts(status,deadline_at)",
)


def _rebuild_nullable(connection, *, nullable):
    columns = inspect(connection).get_columns("quiz_attempts")
    if all(c["nullable"] == nullable for c in columns if c["name"] in {"score", "submitted_at"}):
        return
    ddl = connection.scalar(text("SELECT sql FROM sqlite_master WHERE type='table' AND name='quiz_attempts'"))
    indexes = list(connection.scalars(text(
        "SELECT sql FROM sqlite_master WHERE tbl_name='quiz_attempts' AND type IN ('index','trigger') AND sql IS NOT NULL")))
    temporary = "quiz_attempts_exam_upgrade"
    ddl = re.sub(r'(?i)(CREATE TABLE\s+)(?:"quiz_attempts"|quiz_attempts)', rf'\1{temporary}', ddl, count=1)
    for name in ("score", "submitted_at"):
        pattern = rf'(?i)(\b{name}\s+\w+)(\s+NOT NULL)?'
        ddl = re.sub(pattern, r'\1' + ("" if nullable else " NOT NULL"), ddl, count=1)
    connection.exec_driver_sql(ddl)
    names = ",".join('"' + c["name"] + '"' for c in columns)
    connection.exec_driver_sql(f"INSERT INTO {temporary} ({names}) SELECT {names} FROM quiz_attempts")
    connection.exec_driver_sql("DROP TABLE quiz_attempts")
    connection.exec_driver_sql(f"ALTER TABLE {temporary} RENAME TO quiz_attempts")
    for index in indexes:
        connection.exec_driver_sql(index)


def migrate_exam_schema(engine, *, reset=False):
    """事务化 ALTER；旧非空列仅在必要时重建。异常回滚整个 schema 变更。

    reset 仅允许没有 v1 考试事实的数据库；有新事实时使用一致备份恢复，拒绝静默丢数据。
    调用者必须提供独占写入窗口；应用启动、离线副本和临时测试库可调用。
    """
    if engine.dialect.name != "sqlite":
        raise RuntimeError("考试迁移当前仅支持 SQLite")
    with engine.connect() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            present = {c["name"] for c in inspect(connection).get_columns("quiz_attempts")}
            if reset:
                if "contract_version" in present and connection.scalar(text(
                    "SELECT count(*) FROM quiz_attempts WHERE contract_version=1")):
                    raise ValueError("存在考试事实，禁止有损回滚；请恢复一致备份")
                for name in ("uq_exam_active_user", "uq_exam_start_key", "ix_exam_expiry"):
                    connection.exec_driver_sql(f"DROP INDEX IF EXISTS {name}")
                for name in reversed(ATTEMPT_COLUMNS):
                    if name in present:
                        connection.exec_driver_sql(f"ALTER TABLE quiz_attempts DROP COLUMN {name}")
                if "activity_kind" in {c["name"] for c in inspect(connection).get_columns("quizzes")}:
                    connection.exec_driver_sql("ALTER TABLE quizzes DROP COLUMN activity_kind")
                _rebuild_nullable(connection, nullable=False)
            else:
                for name, definition in ATTEMPT_COLUMNS.items():
                    if name not in present:
                        connection.exec_driver_sql(f"ALTER TABLE quiz_attempts ADD COLUMN {name} {definition}")
                if "activity_kind" not in {c["name"] for c in inspect(connection).get_columns("quizzes")}:
                    connection.exec_driver_sql("ALTER TABLE quizzes ADD COLUMN activity_kind VARCHAR(20)")
                _rebuild_nullable(connection, nullable=True)
                for statement in INDEXES:
                    connection.exec_driver_sql(statement)
            if connection.exec_driver_sql("PRAGMA foreign_key_check").first():
                raise ValueError("考试迁移外键检查失败")
            if connection.exec_driver_sql("PRAGMA integrity_check").scalar() != "ok":
                raise ValueError("考试迁移完整性检查失败")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
