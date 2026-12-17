import pytest
from sqlalchemy import event, select

from app import db, llm
from app.config import get_settings
from app.models import KnowledgeEvidence, Subject, TodayIntent
from test_b2_daily_plan import make_point, make_question, make_review, plan


def test_complete(client, db_session):
    assert client.get("/api/onboarding/status").json()["status"] == "pending"
    payload = dict(action="complete", subjects=["高数", "高数", "英语"], english_stage="cet4",
                   self_rating="solid", major="软件", grade="大一", exam_target="考研",
                   exam_date="2030-12-01", teaching_preference="guided", daily_budget_minutes=42)
    for _ in range(2):
        result = client.post("/api/onboarding", json=payload).json()
        assert result["onboarding_status"] == "completed"
        assert len(result["subjects"]) == 2
    profile = client.get("/api/profile").json()
    assert profile["learning_needs_json"]["self_rating"] == "solid"
    assert profile["major"] == "软件"
    assert client.get("/api/today-intent").json()["budget_minutes"] == 42
    assert db_session.scalar(select(KnowledgeEvidence)) is None
    home = client.get("/api/home").json()
    assert any(s["badge"] == "CET-4 轨" for s in home["subjects"])
    assert not home["profile_summary"]["evidence_based"]["has_evidence"]


def test_skip_and_existing(client, db_session):
    db_session.add(Subject(user_id="local", name="旧学科"))
    db_session.commit()
    assert client.get("/api/onboarding/status").json()["status"] == "completed"
    assert client.post("/api/onboarding", json={"action": "skip"}).json()["ok"]
    assert client.get("/api/home").json()["onboarding_status"] == "skipped"


def test_home_read_only(client, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("unexpected LLM call")

    for cls in (llm.LLMClient, llm.FakeLLM):
        for key in ("chat", "chat_once", "chat_stream", "chat_with_usage"):
            monkeypatch.setattr(cls, key, forbidden)
    statements = []

    def record(conn, cursor, statement, *args):
        statements.append(statement.strip().split()[0].upper())

    event.listen(db.engine, "before_cursor_execute", record)
    try:
        first = client.get("/api/home").json()
        assert first["onboarding_status"] == "pending"
        assert first == client.get("/api/home").json()
        other = client.get("/api/home?alternative_index=1").json()
        assert first["primary_recommendation"]["id"] != other["primary_recommendation"]["id"]
        assert first["primary_recommendation"]["mastery_from"] is None
        assert first["recommendation"]["action_href"] == first["primary_recommendation"]["action_route"]
        assert statements and set(statements) <= {"SELECT", "PRAGMA", "BEGIN"}
    finally:
        event.remove(db.engine, "before_cursor_execute", record)


@pytest.mark.parametrize("r7", [False, True])
def test_scoped_budget(client, db_session, document, monkeypatch, r7):
    monkeypatch.setattr(get_settings(), "r7_plan_enabled", r7)
    ids = []
    for i, name in enumerate(("高数", "英语")):
        subject = Subject(user_id="local", name=name)
        db_session.add(subject)
        db_session.commit()
        ids.append(subject.id)
        point = make_point(db_session, name, "能跟做", subject)
        _, question = make_question(db_session, point, document["id"])
        make_review(db_session, question, due_hours_ago=3-i)
    before = client.get("/api/profile").json()
    for _ in range(2):
        response = client.put("/api/today-intent", json=dict(subject_id=ids[1], goal_type="review", budget_minutes=3))
        assert response.status_code == 200
    assert len(db_session.scalars(select(TodayIntent)).all()) == 1
    assert client.get("/api/profile").json() == before
    for args, expected in (({}, ids[1]), ({"subject_id": ids[0]}, ids[0]), ({"subject_id": ids[1]}, ids[1])):
        result = plan(client, **args)
        assert result["minutes_budget"] == 3
        assert [task["subject_id"] for task in result["tasks"]] == [expected]
    home = client.get("/api/home").json()
    assert home["profile_summary"]["evidence_based"]["due_review_count"] == 1
    assert home["primary_recommendation"]["id"] == "review"
    assert client.get("/api/home?subject_id=missing").status_code == 404
    assert client.put("/api/today-intent", json={"budget_minutes": 0}).status_code == 422


def test_frontend_payload_and_course_progress(client, db_session):
    from test_b2_daily_plan import make_course

    payload = dict(action="complete", subjects=[dict(name="英语", english_stage="cet6")],
                   goal_label="证书", baseline_level="beginner", target_date="2030-01-01")
    assert client.post("/api/onboarding", json=payload).status_code == 200
    subject = db_session.scalar(select(Subject).where(Subject.user_id == "local"))
    make_course(db_session, subject, lesson_status="completed")
    db_session.commit()
    result = client.put("/api/today-intent", json=dict(subject_id=subject.id, daily_budget_minutes=45))
    assert result.json()["budget_minutes"] == 45
    home = client.get("/api/home").json()
    assert home["subjects"][0]["progress_pct"] == 100
    assert home["courses"][0]["completed_lessons"] == 1
    assert home["tool_order"][0] == "cards"
    assert home["greeting"]["exam_target"] == "证书"
    assert not home["profile_summary"]["evidence_based"]["has_evidence"]
