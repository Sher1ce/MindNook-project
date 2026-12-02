"""Q1 两阶段会话：证据边界、原子性与并发重试。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from sqlalchemy import select

from app import db
from app.config import get_settings
from app.models import KnowledgeEvidence, UserWord, WordLearningSession, WordReview, WordTaskCompletion, now
from app.services.review import word_plan as plans, word_sessions as sessions
from test_word_plan import DAY, complete_group, create_goal, word_env  # noqa: F401


def start(client, goal, index=0):
    response = client.post("/api/words/sessions", json=dict(goal_id=goal["id"], group_index=index))
    assert response.status_code == 200, response.text
    return response.json()


def self_check(client, row, ratings=None):
    response = client.post(f'/api/words/sessions/{row["id"]}/self-check', json={
        "ratings": ratings or {w["word_id"]: "forgot" for w in row["words"]}})
    assert response.status_code == 200, response.text
    return response.json()


def evidence_count():
    with db.SessionLocal() as session:
        return len(session.scalars(select(KnowledgeEvidence)).all())


def test_start_concurrent_reuse_and_flashcards_no_evidence(client, word_env):
    goal = create_goal(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(lambda _: start(client, goal), range(2)))
    assert rows[0] == rows[1] and rows[0]["stage"] == "flashcard"
    assert len(rows[0]["words"]) == 10 and rows[0]["questions"] == []
    assert evidence_count() == 0
    with db.SessionLocal() as session:
        assert len(session.scalars(select(WordLearningSession)).all()) == 1
        assert session.scalar(select(UserWord)) is None


def test_selfcheck_sampling_replay_and_no_evidence(client, word_env):
    row = start(client, create_goal(client))
    ratings = {w["word_id"]: ("认识" if i < 7 else "模糊") for i, w in enumerate(row["words"])}
    before = evidence_count()
    choice = self_check(client, row, ratings)
    assert choice["stage"] == "choice" and len(choice["questions"]) == 5
    assert choice["words"] == []
    assert len([q for q in choice["questions"] if ratings[q["word_id"]] == "认识"]) == 2
    assert self_check(client, row, ratings) == choice
    assert evidence_count() == before
    assert all(q["stem"] == q["word_id"] and len(q["options"]) == 4 and
               "correct_option" not in q for q in choice["questions"])
    assert client.post(f'/api/words/sessions/{row["id"]}/self-check', json={
        "ratings": {w: "forgot" for w in ratings}}).status_code == 409
    with db.SessionLocal() as session:
        assert session.scalar(select(UserWord)) is None


@pytest.mark.parametrize("known_count,expected", [(10, 2), (1, 10), (0, 10)])
def test_known_subset_sizes(client, word_env, known_count, expected):
    row = start(client, create_goal(client))
    ratings = {w["word_id"]: "known" if i < known_count else "forgot" for i, w in enumerate(row["words"])}
    assert len(self_check(client, row, ratings)["questions"]) == expected


def test_answer_evidence_dedup_wrong_review_and_conflict(client, word_env):
    row = self_check(client, start(client, create_goal(client)))
    q = row["questions"][0]
    correct = next(o["key"] for o in q["options"] if o["text"] == "释义" + q["word_id"][-2:])
    wrong = next(o["key"] for o in q["options"] if o["key"] != correct)
    path = f'/api/words/sessions/{row["id"]}/answer'
    payload = dict(word_id=q["word_id"], option=wrong)
    before = evidence_count()
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post(path, json=payload), range(2)))
    assert all(r.status_code == 200 for r in responses)
    assert responses[0].json() == responses[1].json()
    assert not responses[0].json()["correct"] and evidence_count() == before + 1
    assert client.post(path, json=dict(word_id=q["word_id"], option=correct)).status_code == 409
    assert evidence_count() == before + 1
    with db.SessionLocal() as session:
        evidence = session.scalar(select(KnowledgeEvidence))
        assert evidence.independent and not evidence.used_hint and not evidence.used_answer
        assert evidence.correct is False and evidence.detail["kind"] == "word"
        item = session.scalar(select(UserWord))
        assert item.wrong_count == 1 and item.status == "learning" and item.due_at <= now()
        assert len(session.scalars(select(WordReview)).all()) == 1
    assert any(i["word"]["word"] == q["word_id"] for i in client.get("/api/wordbook/today").json())


def test_correct_answer_evidence(client, word_env):
    row = self_check(client, start(client, create_goal(client)))
    q = row["questions"][0]
    option = next(o["key"] for o in q["options"] if o["text"] == "释义" + q["word_id"][-2:])
    before = evidence_count()
    result = client.post(f'/api/words/sessions/{row["id"]}/answer', json=dict(word_id=q["word_id"], option=option))
    assert result.json()["correct"] and evidence_count() == before + 1


def test_finish_concurrent_idempotency_and_group_progress(client, word_env):
    goal = create_goal(client)
    row, summary = complete_group(client, goal)
    before = evidence_count()
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: client.post(f'/api/words/sessions/{row["id"]}/finish'), range(4)))
    assert all(r.status_code == 200 and r.json() == summary for r in responses)
    assert summary["accuracy"] == 1 and summary["wrong_words"] == []
    assert evidence_count() == before
    plan = client.get("/api/words/plan").json()
    assert plan["done"] == dict(words_done=10, groups_done=1)
    assert plan["groups"][0]["state"] == "finished"
    complete_group(client, goal, 1)
    assert client.get("/api/words/plan").json()["done"] == dict(words_done=20, groups_done=2)
    with db.SessionLocal() as session:
        assert len(session.scalars(select(WordTaskCompletion)).all()) == 1


def test_simultaneous_first_finish(client, word_env):
    row = self_check(client, start(client, create_goal(client)))
    for q in row["questions"]:
        assert client.post(f'/api/words/sessions/{row["id"]}/answer',
                           json=dict(word_id=q["word_id"], option="A")).status_code == 200
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(lambda _: client.post(f'/api/words/sessions/{row["id"]}/finish'), range(4)))
    assert all(r.status_code == 200 for r in responses)
    assert all(r.json() == responses[0].json() for r in responses)
    assert client.get("/api/words/plan").json()["done"] == dict(words_done=10, groups_done=1)


def test_session_user_isolation(client, word_env, monkeypatch):
    row = start(client, create_goal(client))
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    paths = [f'/api/words/sessions/{row["id"]}', f'/api/words/sessions/{row["id"]}/finish']
    assert client.get(paths[0]).status_code == 404
    assert client.post(paths[1]).status_code == 404
    assert client.post(paths[0] + "/answer", json=dict(word_id="word00", option="A")).status_code == 404
    assert client.post(paths[0] + "/self-check", json={"ratings": {"word00": "known"}}).status_code == 404
    assert evidence_count() == 0


@pytest.mark.parametrize("index", [-1, 9999, 1.5, True, 99])
def test_invalid_group(client, word_env, index):
    goal = create_goal(client)
    assert client.post("/api/words/sessions", json=dict(goal_id=goal["id"], group_index=index)).status_code == 422


def test_weekend_start_rejected(client, word_env, monkeypatch):
    goal = create_goal(client)
    monkeypatch.setattr(plans, "today", lambda: DAY + timedelta(days=5))
    assert client.post("/api/words/sessions", json=dict(goal_id=goal["id"], group_index=0)).status_code == 422


def test_invalid_transitions_and_payloads(client, word_env):
    row = start(client, create_goal(client))
    path = f'/api/words/sessions/{row["id"]}'
    assert client.post(path + "/finish").status_code == 409
    assert client.post(path + "/answer", json=dict(word_id="word00", option="A")).status_code == 409
    assert client.post(path + "/self-check", json={"ratings": {"word00": "known"}}).status_code == 422
    assert client.post(path + "/self-check", json={"ratings": {"word00": "bad"}}).status_code == 422
    self_check(client, row)
    assert client.post(path + "/finish").status_code == 409
    assert client.post(path + "/answer", json=dict(word_id="outside", option="A")).status_code == 422
    assert client.post(path + "/answer", json=dict(word_id="word00", option="E")).status_code == 422
    assert client.post(path + "/answer", json=dict(word_id="word00", option="A", correct=True)).status_code == 422
    assert evidence_count() == 0


def test_answer_failure_rolls_back_review_and_evidence(client, word_env, monkeypatch):
    row = self_check(client, start(client, create_goal(client)))
    def fail(*args, **kwargs):
        raise RuntimeError("simulate persistence failure")
    monkeypatch.setattr(sessions, "recompute_understanding", fail)
    with pytest.raises(RuntimeError, match="persistence failure"):
        client.post(f'/api/words/sessions/{row["id"]}/answer', json=dict(word_id="word00", option="A"))
    assert evidence_count() == 0
    with db.SessionLocal() as session:
        assert session.scalar(select(WordReview)) is None
        assert session.scalar(select(UserWord)) is None
        assert session.get(WordLearningSession, row["id"]).answers == {}


def test_untested_known_words_only_credit_progress(client, word_env):
    goal = create_goal(client)
    row = start(client, goal)
    choice = self_check(client, row, {w["word_id"]: "known" for w in row["words"]})
    assert len(choice["questions"]) == 2
    tested = {q["word_id"] for q in choice["questions"]}
    skipped = next(w["word_id"] for w in row["words"] if w["word_id"] not in tested)
    path = f'/api/words/sessions/{row["id"]}'
    assert client.post(path + "/answer", json=dict(word_id=skipped, option="A")).status_code == 422
    for q in choice["questions"]:
        assert client.post(path + "/answer", json=dict(word_id=q["word_id"], option="A")).status_code == 200
    summary = client.post(path + "/finish").json()
    assert summary["words_done"] == 10 and summary["tested"] == 2
    assert evidence_count() == 2
    with db.SessionLocal() as session:
        assert {w.word for w in session.scalars(select(UserWord))} == tested
    assert start(client, goal)["stage"] == "finished"


def test_insufficient_choices_rolls_back_selfcheck(client, word_env, monkeypatch):
    row = start(client, create_goal(client))
    monkeypatch.setattr(sessions.wordbook, "load_words", lambda: {"word00": word_env["word00"]})
    response = client.post(f'/api/words/sessions/{row["id"]}/self-check', json={
        "ratings": {w["word_id"]: "forgot" for w in row["words"]}})
    assert response.status_code == 503
    with db.SessionLocal() as session:
        stored = session.get(WordLearningSession, row["id"])
        assert stored.stage == "flashcard" and stored.self_checks == {} and stored.questions == []
    assert evidence_count() == 0


def test_real_cet4_dictionary_offline_roundtrip(client, monkeypatch):
    monkeypatch.setattr(plans, "today", lambda: DAY)
    goal = create_goal(client)
    row = start(client, goal)
    assert len(row["words"]) == 10
    assert all("cet4" in w["levels"] for w in row["words"])
    choice = self_check(client, row)
    assert all(len({o["text"] for o in q["options"]}) == 4 for q in choice["questions"])
    for q in choice["questions"]:
        response = client.post(f'/api/words/sessions/{row["id"]}/answer',
                               json=dict(word_id=q["word_id"], option="A"))
        assert response.status_code == 200, response.text
    assert client.post(f'/api/words/sessions/{row["id"]}/finish').status_code == 200
    assert evidence_count() == 10
