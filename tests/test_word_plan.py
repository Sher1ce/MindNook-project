"""Q1 复域：目标派生、迁移与每周随堂测。"""
from datetime import date, datetime, timedelta
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from app import db
from app.config import get_settings
from app.models import Base, KnowledgeEvidence, UserWord, WordLearningSession, WordStageQuiz, WordTaskCompletion
from app.services.review import word_plan as plans, wordbook

DAY = date(2026, 11, 16)


@pytest.fixture
def word_env(client, monkeypatch):
    entries = {f"word{i:02}": dict(word=f"word{i:02}", translation=[f"释义{i:02}"],
               levels=["cet4"] if i < 40 else ["cet6"], frq=i + 1, phonetic="/w/",
               examples=[dict(en=f"word{i:02} example", zh="本地例句")]) for i in range(50)}
    monkeypatch.setattr(wordbook, "load_words", lambda: entries)
    monkeypatch.setattr(plans, "today", lambda: DAY)
    return entries


def create_goal(client, **kwargs):
    response = client.post("/api/words/goals", json=dict(start_date=DAY.isoformat(), **kwargs))
    assert response.status_code == 200, response.text
    return response.json()


def complete_group(client, goal, index=0):
    row = client.post("/api/words/sessions", json=dict(goal_id=goal["id"], group_index=index)).json()
    row = client.post(f'/api/words/sessions/{row["id"]}/self-check', json={
        "ratings": {w["word_id"]: "forgot" for w in row["words"]}}).json()
    for q in row["questions"]:
        meaning = "释义" + q["word_id"][-2:]
        option = next(o["key"] for o in q["options"] if o["text"] == meaning)
        response = client.post(f'/api/words/sessions/{row["id"]}/answer',
                               json=dict(word_id=q["word_id"], option=option))
        assert response.status_code == 200, response.text
    response = client.post(f'/api/words/sessions/{row["id"]}/finish')
    assert response.status_code == 200, response.text
    return row, response.json()


def test_quota_groups_stability_and_route(client, word_env):
    goal = create_goal(client, target_per_week=100, book="CET-4")
    plan = client.get("/api/words/plan").json()
    assert plan["goal"]["id"] == goal["id"] and plan["daily_quota"] == 20
    assert [len(g["words"]) for g in plan["groups"]] == [10, 10]
    assert [g["index"] for g in plan["groups"]] == [0, 1]
    assert plan == client.get("/api/words/plan").json()
    assert client.get("/api/words/word00").status_code == 200


@pytest.mark.parametrize("day", ["2026-11-21", "2026-11-22", "2026-11-13", "2026-11-24"])
def test_weekend_and_date_bounds(client, word_env, day):
    create_goal(client, deadline="2026-11-23")
    plan = client.get("/api/words/plan", params={"date": day}).json()
    assert plan["daily_quota"] == 0 and plan["groups"] == []


def test_rounding_partial_group(client, word_env):
    create_goal(client, target_per_week=101)
    plan = client.get("/api/words/plan").json()
    assert plan["daily_quota"] == 21
    assert [len(g["words"]) for g in plan["groups"]] == [10, 10, 1]


def test_due_first_mastered_excluded_and_book_filter(client, word_env):
    with db.SessionLocal() as session:
        session.add_all([
            UserWord(user_id="local", word="word00", status="mastered", due_at=datetime.combine(DAY, datetime.min.time()) - timedelta(days=4)),
            UserWord(user_id="local", word="word30", due_at=datetime.combine(DAY, datetime.min.time()) - timedelta(days=4)),
            UserWord(user_id="other", word="word01", status="mastered"),
        ])
        session.commit()
    create_goal(client)
    words = [w["word_id"] for g in client.get("/api/words/plan").json()["groups"] for w in g["words"]]
    assert words[0] == "word30" and "word00" not in words and "word01" in words
    create_goal(client, book="CET6")
    words = [w["word_id"] for g in client.get("/api/words/plan").json()["groups"] for w in g["words"]]
    assert len(words) == 10 and all(int(w[-2:]) >= 40 for w in words)


def test_empty_plan_and_unavailable_dictionary(client, word_env, monkeypatch):
    assert client.get("/api/words/plan").json()["goal"] is None
    create_goal(client)
    monkeypatch.setattr(wordbook, "load_words", lambda: {})
    assert client.get("/api/words/plan").json()["groups"] == []


@pytest.mark.parametrize("payload", [
    {"target_per_week": 0}, {"target_per_week": -1}, {"target_per_week": 1.5},
    {"target_per_week": True}, {"book": "UNKNOWN"}, {"start_date": "bad"},
    {"start_date": "2026-11-20", "deadline": "2026-11-19"}, {"user_id": "other"},
])
def test_goal_validation(client, word_env, payload):
    assert client.post("/api/words/goals", json=payload).status_code == 422


def test_invalid_date(client, word_env):
    assert client.get("/api/words/plan?date=bad").status_code == 422


def test_weekly_threshold_dedup_reset_and_nonblocking(client, word_env, monkeypatch):
    goal = create_goal(client)
    assert client.get("/api/words/plan").json()["stage_quiz"] is None
    complete_group(client, goal)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.get("/api/words/plan"), range(2)))
    assert all(r.status_code == 200 for r in responses)
    stage = responses[0].json()["stage_quiz"]
    assert stage == responses[1].json()["stage_quiz"]
    assert not stage["locks_qa"] and not stage["locks_visualization"]
    quiz = client.post(f'/api/words/stages/{stage["id"]}/quiz').json()
    assert len(quiz["questions"]) == 10 and quiz["stage"] == "choice"
    assert not quiz["words"] and all("correct_option" not in q for q in quiz["questions"])
    from app.services.agent.assistant_context import guard_assessment
    from app.services.knowledge.notes_context import NoteScope, guard_assessment as guard_notes
    with db.SessionLocal() as session:
        guard_assessment(session, "local", surface="course")
        guard_notes(session, NoteScope("local", "subject", None, None, "test", "test", [], []))
    monkeypatch.setattr(plans, "today", lambda: DAY + timedelta(days=7))
    assert client.get("/api/words/plan").json()["stage_quiz"] is None
    complete_group(client, goal)
    next_stage = client.get("/api/words/plan").json()["stage_quiz"]
    assert next_stage["id"] != stage["id"] and next_stage["week_start"] == "2026-11-23"
    with db.SessionLocal() as session:
        assert len(session.scalars(select(WordStageQuiz)).all()) == 2


def test_stage_answers_evidence_and_no_daily_credit(client, word_env):
    goal = create_goal(client)
    complete_group(client, goal)
    stage = client.get("/api/words/plan").json()["stage_quiz"]
    quiz = client.post(f'/api/words/stages/{stage["id"]}/quiz').json()
    with db.SessionLocal() as session:
        before = len(session.scalars(select(KnowledgeEvidence)).all())
    for q in quiz["questions"]:
        response = client.post(f'/api/words/sessions/{quiz["id"]}/answer',
                               json=dict(word_id=q["word_id"], option="A"))
        assert response.status_code == 200
    assert client.post(f'/api/words/sessions/{quiz["id"]}/finish').status_code == 200
    plan = client.get("/api/words/plan").json()
    assert plan["done"] == dict(words_done=10, groups_done=1)
    assert plan["stage_quiz"]["status"] == "completed"
    with db.SessionLocal() as session:
        assert len(session.scalars(select(KnowledgeEvidence)).all()) == before + 10


def test_additive_schema_migration_twice_preserves_user_words(tmp_path):
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    UserWord.__table__.create(engine)
    with engine.begin() as connection:
        connection.execute(UserWord.__table__.insert().values(user_id="old", word="legacy", status="mastered"))
        before = connection.execute(select(UserWord.__table__)).mappings().one()
    for _ in range(2):
        Base.metadata.create_all(engine)
    with engine.connect() as connection:
        assert connection.execute(select(UserWord.__table__)).mappings().one() == before
    engine.dispose()


def test_goal_user_isolation(client, word_env, monkeypatch):
    goal = create_goal(client)
    complete_group(client, goal)
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get("/api/words/plan").json()["goal"] is None
    assert client.post("/api/words/sessions", json=dict(goal_id=goal["id"], group_index=0)).status_code == 404
    with db.SessionLocal() as session:
        assert session.scalar(select(WordTaskCompletion)).user_id == "local"
        assert session.scalar(select(WordLearningSession)).user_id == "local"


def test_small_target_stage_threshold_and_stage_user_isolation(client, word_env, monkeypatch):
    goal = create_goal(client, target_per_week=5)
    for offset in range(4):
        monkeypatch.setattr(plans, "today", lambda offset=offset: DAY + timedelta(days=offset))
        complete_group(client, goal)
        assert client.get("/api/words/plan").json()["stage_quiz"] is None
    monkeypatch.setattr(plans, "today", lambda: DAY + timedelta(days=4))
    complete_group(client, goal)
    stage = client.get("/api/words/plan").json()["stage_quiz"]
    assert stage is not None
    quiz = client.post(f'/api/words/stages/{stage["id"]}/quiz').json()
    # Due reviews can revisit a word; the weekly quiz deduplicates those visits.
    with db.SessionLocal() as session:
        learned = {w for r in session.scalars(select(WordLearningSession).where(
            WordLearningSession.kind == "group", WordLearningSession.stage == "finished")) for w in r.words}
    assert {q["word_id"] for q in quiz["questions"]} == learned
    assert len(quiz["questions"]) == len(learned)
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.post(f'/api/words/stages/{stage["id"]}/quiz').status_code == 404
    assert client.get(f'/api/words/sessions/{quiz["id"]}').status_code == 404


def test_future_preview_never_creates_weekly_quiz(client, word_env):
    goal = create_goal(client)
    complete_group(client, goal)
    assert client.get("/api/words/plan?date=2026-11-20").json()["stage_quiz"] is None
    with db.SessionLocal() as session:
        assert session.scalar(select(WordStageQuiz)) is None
