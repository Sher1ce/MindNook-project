"""资料归属解析（documents/scopes）测试：课程来源、课时标记、章节、跨学科与批量。"""
from sqlalchemy import event

from app import db
from app.models import Chapter, Course, CourseLesson, Document, Subject
from app.services.materials import document_scope


def make_subject(db_session, name="高等数学", user_id="local"):
    row = Subject(user_id=user_id, name=name)
    db_session.add(row)
    db_session.commit()
    return row


def make_course(db_session, subject, lesson_titles, *, source_ids=(), user_id="local"):
    course = Course(user_id=user_id, subject_id=subject.id if subject else None,
                    title=f"课程{len(lesson_titles)}", source_document_ids=list(source_ids))
    db_session.add(course)
    db_session.flush()
    lessons = []
    for index, title in enumerate(lesson_titles, 1):
        lesson = CourseLesson(user_id=user_id, course_id=course.id, order_index=index,
                              title=title)
        db_session.add(lesson)
        lessons.append(lesson)
    db_session.commit()
    return course, lessons


def make_document(db_session, title, *, subject=None, chapter=None, user_id="local",
                  source_ids=None):
    document = Document(user_id=user_id, title=title, source_type="text", status="ready",
                        subject_id=subject.id if subject else None,
                        chapter_id=chapter.id if chapter else None)
    db_session.add(document)
    db_session.commit()
    return document


def get_scopes(client, **params):
    response = client.get("/api/documents/scopes", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_lesson_and_chapter_markers():
    assert document_scope.lesson_number("lesson-02 并发编程") == 2
    assert document_scope.lesson_number("Lesson 3: 模块与包") == 3
    assert document_scope.lesson_number("第2讲 网络编程") == 2
    assert document_scope.lesson_number("第十讲 总复习") == 10
    assert document_scope.lesson_number("第二章 极限") is None
    assert document_scope.chapter_lesson("第3讲 goroutine 与并发控制") == (
        3, "goroutine 与并发控制")
    assert document_scope.chapter_lesson("第一章 极限") == (None, None)


def test_course_source_attribution(client, db_session):
    subject = make_subject(db_session)
    course, lessons = make_course(
        db_session, subject, ["学习准备", "Python 基础", "异步编程"])
    document = make_document(db_session, "lesson-02 Python 基础讲义", subject=subject)
    course.source_document_ids = [document.id]
    db_session.commit()

    rows = get_scopes(client, subject_id=subject.id)
    assert len(rows) == 1
    row = rows[0]
    assert set(row) == {"document_id", "course_id", "lesson_id", "confidence", "reason"}
    assert row["document_id"] == document.id
    assert row["course_id"] == course.id
    assert row["lesson_id"] == lessons[1].id
    assert row["reason"] == "course_source" and row["confidence"] == 0.95


def test_lesson_marker_without_course_source(client, db_session):
    subject = make_subject(db_session, "Go 语言")
    course, lessons = make_course(
        db_session, subject, ["基础语法", "并发编程", "goroutine 与并发控制"])
    document = make_document(db_session, "第3讲 goroutine 与并发控制 课堂笔记",
                             subject=subject)
    rows = get_scopes(client, subject_id=subject.id)
    row = next(item for item in rows if item["document_id"] == document.id)
    assert (row["course_id"], row["lesson_id"]) == (course.id, lessons[2].id)
    assert row["reason"] == "lesson_marker" and row["confidence"] == 0.7


def test_title_and_chapter_matches(client, db_session):
    subject = make_subject(db_session)
    course, lessons = make_course(db_session, subject, ["学习准备", "导数与微分"])
    by_title = make_document(db_session, "学习准备与工具清单", subject=subject)
    chapter = Chapter(user_id="local", subject_id=subject.id, name="第2讲 导数与微分")
    db_session.add(chapter)
    db_session.commit()
    by_chapter = make_document(db_session, "课堂随记 2026", subject=subject,
                               chapter=chapter)
    rows = {item["document_id"]: item for item in get_scopes(client, subject_id=subject.id)}
    assert rows[by_title.id]["reason"] == "title_match"
    assert rows[by_title.id]["lesson_id"] == lessons[0].id
    assert rows[by_chapter.id]["reason"] == "chapter_marker"
    assert rows[by_chapter.id]["lesson_id"] == lessons[1].id


def test_unidentified_no_subject_and_cross_subject(client, db_session):
    first = make_subject(db_session, "力学")
    second = make_subject(db_session, "热学")
    course, _ = make_course(db_session, second, ["热力学基础"])
    foreign_claim = make_document(db_session, "跨学科资料", subject=first)
    course.source_document_ids = [foreign_claim.id]
    db_session.commit()
    orphan = make_document(db_session, "没有学科的资料")
    plain = make_document(db_session, "普通资料", subject=first)

    rows = {item["document_id"]: item for item in get_scopes(client)}
    assert rows[orphan.id]["reason"] == "no_subject"
    assert rows[orphan.id]["course_id"] is None and rows[orphan.id]["confidence"] == 0
    assert rows[foreign_claim.id]["reason"] == "subject_mismatch"
    assert rows[foreign_claim.id]["course_id"] is None
    assert rows[plain.id]["reason"] == "unidentified"


def test_ambiguous_courses_and_user_isolation(client, db_session):
    subject = make_subject(db_session)
    first, _ = make_course(db_session, subject, ["第一课"])
    second, _ = make_course(db_session, subject, ["第二课"])
    document = make_document(db_session, "两份课程共用的资料", subject=subject)
    first.source_document_ids = [document.id]
    second.source_document_ids = [document.id]
    foreign_subject = make_subject(db_session, "别人学科", user_id="other")
    make_document(db_session, "别人的资料", subject=foreign_subject, user_id="other")
    db_session.commit()

    row = get_scopes(client, subject_id=subject.id)[0]
    assert row["document_id"] == document.id
    assert row["course_id"] == first.id  # 同分取创建更早的课程
    assert row["reason"] == "ambiguous" and row["confidence"] < 0.9
    assert all(item["document_id"] != document.id or row["course_id"] == first.id
               for item in get_scopes(client))
    assert client.get("/api/documents/scopes",
                      params={"subject_id": foreign_subject.id}).status_code == 404
    assert {item["document_id"] for item in get_scopes(client)} == {document.id}


def test_batch_limit_and_query_budget(client, db_session):
    subject = make_subject(db_session)
    course, lessons = make_course(db_session, subject, ["第一课"])
    documents = [Document(user_id="local", title=f"lesson-01 资料{index}",
                          source_type="text", status="ready", subject_id=subject.id)
                 for index in range(50)]
    db_session.add_all(documents)
    db_session.commit()
    course.source_document_ids = [document.id for document in documents]
    db_session.commit()

    queries = []

    def trace(connection, cursor, statement, parameters, context, many):
        if statement.lstrip().upper().startswith(("SELECT", "WITH")):
            queries.append(statement)

    event.listen(db.engine, "before_cursor_execute", trace)
    try:
        rows = get_scopes(client, subject_id=subject.id, limit=50)
    finally:
        event.remove(db.engine, "before_cursor_execute", trace)
    assert len(rows) == 50 and len(queries) <= 6
    assert all(row["course_id"] == course.id and row["lesson_id"] == lessons[0].id
               for row in rows)
    assert client.get("/api/documents/scopes",
                      params={"limit": 51}).status_code == 422
    assert client.get("/api/documents/scopes",
                      params={"limit": 0}).status_code == 422
