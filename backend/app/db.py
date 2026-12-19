import logging
from datetime import datetime
from types import SimpleNamespace

from fastapi import HTTPException, Request

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import NoSuchTableError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from .config import get_settings
from .models import auth_models  # noqa: F401 — register cloud auth metadata before create_all
from .models import Base, User
from .models import category_models  # noqa: F401 — register the 资 domain metadata before create_all
from .models import curation_models  # noqa: F401 — register immutable curation history
from .models import memory_models  # noqa: F401 — register four-tier learner memory bank
from .models import wisdom_models  # noqa: F401 — register S1-A wisdom hub metadata before create_all

def migrate_b1_schema(target_engine):
    """Idempotent schema-only migration; can be run against an explicit DB copy.

    Old source constraints and NOT NULL correctness require a SQLite table rebuild.
    Evidence IDs, values and timestamps survive; missing independence stays NULL.
    History import is explicit via knowledge_evidence.recompute_all(session, user).
    """
    from sqlalchemy import MetaData
    from sqlalchemy.schema import CreateIndex, CreateTable
    from .models import KnowledgeEvidence
    if target_engine.dialect.name != "sqlite":
        return
    with target_engine.begin() as connection:
        for column, definition in (
            ("legacy_understanding_status", "VARCHAR(20)"),
            ("calibrated", "BOOLEAN NOT NULL DEFAULT 0"),
            ("explained_at", "DATETIME"), ("status_reason", "TEXT"), ("status_request_key", "VARCHAR(64)"),
        ):
            present = {r[1] for r in connection.execute(text("PRAGMA table_info(knowledge_points)"))}
            if column not in present:
                connection.execute(text(f"ALTER TABLE knowledge_points ADD COLUMN {column} {definition}"))
        connection.execute(text("""
            UPDATE knowledge_points SET legacy_understanding_status=understanding_status,
                calibrated=CASE WHEN understanding_status='未接触' AND wrong_count=0 AND review_count=0 THEN 1 ELSE 0 END,
                understanding_status='没接触过'
            WHERE understanding_status NOT IN ('没接触过','见过','能跟做','能独立做','熟练稳定','能讲明白')
        """))
        cols = {r[1] for r in connection.execute(text("PRAGMA table_info(knowledge_evidence)"))}
        if not {"independent", "dedupe_key", "detail"} <= cols:
            metadata = MetaData()
            for table in Base.metadata.tables.values():
                table.to_metadata(metadata)
            rebuilt = KnowledgeEvidence.__table__.to_metadata(metadata, name="knowledge_evidence_b1")
            connection.execute(CreateTable(rebuilt))
            names = [c.name for c in KnowledgeEvidence.__table__.columns]
            defaults = {"independent": "NULL", "dedupe_key": "'legacy:' || id",
                        "detail": "'{\"legacy\":true,\"reason\":\"旧流水未记录独立性\"}'"}
            expressions = [name if name in cols else defaults[name] for name in names]
            connection.exec_driver_sql(f"INSERT INTO knowledge_evidence_b1 ({', '.join(names)}) SELECT {', '.join(expressions)} FROM knowledge_evidence")
            connection.execute(text("DROP TABLE knowledge_evidence"))
            connection.execute(text("ALTER TABLE knowledge_evidence_b1 RENAME TO knowledge_evidence"))
        for index in KnowledgeEvidence.__table__.indexes:
            connection.execute(CreateIndex(index, if_not_exists=True))

# 列表/详情接口的高频访问路径。quizzes 只有 document_ids(JSON)，没有 document_id 列，
# 因此用 questions(source_document_id) 覆盖“按资料取题”的查询。
_REQUIRED_INDEXES = (
    ("chunks", "ix_chunks_document_id", ("document_id",)),
    ("chunks", "ix_chunks_document_ordinal", ("document_id", "ordinal")),
    ("knowledge_points", "ix_knowledge_points_user_id", ("user_id",)),
    ("knowledge_points", "ix_knowledge_points_subject_status",
     ("subject_id", "understanding_status")),
    ("questions", "ix_questions_quiz_id", ("quiz_id",)),
    ("questions", "ix_questions_source_document_id", ("source_document_id",)),
    ("learning_events", "ix_learning_events_subject_created", ("subject_id", "created_at")),
    ("learning_events", "ix_learning_events_kind_created", ("kind", "created_at")),
    ("review_items", "ix_review_items_due_at", ("due_at",)),
    ("courses", "ix_courses_subject_id", ("subject_id",)),
)


_DOCUMENT_CLEAN_COLUMNS = (("content_clean", "TEXT"), ("clean_stats", "JSON"))


def ensure_document_upload_hash(target_engine) -> None:
    with target_engine.begin() as connection:
        columns = {col["name"] for col in inspect(connection).get_columns("documents")}
        if "upload_hash" not in columns:
            connection.execute(text("ALTER TABLE documents ADD COLUMN upload_hash VARCHAR(64)"))
        if "user_id" in columns:
            connection.execute(text("CREATE INDEX IF NOT EXISTS ix_documents_owner_upload_hash "
                                    "ON documents (user_id, upload_hash)"))


def ensure_document_clean_columns(target_engine) -> None:
    """按 init_db 的幂等风格补齐 documents 清洗层列；离线回填可对数据库副本复用。"""
    if target_engine.dialect.name != "sqlite":
        return
    with target_engine.begin() as connection:
        if not connection.exec_driver_sql(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='documents'"
        ).first():
            raise NoSuchTableError("documents")
        present = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(documents)")}
        for column, definition in _DOCUMENT_CLEAN_COLUMNS:
            if column not in present:
                connection.execute(text(f"ALTER TABLE documents ADD COLUMN {column} {definition}"))
    ensure_document_upload_hash(target_engine)


def ensure_assistant_schema(target_engine) -> None:
    """Q9 幂等升级：只建限频表、补设置列，不回填任何学习证据。"""
    from .models import AiHintLedger
    AiHintLedger.__table__.create(target_engine, checkfirst=True)
    with target_engine.begin() as connection:
        inspector = inspect(connection)
        if inspector.has_table("user_settings") and "ai_proactive_hints" not in {
            column["name"] for column in inspector.get_columns("user_settings")
        }:
            connection.execute(text(
                "ALTER TABLE user_settings ADD COLUMN ai_proactive_hints BOOLEAN NOT NULL DEFAULT 1"))


def ensure_smart_library_columns(target_engine) -> None:
    if target_engine.dialect.name != "sqlite":
        return
    with target_engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        if not connection.exec_driver_sql(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='documents'"
        ).first():
            raise NoSuchTableError("documents")
        present = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(documents)")}
        for column, definition in (
            ("doc_role", "VARCHAR(24)"),
            ("superseded_by", "VARCHAR(36) REFERENCES documents(id) ON DELETE SET NULL"),
            ("ingest_ai_enhance", "BOOLEAN"),
            ("ocr_state", "JSON"),
            ("ocr_snapshot", "JSON"),
            ("ingest_classification_mode", "VARCHAR(12)"),
            ("ingest_classification", "JSON"),
        ):
            if column not in present:
                connection.exec_driver_sql(f"ALTER TABLE documents ADD COLUMN {column} {definition}")
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_documents_superseded_by ON documents (superseded_by)")


def ensure_wisdom_schema(target_engine) -> None:
    """S1-A/B 幂等迁移：补齐旧表列增量、建表达/部分唯一索引与核心查询索引。"""
    if target_engine.dialect.name != "sqlite":
        return
    with target_engine.begin() as connection:
        tables = {
            row[0]
            for row in connection.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))
        }
        for table, column, definition in (
            ("documents", "wisdom_source_revision", "INTEGER NOT NULL DEFAULT 0"),
            ("chat_sessions", "deleted_at", "TIMESTAMP"),
            ("chat_sessions", "archived_at", "TIMESTAMP"),
            ("chat_sessions", "scope_mode", "VARCHAR(16) NOT NULL DEFAULT 'auto'"),
            ("chat_sessions", "excluded_ids", "JSON NOT NULL DEFAULT '[]'"),
            ("chat_sessions", "subject_id", "VARCHAR(64)"),
            ("chat_sessions", "wisdom_llm_calls", "INTEGER NOT NULL DEFAULT 0"),
            ("learner_memories", "wisdom_node_id", "VARCHAR(36) REFERENCES wisdom_nodes(id) ON DELETE SET NULL"),
            ("learner_memories", "sub_skill_id", "VARCHAR(36) REFERENCES wisdom_subskills(id) ON DELETE SET NULL"),
            ("learner_memories", "memory_kind", "VARCHAR(30) NOT NULL DEFAULT 'legacy'"),
            ("learner_memories", "urgency", "VARCHAR(20) NOT NULL DEFAULT 'normal'"),
            ("learner_memories", "urgent_until", "DATETIME"),
        ):
            if table not in tables:
                continue
            present = {row[1] for row in connection.execute(text(f"PRAGMA table_info({table})"))}
            if column not in present:
                connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}"))
        for ddl in (
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_learner_memories_wisdom_scope "
            "ON learner_memories (user_id, wisdom_node_id, sub_skill_id) "
            "WHERE wisdom_node_id IS NOT NULL AND sub_skill_id IS NOT NULL "
            "AND memory_kind IN ('wisdom_chapter','failure_mode')",
            "CREATE INDEX IF NOT EXISTS ix_learner_memories_wisdom_node_id ON learner_memories (wisdom_node_id)",
            "CREATE INDEX IF NOT EXISTS ix_learner_memories_sub_skill_id ON learner_memories (sub_skill_id)",
            "CREATE INDEX IF NOT EXISTS ix_learner_memories_user_kind_status ON learner_memories (user_id, memory_kind, status)",
            "CREATE INDEX IF NOT EXISTS ix_document_profiles_user_stage_role "
            "ON document_profiles (user_id, stage, role, profile_status, document_id)",
            "CREATE INDEX IF NOT EXISTS ix_wisdom_nodes_user_subject_order "
            "ON wisdom_nodes (user_id, subject_id, status, spine_order)",
            "CREATE INDEX IF NOT EXISTS ix_wisdom_subskills_user_subject_op "
            "ON wisdom_subskills (user_id, subject_id, operation, status)",
            "CREATE INDEX IF NOT EXISTS ix_wisdom_profile_anchors_node_doc "
            "ON wisdom_profile_anchors (node_id, document_id)",
            "CREATE INDEX IF NOT EXISTS ix_wisdom_observations_user_memory "
            "ON wisdom_observations (user_id, memory_id)",
            "CREATE INDEX IF NOT EXISTS ix_wisdom_micro_checks_user_session_status "
            "ON wisdom_micro_checks (user_id, session_id, status)",
            "CREATE INDEX IF NOT EXISTS ix_wisdom_micro_checks_user_subskill_created "
            "ON wisdom_micro_checks (user_id, direct_subskill_id, created_at)",
            "CREATE INDEX IF NOT EXISTS ix_wisdom_policy_logs_user_skill_action "
            "ON wisdom_policy_logs (user_id, sub_skill_id, action, created_at)",
            "CREATE INDEX IF NOT EXISTS ix_wisdom_jobs_status_schedule "
            "ON wisdom_jobs (status, not_before, lease_until)",
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_wisdom_links_unique "
            "ON wisdom_links (user_id, from_node_id, to_node_id, kind, COALESCE(sub_skill_id, ''))",
            "CREATE INDEX IF NOT EXISTS ix_wisdom_links_user_from_status "
            "ON wisdom_links (user_id, from_node_id, status)",
            "CREATE INDEX IF NOT EXISTS ix_wisdom_links_user_to_status "
            "ON wisdom_links (user_id, to_node_id, status)",
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_wisdom_diagnoses_active_session "
            "ON wisdom_diagnoses (user_id, session_id) WHERE phase <> 'closure'",
            "CREATE INDEX IF NOT EXISTS ix_wisdom_diagnoses_user_session_updated "
            "ON wisdom_diagnoses (user_id, session_id, updated_at)",
            "CREATE INDEX IF NOT EXISTS ix_wisdom_subskill_merges_user_subject_status "
            "ON wisdom_subskill_merges (user_id, subject_id, status, created_at)",
        ):
            connection.execute(text(ddl))


def _sqlite_mastery(wrong, reviews, correct, activity):
    """Deprecated legacy UDF retained for old consumers, never business decisions."""
    from .services.knowledge.knowledge import mastery_of
    return mastery_of(SimpleNamespace(
        wrong_count=wrong, review_count=reviews, review_correct=correct,
        last_activity_at=datetime.fromisoformat(activity) if activity else None,
    ))


def make_engine(url: str):
    kwargs = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url:
            kwargs["poolclass"] = StaticPool
    result = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(result, "connect")
        def configure_sqlite(connection, _):
            from hashlib import sha256
            connection.create_function("learning_hash", 1, lambda s: sha256(s.encode()).hexdigest(), deterministic=True)
            connection.create_function("casefold", 1, lambda value: (value or "").casefold(), deterministic=True)
            connection.create_function("knowledge_mastery", 4, _sqlite_mastery)
            cursor = connection.cursor()
            cursor.execute("PRAGMA busy_timeout=15000")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return result


engine = make_engine(get_settings().resolved_database_url())
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def indexed_columns(connection, table: str) -> set[tuple[str, ...]]:
    """读取 PRAGMA index_list/index_info，返回现有(非部分)索引的列组合。"""
    result = set()
    for row in connection.execute(text(f"PRAGMA index_list({table})")):
        # row: seq, name, unique, origin, partial
        if len(row) > 4 and row[4]:
            continue
        columns = tuple(info[2] for info in connection.execute(
            text(f"PRAGMA index_info({row[1]})")))
        if columns:
            result.add(columns)
    return result


def ensure_performance_indexes() -> None:
    """幂等补齐性能索引：先查表、列、现有索引，缺什么建什么。"""
    if engine.dialect.name != "sqlite":
        return
    with engine.begin() as connection:
        tables = {row[0] for row in connection.execute(
            text("SELECT name FROM sqlite_master WHERE type='table'"))}
        for table, name, columns in _REQUIRED_INDEXES:
            if table not in tables:
                continue
            present = {row[1] for row in connection.execute(
                text(f"PRAGMA table_info({table})"))}
            if not set(columns) <= present:
                continue
            if tuple(columns) in indexed_columns(connection, table):
                continue
            connection.execute(text(
                f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({', '.join(columns)})"
            ))

def migrate_course_generation(target_engine) -> None:
    """Add v4 defaults without rewriting old lesson content or learning history."""
    tables = {
        "courses": {
            "engine_version": "INTEGER NOT NULL DEFAULT 3",
            "course_spec": "JSON",
            "generation_version": "INTEGER NOT NULL DEFAULT 0",
        },
        "course_lessons": {
            "gen_status": "TEXT NOT NULL DEFAULT 'ready'",
            "gen_error": "JSON",
            "gen_attempt": "INTEGER NOT NULL DEFAULT 0",
            "gen_lease_token": "TEXT",
            "gen_lease_expires_at": "DATETIME",
            "gen_plan": "JSON",
            "gen_checkpoint": "JSON",
            "gen_notice": "TEXT",
        },
        "lecture_blocks": {"block_kind": "TEXT NOT NULL DEFAULT 'legacy'"},
    }
    with target_engine.begin() as connection:
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        inspector = inspect(connection)
        for table, definitions in tables.items():
            if table == "lecture_blocks" and not inspector.has_table(table):
                continue
            present = {column["name"] for column in inspector.get_columns(table)}
            for name, definition in definitions.items():
                if name not in present:
                    connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_course_lessons_generation "
            "ON course_lessons (gen_status, gen_lease_expires_at, order_index)"
        )

def init_db() -> None:
    from .services.materials import learning_index
    from .models.domain_automation import migrate
    Base.metadata.create_all(engine)
    migrate(engine)
    if engine.dialect.name == "sqlite":
        with engine.begin() as conn:
            for table, column, spec in [
                ("chunks","bboxes","JSON"), ("chat_messages","retrieval_snapshot","JSON"),
                ("profiles","revision","INTEGER NOT NULL DEFAULT 0"),
                ("subjects","layout_json","JSON"), ("subjects","stage","TEXT"),
                ("wisdom_policy_logs","intervention_id","VARCHAR(36)"),
            ]:
                if column not in {c["name"] for c in inspect(conn).get_columns(table)}:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {spec}"))
    migrate_course_generation(engine)
    if engine.dialect.name == "sqlite":
        with engine.begin() as conn:
            learning_index.install(conn)
    ensure_smart_library_columns(engine)
    from .exam_migration import migrate_exam_schema
    migrate_exam_schema(engine)
    ensure_assistant_schema(engine)
    try:
        with engine.begin() as connection:
            columns = inspect(connection).get_columns("documents")
            if not any(column["name"] == "subject_id" for column in columns):
                connection.execute(text("ALTER TABLE documents ADD COLUMN subject_id VARCHAR(36)"))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_documents_subject_id ON documents (subject_id)"
            ))
    except SQLAlchemyError:
        logging.getLogger(__name__).warning("学科档案迁移失败，请检查数据库", exc_info=True)
    # 每列独立迁移：部分失败不影响其他列，重复启动也可安全重试。
    for table, column, definition in (
        ("profiles", "major", "TEXT"),
        ("profiles", "grade", "TEXT"),
        ("profiles", "learning_needs_json", "JSON"),
        ("profiles", "exam_target", "TEXT"),
        ("profiles", "exam_date", "TEXT"),
        ("profiles", "daily_budget_minutes", "INTEGER"),
        ("profiles", "teaching_preference", "TEXT"),
        ("profiles", "english_stage", "TEXT"),
        ("profiles", "onboarding_status", "TEXT NOT NULL DEFAULT 'pending'"),
        ("review_items", "note_id", "VARCHAR(36) REFERENCES ai_notes(id) ON DELETE SET NULL"),
        ("documents", "warnings", "JSON NOT NULL DEFAULT '[]'"),
        # 资料清洗层（决策 §19）：老库补列；老数据 content_clean 为空，由离线回填脚本补齐。
        ("documents", "content_clean", "TEXT"),
        ("documents", "clean_stats", "JSON"),
        ("subjects", "category_id", "VARCHAR(36) REFERENCES categories(id) ON DELETE SET NULL"),
        ("chunks", "section_id", "VARCHAR(40)"),
        ("chunks", "source", "VARCHAR(30)"),
        ("review_items", "version", "INTEGER NOT NULL DEFAULT 1"),
        ("review_items", "consecutive_correct", "INTEGER NOT NULL DEFAULT 0"),
        ("review_items", "last_review_date", "DATE"),
        ("review_items", "reviews_today", "INTEGER NOT NULL DEFAULT 0"),
        # 治理任务结束后的补扫标记；旧库据此补列，重复启动安全。
        ("curation_jobs", "rescan_requested", "BOOLEAN NOT NULL DEFAULT 0"),
        ("user_settings", "review_daily_quota", "INTEGER NOT NULL DEFAULT 10"),
        ("knowledge_points", "version", "INTEGER NOT NULL DEFAULT 1"),
        ("knowledge_points", "understanding_status", "VARCHAR(20) NOT NULL DEFAULT '没接触过'"),
        ("user_words", "version", "INTEGER NOT NULL DEFAULT 1"),
        ("archive_jobs", "lease_token", "VARCHAR(36)"),
        ("archive_jobs", "lease_expires_at", "DATETIME"),
        ("archive_jobs", "heartbeat_at", "DATETIME"),
        ("archive_jobs", "incremental", "BOOLEAN NOT NULL DEFAULT 1"),
        ("archive_jobs", "mode", "VARCHAR(20)"),
        ("archive_jobs", "base_job_id", "VARCHAR(36)"),
        ("archive_jobs", "archive_version_id", "VARCHAR(36)"),
        ("archive_jobs", "changed", "INTEGER"),
        ("archive_jobs", "unchanged", "INTEGER"),
        ("archive_jobs", "removed", "INTEGER"),
        ("archive_jobs", "fallback_reason", "VARCHAR(30)"),
        ("archive_jobs", "input_snapshot", "JSON"),
        ("documents", "summary", "TEXT NOT NULL DEFAULT ''"),
        ("documents", "summary_status", "VARCHAR(20) NOT NULL DEFAULT 'none'"),
        ("lecture_blocks", "teaching_md", "TEXT NOT NULL DEFAULT ''"),
        ("questions", "kp_analysis", "TEXT NOT NULL DEFAULT ''"),
        ("questions", "difficulty", "VARCHAR(20)"),
        ("good_questions", "verified_knowledge_point_ids", "JSON"),
        ("quiz_attempts", "answers", "JSON"),
        ("quiz_attempts", "results", "JSON"),
        ("documents", "chapter_id", "VARCHAR(36) REFERENCES chapters(id) ON DELETE SET NULL"),
        ("questions", "chapter_id", "VARCHAR(36) REFERENCES chapters(id) ON DELETE SET NULL"),
        # F1 论文导读并发保护：生成/判分租约状态、可恢复租约、生成持有者 token 与乐观锁版本。
        ("paper_guides", "status", "VARCHAR(20) NOT NULL DEFAULT 'ready'"),
        ("paper_guides", "lease_expires_at", "DATETIME"),
        ("paper_guides", "lease_token", "VARCHAR(36)"),
        ("paper_guides", "version", "INTEGER NOT NULL DEFAULT 1"),
        ("chat_messages", "web_citations", "JSON NOT NULL DEFAULT '[]'"),
        ("chat_messages", "web_search_used", "BOOLEAN NOT NULL DEFAULT 0"),
        ("chat_messages", "web_search_local_coverage", "FLOAT NOT NULL DEFAULT 0"),
        ("chat_messages", "web_search_query", "TEXT"),
        ("chat_messages", "web_search_skipped_reason", "VARCHAR(30) DEFAULT 'off'"),
        ("chat_messages", "agent_actions_json", "JSON"),
        ("chat_messages", "agent_drills_json", "JSON"),
        ("chat_messages", "tool_trace", "JSON NOT NULL DEFAULT '[]'"),
        ("chat_messages", "page_context_json", "JSON"),
        ("chat_messages", "images_json", "JSON"),
        ("chat_messages", "client_turn_id", "VARCHAR(64)"),
        ("chat_messages", "turn_digest", "VARCHAR(64)"),
        ("courses", "request_id", "VARCHAR(200)"),
        ("courses", "stable_version", "INTEGER NOT NULL DEFAULT 1"),
        ("courses", "grounding_mode", "VARCHAR(30) NOT NULL DEFAULT 'grounded'"),
        ("courses", "bootstrap_meta", "JSON NOT NULL DEFAULT '{}'"),
        ("course_lessons", "grounding_mode", "VARCHAR(30) NOT NULL DEFAULT 'grounded'"),
        ("course_lessons", "exam_weight", "VARCHAR(20)"),
        ("course_lessons", "question_types", "JSON NOT NULL DEFAULT '[]'"),
        ("course_lessons", "attached_document_ids", "JSON NOT NULL DEFAULT '[]'"),
        ("user_words", "phonetic_uk", "VARCHAR(200) NOT NULL DEFAULT ''"),
        ("user_words", "phonetic_us", "VARCHAR(200) NOT NULL DEFAULT ''"),
        ("user_words", "examples", "JSON NOT NULL DEFAULT '[]'"),
        ("mistake_states", "error_tag", "VARCHAR(20)"),
        ("documents", "wisdom_source_revision", "INTEGER NOT NULL DEFAULT 0"),
        ("chat_sessions", "deleted_at", "TIMESTAMP"),
        ("chat_sessions", "archived_at", "TIMESTAMP"),
        ("chat_sessions", "scope_mode", "VARCHAR(16) NOT NULL DEFAULT 'auto'"),
        ("chat_sessions", "excluded_ids", "JSON NOT NULL DEFAULT '[]'"),
        ("chat_sessions", "subject_id", "VARCHAR(64)"),
        ("chat_sessions", "wisdom_llm_calls", "INTEGER NOT NULL DEFAULT 0"),
        ("learner_memories", "wisdom_node_id", "VARCHAR(36) REFERENCES wisdom_nodes(id) ON DELETE SET NULL"),
        ("learner_memories", "sub_skill_id", "VARCHAR(36) REFERENCES wisdom_subskills(id) ON DELETE SET NULL"),
        ("learner_memories", "memory_kind", "VARCHAR(30) NOT NULL DEFAULT 'legacy'"),
        ("learner_memories", "urgency", "VARCHAR(20) NOT NULL DEFAULT 'normal'"),
        ("learner_memories", "urgent_until", "DATETIME"),
    ):
        try:
            with engine.begin() as connection:
                columns = connection.execute(text(f"PRAGMA table_info({table})")).mappings()
                if column not in {row["name"] for row in columns}:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}"))
                    if table == "review_items" and column == "consecutive_correct":
                        connection.execute(text("UPDATE review_items SET status='learning'"))
                    if table == "chat_messages" and column == "web_search_used":
                        connection.execute(text(
                            "UPDATE chat_messages SET web_search_used=1 "
                            "WHERE json_array_length(web_citations)>0"
                        ))
                    if table == "chat_messages" and column == "web_search_skipped_reason":
                        connection.execute(text(
                            "UPDATE chat_messages SET web_search_skipped_reason=NULL WHERE web_search_used=1"
                        ))
                if column == "chapter_id":
                    connection.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_chapter_id ON {table} (chapter_id)"))
                if table == "subjects" and column == "category_id":
                    connection.execute(text("CREATE INDEX IF NOT EXISTS ix_subjects_category_id ON subjects (category_id)"))
                if table == "chunks" and column == "section_id":
                    connection.execute(text("CREATE INDEX IF NOT EXISTS ix_chunks_section_id ON chunks (section_id)"))
        except SQLAlchemyError:
            if table == "chat_messages" and column in {"client_turn_id", "turn_digest"}:
                raise
            if (table == "subjects" and column == "category_id") or (table == "mistake_states" and column == "error_tag"):
                raise  # S2 / B3 cannot safely serve partially upgraded schema.
            logging.getLogger(__name__).warning(
                "知识点迁移失败：%s.%s，请检查数据库", table, column, exc_info=True
            )
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_chat_turn_role "
            "ON chat_messages(session_id, client_turn_id, role)"
        ))
    migrate_b1_schema(engine)
    ensure_document_upload_hash(engine)
    # 列迁移完成后再补性能索引，避免引用尚未补上的 understanding_status 等列。
    try:
        ensure_performance_indexes()
    except SQLAlchemyError:
        logging.getLogger(__name__).warning("性能索引迁移失败，请检查数据库", exc_info=True)
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING "
            "fts5(text, heading, locator, chunk_id UNINDEXED, "
            "document_id UNINDEXED, tokenize='trigram')"
        ))
    # S2 课程表由 create_all 建立；索引显式补齐，重复启动安全。
    try:
        with engine.begin() as connection:
            connection.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_courses_user_request "
                "ON courses (user_id, request_id)"
            ))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_courses_subject_id ON courses (subject_id)"
            ))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_course_lessons_course_id "
                "ON course_lessons (course_id)"
            ))
    except SQLAlchemyError:
        logging.getLogger(__name__).warning("课程表迁移失败，请检查数据库", exc_info=True)
    # T40 学习闭环表由 create_all 建立；索引显式补齐，重复启动安全。
    try:
        with engine.begin() as connection:
            connection.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_lecture_blocks_lesson_order "
                "ON lecture_blocks (lesson_id, order_index)"
            ))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_learning_events_user_subject_created "
                "ON learning_events (user_id, subject_id, created_at)"
            ))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_learning_events_block_id "
                "ON learning_events (block_id)"
            ))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_block_attempts_block_id "
                "ON block_attempts (block_id)"
            ))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_subject_assistants_user_id "
                "ON subject_assistants (user_id)"
            ))
    except SQLAlchemyError:
        logging.getLogger(__name__).warning("学习闭环迁移失败，请检查数据库", exc_info=True)
    # T41 / B2 错题三态、每日任务记账与课时知识点映射；建表由 create_all 完成，
    # 这里只幂等补索引。历史错答回填走 services.mistake_migration（显式 dry-run）。
    try:
        with engine.begin() as connection:
            connection.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_mistake_states_user_item "
                "ON mistake_states (user_id, item_key)"
            ))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_mistake_states_user_status_redo "
                "ON mistake_states (user_id, status, redo_at)"
            ))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_mistake_states_user_question "
                "ON mistake_states (user_id, question_id)"
            ))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_daily_task_completions_user_day "
                "ON daily_task_completions (user_id, day)"
            ))
            connection.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_lesson_points_lesson_point "
                "ON lesson_points (lesson_id, point_id)"
            ))
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_lesson_points_lesson_order "
                "ON lesson_points (lesson_id, order_index)"
            ))
    except SQLAlchemyError:
        logging.getLogger(__name__).warning("B2 错题/计划迁移失败，请检查数据库", exc_info=True)
    ensure_wisdom_schema(engine)
    with engine.begin() as connection:
        inspector = inspect(connection)
        if inspector.has_table("auth_accounts") and "avatar_url" not in {
            column["name"] for column in inspector.get_columns("auth_accounts")
        }:
            connection.execute(text("ALTER TABLE auth_accounts ADD COLUMN avatar_url VARCHAR(300)"))
    with SessionLocal() as session:
        user_id = get_settings().default_user_id
        if session.get(User, user_id) is None:
            session.add(User(id=user_id, user_id=user_id))
            session.commit()
        from .services.platform.auth_service import bootstrap_cloud_auth
        bootstrap_cloud_auth(session)
        # 语料按 text 去重，重复启动只补齐缺失条目。
        from .services.materials.quotes import seed_quotes
        seed_quotes(session)

def get_db(request: Request = None):
    with SessionLocal() as session:
        try:
            if request is not None:
                from .services.teaching.exam_guard import guard_request
                guard_request(session, request)
            yield session
        except OperationalError as exc:
            session.rollback()
            if "locked" in str(exc.orig).lower() or "busy" in str(exc.orig).lower():
                raise HTTPException(503, "数据库忙，请重试", headers={"Retry-After": "2"}) from exc
            raise
        except Exception:
            session.rollback()
            raise
