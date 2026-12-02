from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import func, select, text

from app import db
from app.models import AiHintLedger, KnowledgeEvidence, KnowledgePoint, Question, ReviewItem, now
from app.services.agent import assistant_hints
from test_assistant_context import assistant_data  # noqa: F401

URL = "/api/ai/assistant/hints"


def test_wrong_signal_and_cap(client, assistant_data):
    session = assistant_data["db"]
    before = session.scalar(select(func.count()).select_from(KnowledgeEvidence))
    results = [client.get(URL).json() for _ in range(4)]
    assert [r["ledger"]["used"] for r in results] == [1, 2, 3, 3]
    assert results[0]["hints"][0]["kind"] == "repeated_wrong"
    assert results[-1]["hints"] == []
    assert session.scalar(select(func.count()).select_from(KnowledgeEvidence)) == before
    assert session.scalar(select(func.count()).select_from(AiHintLedger)) == 1


def test_right_breaks_streak(client, assistant_data):
    session = assistant_data["db"]
    session.add(KnowledgeEvidence(knowledge_point_id="as-point", correct=True, independent=True,
                                 source="quiz", dedupe_key="latest-right"))
    session.commit()
    assert client.get(URL).json()["hints"] == []


def test_lifetime_wrong_count_does_not_trigger(client, assistant_data):
    session = assistant_data["db"]
    for e in session.scalars(select(KnowledgeEvidence)):
        e.created_at = now() - timedelta(days=2)
    session.commit()
    assert client.get(URL).json()["hints"] == []


def test_backlog_exact_total(client, assistant_data):
    session = assistant_data["db"]
    for e in session.scalars(select(KnowledgeEvidence)):
        e.created_at = now() - timedelta(days=2)
    # 现有 1 条 + 新增 9 条，不受 review_daily_quota 过滤。
    for i in range(9):
        q = Question(quiz_id="as-quiz", ordinal=i + 2, type="true_false", stem="题干",
                     answer="SECRET_ANSWER", source_document_id="as-doc")
        session.add(q)
        session.flush()
        session.add(ReviewItem(question_id=q.id, document_id="as-doc", due_at=now() - timedelta(days=1)))
    session.commit()
    assert client.get(URL).json()["hints"][0]["kind"] == "review_backlog"


def test_asset_threshold(client, assistant_data):
    session = assistant_data["db"]
    for e in session.scalars(select(KnowledgeEvidence)):
        e.created_at = now() - timedelta(days=2)
    doc = assistant_data["document"]
    doc.clean_stats = {"unknown_glyphs": 20}
    session.commit()
    assert client.get(URL).json()["hints"] == []
    doc.clean_stats = {"unknown_glyphs": 21}
    session.commit()
    assert client.get(URL).json()["hints"][0]["kind"] == "asset_issue"


def test_parse_failed(client, assistant_data):
    session = assistant_data["db"]
    for e in session.scalars(select(KnowledgeEvidence)):
        e.created_at = now() - timedelta(days=2)
    assistant_data["document"].status = "failed"
    session.commit()
    assert client.get(URL).json()["hints"][0]["kind"] == "asset_issue"


def test_settings_and_disabled_no_ledger(client, assistant_data):
    assert client.get("/api/ai/assistant/settings").json() == {"ai_proactive_hints": True}
    assert client.put("/api/ai/assistant/settings", json={"ai_proactive_hints": False}).status_code == 200
    assert client.get("/api/ai/assistant/settings").json() == {"ai_proactive_hints": False}
    assert client.get(URL).json() == {"hints": [], "ledger": {"used": 0, "limit": 3}}
    assert assistant_data["db"].scalar(select(func.count()).select_from(AiHintLedger)) == 0


def test_concurrent_cap(client, assistant_data):
    def claim(_):
        with db.SessionLocal() as session:
            return assistant_hints.hints(session, "local")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(claim, range(12)))
    assert sum(len(r["hints"]) for r in results) == 3
    with db.SessionLocal() as session:
        assert session.scalar(select(AiHintLedger.count)) == 3


def test_other_user_does_not_inherit(client, assistant_data):
    with db.SessionLocal() as session:
        assert assistant_hints.hints(session, "other")["hints"] == []


def test_midnight_reset(client, assistant_data, monkeypatch):
    timestamp = now()
    monkeypatch.setattr(assistant_hints, "now", lambda: timestamp)
    for _ in range(3):
        client.get(URL)
    monkeypatch.setattr(assistant_hints, "now", lambda: timestamp + timedelta(days=1))
    assistant_data["document"].status = "failed"
    assistant_data["db"].commit()
    assert client.get(URL).json()["ledger"]["used"] == 1


def test_migration_idempotent(tmp_path):
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE user_settings(user_id VARCHAR(100) PRIMARY KEY, review_daily_quota INTEGER DEFAULT 10)"))
        connection.execute(text("INSERT INTO user_settings(user_id) VALUES ('local')"))
    db.ensure_assistant_schema(engine)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO ai_hint_ledger(user_id,date,count,last_kind) VALUES ('local','2026-11-15',2,'asset_issue')"))
    db.ensure_assistant_schema(engine)
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count FROM ai_hint_ledger")).scalar() == 2
        assert connection.execute(text("SELECT ai_proactive_hints FROM user_settings")).scalar() == 1
    engine.dispose()


def test_ledger_read_failure_suppresses(client, monkeypatch):
    from sqlalchemy.exc import OperationalError

    with db.SessionLocal() as session:
        monkeypatch.setattr(session, "get", lambda *args: (_ for _ in ()).throw(
            OperationalError("read failed", {}, Exception())))
        assert assistant_hints.hints(session, "local")["hints"] == []


def test_active_quiz_suppresses_hints(client, assistant_data):
    from app.models import Quiz

    assistant_data["db"].add(Quiz(title="进行中"))
    assistant_data["db"].commit()
    assert client.get(URL).json() == {"hints": [], "ledger": {"used": 0, "limit": 3}}
