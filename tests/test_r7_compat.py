"""R7 M4 shared compatibility contracts; all writes use the fixture's tmp DB."""
import copy
import logging
import sys
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import event, select

from app.config import Settings, get_settings
from app.models import (
    DailyTaskCompletion, Document, KnowledgePoint, LearningEvent,
    Subject, UserSettings, UserWord,
)
from app.services.review import cram, due_service, retention
from app.services.platform import entry_compat
from app.services.teaching import plan_policy
from app.services.review.srs import review_date
from test_b2_daily_plan import make_course, make_point, make_question, make_review, set_budget
from test_today import seed_review

PATHS = ("/api/today", "/api/review/items", "/api/retention/due", "/api/cram/today")
TODAY_KEYS = {"date", "generated_at", "total", "estimated_minutes", "reviews", "words",
              "knowledge_points", "completed"}
REVIEW_KEYS = {"id", "question_id", "document_id", "difficulty", "stem", "type", "options",
               "chapter_id", "chapter_name", "subject_id", "subject_name", "consecutive_correct",
               "reviews_today", "correct_answer", "explanation", "knowledge_points",
               "wrong_count", "interval_days", "ease", "due_at", "status"}


@pytest.fixture(autouse=True)
def switches(monkeypatch):
    monkeypatch.setattr(get_settings(), "r7_compat_projection", False)
    monkeypatch.setattr(get_settings(), "r7_plan_enabled", False)


@pytest.fixture
def clock(client, monkeypatch):
    stamp = datetime(2026, 11, 14, 8)
    for name, module in list(sys.modules.items()):
        if name.startswith("app.") and callable(getattr(module, "now", None)):
            monkeypatch.setattr(module, "now", lambda: stamp)
    monkeypatch.setattr(sys.modules["test_b2_daily_plan"], "now", lambda: stamp)
    return stamp


def get(client, path, **params):
    result = client.get(path, params=params)
    assert result.status_code == 200, result.text
    return result.json()


@pytest.fixture
def world(client, db_session, document, clock):
    subject = Subject(name="数学")
    db_session.add(subject)
    db_session.commit()
    db_session.get(Document, document["id"]).subject_id = subject.id
    db_session.commit()
    point = make_point(db_session, "复习点", "能跟做", subject)
    weak = make_point(db_session, "补练点", "见过", subject)
    _, question = make_question(db_session, point, document["id"])
    item = make_review(db_session, question)
    make_question(db_session, weak, document["id"])
    course, _, blocks = make_course(db_session, subject, lesson_status="completed", blocks=[{}])
    course.status = "completed"
    check = LearningEvent(
        kind="check", block_id=blocks[0].id, subject_id=subject.id, knowledge_point_id=point.id,
        detail={"question": "复测题", "due_at": clock.isoformat() + "Z", "answer": None},
    )
    word = UserWord(word="ability", due_at=clock, wrong_count=2)
    db_session.add_all([check, word])
    db_session.commit()
    set_budget(client, 100)
    return {"subject": subject, "point": point, "weak": weak, "item": item,
            "word": word, "check": check, "block": blocks[0]}


def test_switch_defaults_off(monkeypatch):
    monkeypatch.delenv("R7_COMPAT_PROJECTION", raising=False)
    assert Settings(_env_file=None).r7_compat_projection is False
    monkeypatch.setenv("R7_COMPAT_PROJECTION", "true")
    assert Settings(_env_file=None).r7_compat_projection is True


def test_disabled_today_frozen_legacy_fields(client, db_session, clock, monkeypatch):
    seed_review(db_session, "review", clock)
    seed_review(db_session, "future", clock + timedelta(seconds=1))
    db_session.add_all([UserWord(word="ability", due_at=clock),
                        KnowledgePoint(id="weak", name="薄弱点", understanding_status="见过")])
    db_session.commit()
    # Disabled routes must never evaluate a projection (even with plan enabled).
    monkeypatch.setattr(get_settings(), "r7_plan_enabled", True)
    monkeypatch.setattr(entry_compat, "today", lambda *_: pytest.fail("projection called"))
    assert get(client, "/api/today") == {
        "date": "2026-11-14", "generated_at": "2026-11-14T08:00:00+00:00",
        "total": 3, "estimated_minutes": 9, "completed": False,
        "reviews": {"count": 1, "estimated_minutes": 3, "entry_url": "/review",
                    "items": [{"id": "review", "title": "review", "entry_url": "/review?item=review"}]},
        "words": {"count": 1, "estimated_minutes": 1, "entry_url": "/english?tab=words",
                  "items": [{"id": "ability", "title": "ability", "entry_url": "/english?tab=words&word=ability"}]},
        "knowledge_points": {"count": 1, "estimated_minutes": 5, "entry_url": "/knowledge",
                             "items": [{"id": "weak", "title": "薄弱点", "entry_url": "/knowledge?kp=weak"}]},
    }


def test_disabled_review_frozen_legacy_fields(client, db_session, clock, monkeypatch):
    seed_review(db_session, "review", clock)
    db_session.commit()
    monkeypatch.setattr(entry_compat, "review_due_rows", lambda *_: pytest.fail("projection called"))
    row, = get(client, "/api/review/items")
    assert set(row) == REVIEW_KEYS
    assert {key: row[key] for key in ("id", "question_id", "stem", "type", "correct_answer",
                                    "reviews_today", "due_at", "subject_id", "knowledge_points")} == {
        "id": "review", "question_id": "q-review", "stem": "review", "type": "short_answer",
        "correct_answer": "正确", "reviews_today": 0, "due_at": "2026-11-14T08:00:00+00:00",
        "subject_id": None, "knowledge_points": [],
    }


def test_disabled_retention_and_cram_equal_original(client, db_session, world, clock, monkeypatch):
    expected = cram.today(db_session, 10).model_dump(mode="json")
    expected_due = retention.due_retention(db_session)
    monkeypatch.setattr(entry_compat, "retention_due", lambda *_: pytest.fail("projection called"))
    monkeypatch.setattr(entry_compat, "cram_today", lambda *_: pytest.fail("projection called"))
    assert get(client, "/api/cram/today") == expected
    assert get(client, "/api/retention/due") == expected_due == [{
        "event_id": world["check"].id, "block_id": world["block"].id,
        "question": "复测题", "due_at": "2026-11-14T08:00:00+00:00",
    }]


@pytest.mark.parametrize("plan_enabled", [False, True])
def test_enabled_fields_projection_and_deep_links(client, db_session, world, monkeypatch, plan_enabled):
    legacy_reviews = get(client, "/api/review/items")
    legacy_retention = get(client, "/api/retention/due")
    monkeypatch.setattr(get_settings(), "r7_compat_projection", True)
    monkeypatch.setattr(get_settings(), "r7_plan_enabled", plan_enabled)
    body = get(client, "/api/today")
    assert set(body) == TODAY_KEYS
    assert body["total"] == 3  # retention remains in the plan, outside TodayOut.
    assert body["estimated_minutes"] == 8  # plan's 3 + 1 + 4 minutes
    for name in ("reviews", "words", "knowledge_points"):
        group = body[name]
        assert set(group) == {"count", "estimated_minutes", "entry_url", "items"}
        assert group["count"] == len(group["items"]) == 1
        assert set(group["items"][0]) == {"id", "title", "entry_url"}
    entry = body["reviews"]["items"][0]
    item_id = parse_qs(urlsplit(entry["entry_url"]).query)["item"][0]
    assert get(client, "/api/review/items", item_id=item_id, subject_id=world["subject"].id) == legacy_reviews
    assert set(legacy_reviews[0]) == REVIEW_KEYS
    word_url = body["words"]["items"][0]["entry_url"]
    word = parse_qs(urlsplit(word_url).query)["word"][0]
    assert get(client, "/api/wordbook", word=word)[0]["word"] == word
    assert get(client, "/api/retention/due") == legacy_retention
    cram_body = get(client, "/api/cram/today")
    assert set(cram_body) == {"generated_at", "items", "summary"}
    assert set(cram_body["summary"]) == {"total", "weak", "critical"}
    assert len(cram_body["items"]) == 3  # SRS/retention of same point aggregate once.
    for row in cram_body["items"]:
        if row["type"] == "word":
            assert set(row) == {"type", "word", "priority", "mastery", "reason"}
        else:
            assert set(row) == {"type", "knowledge_point", "priority", "mastery",
                                "wrong_count", "importance", "reason"}


@pytest.mark.parametrize("enabled", [False, True])
def test_review_quota_retry_subject_limit_and_item_filter(client, db_session, clock, monkeypatch, enabled):
    items = [seed_review(db_session, f"item-{i:02}", clock) for i in range(14)]
    db_session.add(UserSettings(user_id="local", review_daily_quota=10))
    for item in items[:8]:
        item.last_review_date = review_date(clock)
        item.reviews_today = 1
        item.due_at = clock + timedelta(days=1)
    items[0].due_at = clock  # retry does not consume one of two remaining new slots
    items[1].due_at = clock
    items[1].reviews_today = 2
    db_session.commit()
    monkeypatch.setattr(get_settings(), "r7_compat_projection", enabled)
    rows = get(client, "/api/review/items")
    assert [row["id"] for row in rows] == ["item-00", "item-08", "item-09"]
    assert len(get(client, "/api/review/items", limit=1)) == 1
    assert len(get(client, "/api/review/items", ignore_quota=True)) == 7
    assert len(get(client, "/api/review/items", quota=9)) == 2
    assert get(client, "/api/review/items", item_id="item-09", limit=1)[0]["id"] == "item-09"
    assert get(client, "/api/review/items", item_id="item-13") == []
    assert get(client, "/api/review/items", item_id="item-13", ignore_quota=True)[0]["id"] == "item-13"
    assert get(client, "/api/review/items", subject_id="missing") == []


def test_due_false_full_catalog_and_500_limit_never_calls_due_service(client, db_session, clock, monkeypatch):
    for i in range(505):
        seed_review(db_session, f"item-{i:03}", clock + timedelta(days=1))
    db_session.commit()
    baseline = get(client, "/api/review/items", due=False, ignore_quota=True, limit=500)
    monkeypatch.setattr(get_settings(), "r7_compat_projection", True)
    monkeypatch.setattr(due_service, "due_reviews", lambda *a, **kw: pytest.fail("directory scanned due"))
    assert get(client, "/api/review/items", due=False, ignore_quota=True, limit=500) == baseline
    assert len(baseline) == 500
    assert len(get(client, "/api/review/items", due=False, quota=3)) == 3
    assert get(client, "/api/review/items", due=False, ignore_quota=True,
               item_id="item-504", limit=1)[0]["id"] == "item-504"
    assert get(client, "/api/review/items", due=False, item_id="item-504") == []


def test_review_projection_uses_normalized_srs_not_legacy_queue(client, db_session, clock, monkeypatch):
    for key in ("keep", "omit"):
        seed_review(db_session, key, clock)
    db_session.commit()
    facts = due_service.due_reviews(db_session, "local", kinds={"srs"}, as_of=clock)
    monkeypatch.setattr(get_settings(), "r7_compat_projection", True)
    monkeypatch.setattr(due_service, "due_reviews", lambda *a, **kw: [f for f in facts if f.id == "srs:keep"])
    assert [row["id"] for row in get(client, "/api/review/items")] == ["keep"]


def test_review_subject_rotation_and_global_quota(client, db_session, world, clock, monkeypatch):
    other = Subject(name="物理")
    db_session.add(other)
    db_session.commit()
    for subject in (world["subject"], other):
        point = make_point(db_session, subject.name, subject=subject)
        for _ in range(3):
            _, question = make_question(db_session, point)
            # Chapter/document determine ReviewOut's subject, not kp mapping.
            doc = Document(title=subject.name, subject_id=subject.id, source_type="text", status="ready")
            db_session.add(doc)
            db_session.flush()
            question.source_document_id = doc.id
            make_review(db_session, question)
    baseline = get(client, "/api/review/items", quota=4)
    filtered = get(client, "/api/review/items", quota=2, subject_id=other.id)
    monkeypatch.setattr(get_settings(), "r7_compat_projection", True)
    assert get(client, "/api/review/items", quota=4) == baseline
    assert get(client, "/api/review/items", quota=2, subject_id=other.id) == filtered
    assert len({row["subject_id"] for row in baseline[:2]}) == 2


def test_retention_projection_ignores_invalid_answered_missing_and_foreign_sources(
        client, db_session, world, clock, monkeypatch):
    template = dict(kind="check", block_id=world["block"].id, subject_id=world["subject"].id)
    def check(identifier, detail, **extra):
        return LearningEvent(id=identifier, **{**template, **extra}, detail=detail)
    valid = {"question": "复测题", "due_at": clock.isoformat() + "Z"}
    db_session.add_all([
        check("answered", valid), check("future", {**valid, "due_at": (clock + timedelta(seconds=1)).isoformat()}),
        check("bad", {**valid, "due_at": "bad"}), check("classroom", {**valid, "checkpoint_id": "cp"}),
        check("missing", {**valid, "block_id": "missing"}, block_id=None),
        check("foreign", valid, user_id="other"),
        check("array", []), LearningEvent(kind="retention", detail={"check_event_id": "answered"}),
    ])
    db_session.commit()
    monkeypatch.setattr(get_settings(), "r7_compat_projection", True)
    rows = get(client, "/api/retention/due", subject_id=world["subject"].id)
    assert [row["event_id"] for row in rows] == [world["check"].id]
    assert set(rows[0]) == {"event_id", "block_id", "question", "due_at"}
    assert client.get("/api/retention/due?subject_id=missing").status_code == 404


def test_compat_read_only_all_tables_and_sql_writes(client, db_session, world, monkeypatch):
    from app import db
    from app.models import Base
    def snapshot():
        with db.engine.connect() as connection:
            return {table.name: connection.execute(select(table)).all() for table in Base.metadata.sorted_tables}
    before = snapshot()
    writes = []
    def trace(connection, cursor, statement, parameters, context, executemany):
        if statement.lstrip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE", "REPLACE", "CREATE", "DROP", "ALTER"}:
            writes.append(statement)
    monkeypatch.setattr(get_settings(), "r7_compat_projection", True)
    event.listen(db.engine, "before_cursor_execute", trace)
    try:
        for _ in range(2):
            for path in PATHS:
                get(client, path)
            get(client, "/api/review/items", due=False, ignore_quota=True)
    finally:
        event.remove(db.engine, "before_cursor_execute", trace)
    assert snapshot() == before  # includes both row counts and existing field values
    assert writes == []


def test_limit_truncates_cram_view_only_and_budget_controls_today(client, world, monkeypatch):
    monkeypatch.setattr(get_settings(), "r7_compat_projection", True)
    full = get(client, "/api/cram/today", limit=500)
    small = get(client, "/api/cram/today", limit=1)
    assert small["items"] == full["items"][:1]
    assert small["summary"] == full["summary"]
    set_budget(client, 3)
    body = get(client, "/api/today")
    assert body["estimated_minutes"] == 3
    assert body["reviews"]["count"] == 1
    assert body["words"]["count"] == body["knowledge_points"]["count"] == 0
    assert len(get(client, "/api/retention/due")) == 1  # no plan budget on old due list


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("limit", [0, 501])
def test_old_limit_validation(client, monkeypatch, enabled, limit):
    monkeypatch.setattr(get_settings(), "r7_compat_projection", enabled)
    for path in ("/api/review/items", "/api/cram/today"):
        assert client.get(path, params={"limit": limit}).status_code == 422


def test_rollback_restores_every_legacy_response(client, world, monkeypatch):
    before = {path: get(client, path) for path in PATHS}
    monkeypatch.setattr(get_settings(), "r7_compat_projection", True)
    for path in PATHS:
        get(client, path)
    monkeypatch.setattr(get_settings(), "r7_compat_projection", False)
    assert {path: get(client, path) for path in PATHS} == before


def test_openapi_link_headers_usage_log_and_write_routes(client, monkeypatch, caplog):
    schema = get(client, "/openapi.json")["paths"]
    for path in PATHS:
        assert schema[path]["get"]["deprecated"] is True
        assert "已弃用，推荐 /api/learning/plan" in schema[path]["get"]["description"]
    for path, method in (("/api/review/items/{item_id}/attempt", "post"),
                         ("/api/review/items/{item_id}/check", "post"), ("/api/review/defer", "post"),
                         ("/api/retention/check", "post"), ("/api/retention/{event_id}/answer", "post"),
                         ("/api/retention/from-wrong", "post"), ("/api/retention/summary", "get")):
        assert not schema[path][method].get("deprecated", False)
    with caplog.at_level(logging.INFO, logger=entry_compat.__name__):
        for enabled in (False, True):
            monkeypatch.setattr(get_settings(), "r7_compat_projection", enabled)
            for path in PATHS:
                response = client.get(path)
                assert response.headers["Link"] == entry_compat.LINK
                assert "Sunset" not in response.headers
                assert (response.headers.get("X-R7-View") == "compat-projection") == enabled
    assert sum("r7_legacy_entry path=" in row.message for row in caplog.records) == 8


def test_enabled_writes_keep_legacy_facts_and_no_plan_completion(client, db_session, world, monkeypatch):
    monkeypatch.setattr(get_settings(), "r7_compat_projection", True)
    item_id = world["item"].id
    assert client.post(f"/api/review/items/{item_id}/check", json={"answer": "true"}).status_code == 200
    assert client.post(f"/api/review/items/{item_id}/attempt", json={"answer": "true"}).status_code == 200
    assert client.post("/api/review/defer", json={}).status_code == 200
    assert client.post(f"/api/today/knowledge/{world['weak'].id}/complete").json() == {"ok": True}
    assert db_session.scalars(select(DailyTaskCompletion)).all() == []


def test_special_review_id_survives_projected_today_link(client, db_session, world, monkeypatch):
    item = world["item"]
    item.id = "review:中文 &/?#"
    db_session.commit()
    monkeypatch.setattr(get_settings(), "r7_compat_projection", True)
    body = get(client, "/api/today")
    identifier = parse_qs(urlsplit(body["reviews"]["items"][0]["entry_url"]).query)["item"][0]
    assert identifier == item.id
    assert get(client, "/api/review/items", item_id=identifier)[0]["id"] == identifier


def test_today_excludes_completed_pair_and_hidden_kinds(client, monkeypatch):
    tasks = [
        {"kind": "review", "status": "completed", "action": {"kind": "review_item", "ref_id": "gone"}},
        {"kind": "retention", "status": "pending", "action": None},
        {"kind": "watch", "status": "pending", "action": None},
        {"kind": "redo", "status": "pending", "action": None},
        {"kind": "practice", "status": "pending", "action": None, "pair_id": "pair"},
    ]
    plan = {"tasks": [{"target_point": None, **row} for row in tasks], "day": "2026-11-14",
            "generated_at": "2026-11-14T08:00:00Z", "completed_minutes": 3}
    monkeypatch.setattr(get_settings(), "r7_compat_projection", True)
    monkeypatch.setattr(plan_policy, "build_daily_plan", lambda *a, **kw: copy.deepcopy(plan))
    body = get(client, "/api/today")
    assert body["total"] == body["estimated_minutes"] == 0
    assert body["completed"] is False
    plan["tasks"] = []
    assert get(client, "/api/today")["completed"] is True
