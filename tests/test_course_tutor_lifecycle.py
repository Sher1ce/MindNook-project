import anyio
import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app import db
from app.routers.teaching import courses as router_courses
from app.schemas import CourseTutorIn
from app.services.agent import research
from test_courses import generate_course, parse_events


@pytest.mark.parametrize("ending", ["disconnect", "cancel", "close"])
def test_tutor_interruption_closes_nested_generators(client, document, monkeypatch, ending):
    data = generate_course(client, document)
    closed = []
    sessions = []

    class TrackingSession(Session):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            sessions.append(self)

        def close(self):
            super().close()
            closed.append("session")

    class TutorLLM:
        def chat_stream(self, *args, **kwargs):
            try:
                assert not sessions[0].in_transaction()
                yield "First"
                yield "Second"
            finally:
                closed.append("model")

    class Connection:
        disconnected = False

        async def is_disconnected(self):
            return self.disconnected

    monkeypatch.setattr(router_courses, "Session", TrackingSession)
    monkeypatch.setattr(research, "get_llm", TutorLLM)
    connection = Connection()
    with db.SessionLocal() as session:
        response = router_courses.course_tutor(data["id"], CourseTutorIn(
            lesson_id=data["lessons"][0]["id"], question="Explain",
        ), connection, session)
        assert not session.in_transaction()

        async def consume():
            with anyio.CancelScope() as scope:
                async for message in response.body_iterator:
                    if "event: delta" in message:
                        if ending == "disconnect":
                            connection.disconnected = True
                        elif ending == "cancel":
                            scope.cancel()
                        else:
                            await response.body_iterator.aclose()
                            break

        anyio.run(consume)
    assert closed == ["model", "session"]
    assert not sessions[0].in_transaction()


def test_tutor_stage_failure_closes_preparation(client, document, monkeypatch):
    data = generate_course(client, document)
    closed = []

    def stages(session, plan):
        try:
            yield {"stage": "local_search"}
            raise RuntimeError("Stage failure")
        finally:
            closed.append(True)

    monkeypatch.setattr(research, "run", stages)
    events = parse_events(client.post(f"/api/courses/{data['id']}/tutor", json={
        "lesson_id": data["lessons"][0]["id"], "question": "Explain",
    }))
    assert [name for name, _ in events] == ["stage", "error"]
    assert closed == [True]


def test_tutor_non_stream_closes_model_without_transaction(client, document, monkeypatch):
    data = generate_course(client, document)
    closed = []
    statements = []

    def record_statement(connection, cursor, statement, *args):
        statements.append(statement)

    class TutorLLM:
        def chat_stream(self, *args, **kwargs):
            try:
                before = len(statements)
                yield "Answer [1]"
                # 回答与引用序列化都不应重新访问 ORM。
                assert len(statements) == before
            finally:
                closed.append(True)

    monkeypatch.setattr(research, "get_llm", TutorLLM)
    event.listen(db.engine, "before_cursor_execute", record_statement)
    try:
        result = client.post(f"/api/courses/{data['id']}/tutor", json={
            "lesson_id": data["lessons"][0]["id"], "question": "应力集中", "stream": False,
        })
    finally:
        event.remove(db.engine, "before_cursor_execute", record_statement)
    assert result.status_code == 200
    assert result.json()["stable_version"] == result.json()["progress"]["stable_version"] == 1
    assert result.json()["citations"]
    assert closed == [True]
