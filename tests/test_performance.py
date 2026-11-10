"""列表接口性能回归：查询数不随数据量增长，且关键索引真实存在并被使用。"""
import pytest
from sqlalchemy import event, select, text

from app import db
from app.config import get_settings
from app.models import (
    Chunk, Course, CourseLesson, Document, KnowledgePoint, KnowledgePointDocument,
    Subject, new_id,
)


def _user_id() -> str:
    return get_settings().default_user_id


def _subject(session, name: str) -> Subject:
    subject = Subject(id=new_id(), user_id=_user_id(), name=name)
    session.add(subject)
    session.commit()
    return subject


def _documents(session, subject: Subject, count: int, *, chunks_per_doc: int = 3) -> None:
    for index in range(count):
        document = Document(
            id=new_id(), user_id=_user_id(), title=f"性能文档{index}",
            source_type="text", tags=[], status="ready", subject_id=subject.id,
            char_count=chunks_per_doc * 20,
        )
        session.add(document)
        session.flush()
        session.add_all([
            Chunk(id=new_id(), user_id=_user_id(), document_id=document.id,
                  ordinal=ordinal, text=f"片段 {ordinal} " * 4)
            for ordinal in range(chunks_per_doc)
        ])
    session.commit()


def _knowledge_points(session, subject: Subject, count: int) -> None:
    for index in range(count):
        point = KnowledgePoint(
            id=new_id(), user_id=_user_id(), subject_id=subject.id,
            name=f"性能知识点{index}", summary="摘要", detail="细节",
        )
        session.add(point)
        session.flush()
        document = session.scalar(select(Document).where(Document.subject_id == subject.id))
        if document is not None:
            session.add(KnowledgePointDocument(
                id=new_id(), knowledge_point_id=point.id, document_id=document.id))
    # 近似重名会被列表接口聚合成一组，用来覆盖证据查询路径。
    duplicate = KnowledgePoint(
        id=new_id(), user_id=_user_id(), subject_id=subject.id,
        name="性能知识点0!", summary="摘要", detail="细节",
    )
    session.add(duplicate)
    session.commit()


def _courses(session, subject: Subject, count: int, *, lessons: int = 3) -> None:
    for index in range(count):
        course = Course(
            id=new_id(), user_id=_user_id(), title=f"性能课程{index}",
            subject_id=subject.id, total_lessons=lessons, status="draft",
        )
        session.add(course)
        session.flush()
        session.add_all([
            CourseLesson(
                id=new_id(), user_id=_user_id(), course_id=course.id,
                order_index=ordinal, title=f"课时{ordinal}", status="not_started",
            )
            for ordinal in range(lessons)
        ])
    session.commit()


def _request_query_count(client, url: str):
    statements = []

    def record(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(db.engine, "before_cursor_execute", record)
    try:
        response = client.get(url)
    finally:
        event.remove(db.engine, "before_cursor_execute", record)
    return response, len(statements)


def test_document_list_query_count_does_not_grow(client, db_session):
    subject = _subject(db_session, "性能-文档")
    _documents(db_session, subject, 1)
    first, first_count = _request_query_count(client, "/api/documents?limit=100")
    _documents(db_session, subject, 40)
    second, second_count = _request_query_count(client, "/api/documents?limit=100")

    assert first.status_code == second.status_code == 200
    assert len(first.json()) == 1 and len(second.json()) == 41
    assert first_count == second_count
    assert second_count <= 5, f"文档列表查询数 {second_count} 超限"
    # 列表确实带上了聚合字段，而不是逐条补查。
    assert second.json()[0]["chunk_count"] == 3
    assert second.json()[0]["subject_name"] == "性能-文档"


def test_knowledge_point_list_query_count_does_not_grow(client, db_session):
    subject = _subject(db_session, "性能-知识点")
    _documents(db_session, subject, 1)
    _knowledge_points(db_session, subject, 2)
    first, first_count = _request_query_count(client, "/api/knowledge-points?limit=100")
    _knowledge_points(db_session, subject, 40)
    second, second_count = _request_query_count(client, "/api/knowledge-points?limit=100")

    assert first.status_code == second.status_code == 200
    assert first.json() and second.json()
    assert second_count <= 5, f"知识点列表查询数 {second_count} 超限"
    # 多出的重名组合并后不会再触发额外查询。
    assert second_count == first_count
    assert second.json()[0]["subject_name"] == "性能-知识点"


def test_course_list_query_count_does_not_grow(client, db_session):
    subject = _subject(db_session, "性能-课程")
    _courses(db_session, subject, 1)
    first, first_count = _request_query_count(client, "/api/courses")
    _courses(db_session, subject, 30)
    second, second_count = _request_query_count(client, "/api/courses")

    assert first.status_code == second.status_code == 200
    assert first_count == second_count
    assert second_count <= 5, f"课程列表查询数 {second_count} 超限"
    assert len(first.json()) == 1 and len(second.json()) == 31
    assert second.json()[0]["total_lessons"] == 3
    assert second.json()[0]["progress"]["total"] == 3
    assert second.json()[0]["subject_name"] == "性能-课程"


REQUIRED_INDEXES = (
    ("chunks", ("document_id",)),
    ("chunks", ("document_id", "ordinal")),
    ("knowledge_points", ("subject_id", "understanding_status")),
    ("knowledge_points", ("user_id",)),
    ("questions", ("quiz_id",)),
    ("questions", ("source_document_id",)),
    ("learning_events", ("subject_id", "created_at")),
    ("learning_events", ("kind", "created_at")),
    ("review_items", ("due_at",)),
    ("courses", ("subject_id",)),
)


def _indexed_columns(table: str) -> set[tuple[str, ...]]:
    with db.engine.connect() as connection:
        names = [row[1] for row in connection.execute(text(f"PRAGMA index_list({table})"))]
        return {
            tuple(row[2] for row in connection.execute(text(f"PRAGMA index_info({name})")))
            for name in names
        }


def test_required_indexes_exist(client):
    # client 启动时执行 init_db，等价于应用启动迁移。
    for table, columns in REQUIRED_INDEXES:
        assert columns in _indexed_columns(table), f"{table} 缺少索引 {columns}"


def test_index_migration_repairs_existing_database(client):
    # 模拟旧库：删掉新索引后重跑迁移，应原样补回且可重复执行。
    new_indexes = (
        "ix_chunks_document_ordinal", "ix_knowledge_points_subject_status",
        "ix_questions_source_document_id", "ix_learning_events_subject_created",
        "ix_learning_events_kind_created",
    )
    with db.engine.begin() as connection:
        for name in new_indexes:
            connection.execute(text(f"DROP INDEX IF EXISTS {name}"))
    assert not any(("document_id", "ordinal") == columns
                   for columns in _indexed_columns("chunks"))
    db.init_db()
    db.init_db()
    for table, columns in REQUIRED_INDEXES:
        assert columns in _indexed_columns(table)


@pytest.mark.parametrize(("table", "where", "order_by", "index_name"), [
    ("chunks", "document_id = 'missing'", "ordinal", "ix_chunks_document_ordinal"),
    ("knowledge_points", "subject_id = 'missing' AND understanding_status = '未接触'",
     "name", "ix_knowledge_points_subject_status"),
    ("learning_events", "kind = 'note'", "created_at", "ix_learning_events_kind_created"),
])
def test_composite_index_is_used_by_query_plan(client, table, where, order_by, index_name):
    with db.engine.connect() as connection:
        plan = " ".join(
            row[-1] for row in connection.execute(
                text(f"EXPLAIN QUERY PLAN SELECT id FROM {table} WHERE {where} ORDER BY {order_by}")
            )
        )
    assert index_name in plan
    if table in {"chunks", "learning_events"}:
        # 复合索引同时承担排序，避免临时 B 树。
        assert "TEMP B-TREE" not in plan
