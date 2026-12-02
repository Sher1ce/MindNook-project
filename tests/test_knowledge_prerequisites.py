from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi import HTTPException
from sqlalchemy import event, select

from app import db
from app.config import get_settings
from app.models import CourseLesson, KnowledgePoint, KnowledgePrerequisite, LessonPoint, Subject
from app.services.knowledge.knowledge_prerequisites import add_prerequisite, direct_prerequisite_ids
from test_b2_daily_plan import block_question, make_course, plan


def points(session, *names, user_id="local", subject_id=None):
    rows = [KnowledgePoint(user_id=user_id, subject_id=subject_id, name=name) for name in names]
    session.add_all(rows)
    session.commit()
    return rows


def path(point):
    return f"/api/knowledge-points/{point.id}/prerequisites"


def add(client, point, prerequisite):
    return client.post(path(point), json={"prerequisite_id": prerequisite.id})


def edges(session):
    return set(session.execute(select(KnowledgePrerequisite.point_id, KnowledgePrerequisite.prerequisite_id)))


def test_add_list_delete_and_retry(client, db_session):
    target, first, second = points(db_session, "数列极限", "无穷小量", "实数完备性")
    assert client.get(path(target)).json() == []
    added = add(client, target, first)
    assert added.status_code == 200, added.text
    first_edge = added.json()
    assert first_edge["point_id"] == target.id and first_edge["prerequisite_id"] == first.id
    assert add(client, target, first).json() == first_edge
    other = add(client, target, second)
    assert other.status_code == 200, other.text
    assert client.get(path(target)).json() == [first_edge, other.json()]
    assert direct_prerequisite_ids(db_session, target.id, "local") == [first.id, second.id]

    response = client.delete(path(target), params={"prerequisite_id": first.id})
    assert response.status_code == 200, response.text
    assert response.json() == {"ok": True}
    assert client.get(path(target)).json() == [other.json()]
    assert client.delete(path(target), params={"prerequisite_id": first.id}).status_code == 404


def test_missing_or_foreign_endpoints_are_404(client, db_session):
    local, = points(db_session, "本用户知识点")
    foreign, foreign_prerequisite = points(db_session, "其他用户", "其他用户前置", user_id="another")
    add_prerequisite(db_session, foreign.id, foreign_prerequisite.id, "another")
    db_session.commit()

    assert client.get(path(foreign)).status_code == 404
    for target, required in ((local, foreign), (foreign, local), (foreign, foreign_prerequisite)):
        assert add(client, target, required).status_code == 404
        assert client.delete(path(target), params={"prerequisite_id": required.id}).status_code == 404
    assert client.post(path(local), json={"prerequisite_id": "missing"}).status_code == 404
    assert direct_prerequisite_ids(db_session, foreign.id, "local") == []
    assert edges(db_session) == {(foreign.id, foreign_prerequisite.id)}


def test_self_loop_and_transitive_cycle_are_rejected(client, db_session):
    a, b, c = points(db_session, "甲", "乙", "丙")
    assert add(client, a, b).status_code == 200
    assert add(client, b, c).status_code == 200
    for target, required in ((a, a), (c, a)):
        response = add(client, target, required)
        assert response.status_code == 409, response.text
        assert response.json()["detail"]["code"] == "DAG_CYCLE_DETECTED"
    assert edges(db_session) == {(a.id, b.id), (b.id, c.id)}


def test_concurrent_reverse_edges_are_checked_after_sqlite_write_lock(db_session):
    a, b = points(db_session, "甲", "乙")
    second_begin = Event()

    def observe_begin(_conn, _cursor, statement, _params, _context, _executemany):
        if statement == "BEGIN IMMEDIATE":
            second_begin.set()

    def add_reverse():
        with db.SessionLocal() as session:
            # A prior read starts the ORM transaction but takes no SQLite write lock.
            assert session.get(KnowledgePoint, b.id) is not None
            with pytest.raises(HTTPException) as rejected:
                add_prerequisite(session, b.id, a.id, "local")
            return rejected.value

    with ThreadPoolExecutor(max_workers=1) as executor:
        with db.SessionLocal() as first:
            add_prerequisite(first, a.id, b.id, "local")
            event.listen(db.engine, "before_cursor_execute", observe_begin)
            try:
                reverse = executor.submit(add_reverse)
                assert second_begin.wait(5), "第二个连接应先申请 BEGIN IMMEDIATE"
                first.commit()
                rejected = reverse.result(timeout=10)
            finally:
                event.remove(db.engine, "before_cursor_execute", observe_begin)
    assert rejected.status_code == 409
    assert rejected.detail["code"] == "DAG_CYCLE_DETECTED"
    assert edges(db_session) == {(a.id, b.id)}


def test_delete_point_cascades_both_ends(client, db_session):
    a, b, c = points(db_session, "甲", "乙", "丙")
    assert add(client, a, b).status_code == 200
    assert add(client, b, c).status_code == 200
    response = client.delete(f"/api/knowledge-points/{b.id}")
    assert response.status_code == 200, response.text
    assert edges(db_session) == set()


def test_merge_rehangs_incoming_and_outgoing_edges_without_losing_ids(client, db_session):
    source, target, child, parent, shared = points(db_session, "甲", "乙", "丙", "丁", "戊")
    existing = {}
    for downstream, upstream in (
        (child, source), (source, parent), (source, target), (source, shared), (target, shared),
    ):
        response = add(client, downstream, upstream)
        assert response.status_code == 200, response.text
        existing[downstream.id, upstream.id] = response.json()["id"]

    merged = client.patch(f"/api/knowledge-points/{source.id}", json={"name": target.name})
    assert merged.status_code == 200, merged.text
    assert merged.json()["id"] == target.id
    assert client.get(path(source)).status_code == 404
    assert {(row.point_id, row.prerequisite_id): row.id for row in db_session.scalars(
        select(KnowledgePrerequisite),
    )} == {
        (child.id, target.id): existing[child.id, source.id],
        (target.id, parent.id): existing[source.id, parent.id],
        (target.id, shared.id): existing[target.id, shared.id],
    }


def test_cycle_on_merge_rolls_back_point_and_all_edges(client, db_session):
    source, middle, target, child = points(db_session, "甲", "乙", "丙", "丁")
    for downstream, upstream in ((source, middle), (middle, target), (child, source)):
        assert add(client, downstream, upstream).status_code == 200
    before = edges(db_session)

    response = client.patch(f"/api/knowledge-points/{source.id}", json={"name": target.name})
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "DAG_CYCLE_DETECTED"
    db_session.refresh(source)
    assert source.name == "甲"
    assert edges(db_session) == before


@pytest.mark.parametrize("r7_enabled", [False, True])
def test_plan_uses_graph_first_then_lesson_fallback(client, db_session, document, monkeypatch, r7_enabled):
    monkeypatch.setattr(get_settings(), "r7_plan_enabled", r7_enabled)
    subject = Subject(user_id="local", name="微积分")
    db_session.add(subject)
    db_session.flush()
    target, earlier, required = points(
        db_session, "极限运算", "前课知识点", "图谱前置", subject_id=subject.id,
    )
    required.understanding_status = "能独立做"
    course, lesson, _ = make_course(db_session, subject, lesson_status="in_progress", blocks=[{
        "questions": [block_question("q1", target.id)], "source_doc_ids": [document["id"]],
    }])
    lesson.order_index = 1
    previous = CourseLesson(
        user_id="local", course_id=course.id, title="前课", status="completed", order_index=0,
        estimated_minutes=30,
    )
    db_session.add(previous)
    db_session.flush()
    db_session.add(LessonPoint(lesson_id=previous.id, point_id=earlier.id))
    db_session.commit()

    fallback = plan(client)
    assert fallback["tasks"] == []
    assert any(row["reason_code"] == "prerequisite" and earlier.name in row["reason"]
               for row in fallback["deferred"])

    response = add(client, target, required)
    assert response.status_code == 200, response.text
    scheduled = plan(client)["tasks"]
    assert [task["kind"] for task in scheduled] == ["watch", "practice"]
    assert all(task["prerequisite_point_ids"] == [required.id] for task in scheduled)

    earlier.understanding_status = "能独立做"
    required.understanding_status = "见过"
    db_session.commit()
    blocked = plan(client)
    assert blocked["tasks"] == []
    assert any(row["reason_code"] == "prerequisite" and required.name in row["reason"]
               for row in blocked["deferred"])
