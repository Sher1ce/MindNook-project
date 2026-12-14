from sqlalchemy import inspect

from app.db import make_engine, migrate_course_generation
from app.models import Base


def _columns(connection, table):
    return {column["name"]: (column["nullable"], column["default"])
            for column in inspect(connection).get_columns(table)}


def test_course_v4_migration_is_idempotent_and_preserves_legacy_rows(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    fresh = make_engine(f"sqlite:///{(tmp_path / 'fresh.db').as_posix()}")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE courses (id TEXT PRIMARY KEY, title TEXT, status TEXT, stable_version INTEGER, "
            "bootstrap_meta JSON, source_document_ids JSON)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE course_lessons (id TEXT PRIMARY KEY, course_id TEXT, order_index INTEGER, "
            "content_md TEXT, status TEXT, quiz_id TEXT, objectives JSON)"
        )
        connection.exec_driver_sql(
            "INSERT INTO courses VALUES (?, ?, ?, ?, ?, ?)",
            ("legacy-course", "旧课", "active", 12, '{"degraded":true,"note":"保留"}', '["doc-a"]'),
        )
        connection.exec_driver_sql(
            "INSERT INTO course_lessons VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("legacy-lesson", "legacy-course", 1, "## 原始内容\r\n\n逐字保留", "completed", "quiz-a", '["目标"]'),
        )
        original_courses = connection.exec_driver_sql("SELECT * FROM courses").all()
        original_lessons = connection.exec_driver_sql("SELECT * FROM course_lessons").all()

    Base.metadata.create_all(fresh)
    for _ in range(2):
        migrate_course_generation(engine)
        with engine.connect() as old, fresh.connect() as new:
            course, = old.exec_driver_sql("SELECT * FROM courses").all()
            lesson, = old.exec_driver_sql("SELECT * FROM course_lessons").all()
            assert [course[:6]] == original_courses
            assert [lesson[:7]] == original_lessons
            assert (course.engine_version, course.course_spec, course.generation_version) == (3, None, 0)
            assert (lesson.gen_status, lesson.gen_attempt) == ("ready", 0)
            assert all(lesson._mapping[key] is None for key in (
                "gen_error", "gen_lease_token", "gen_lease_expires_at", "gen_plan", "gen_checkpoint", "gen_notice",
            ))
            for table, keys in (("courses", ("engine_version", "course_spec", "generation_version")),
                                ("course_lessons", tuple(key for key in lesson._fields if key.startswith("gen_")))):
                old_columns, new_columns = _columns(old, table), _columns(new, table)
                for key in keys:
                    nullable, default = old_columns[key]
                    new_nullable, new_default = new_columns[key]
                    assert nullable == new_nullable
                    assert (default or "").strip("'") == (new_default or "").strip("'")
            indexes = inspect(old).get_indexes("course_lessons")
            generation_index, = [index for index in indexes if index["name"] == "ix_course_lessons_generation"]
            assert generation_index["column_names"] == ["gen_status", "gen_lease_expires_at", "order_index"]
    engine.dispose()
    fresh.dispose()
