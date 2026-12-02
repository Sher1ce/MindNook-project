from collections import Counter
from datetime import datetime

import pytest
from sqlalchemy import func, select, update

from app import db
from app.routers.system import quotes as router_quotes
from app.config import get_settings
from app.data.quotes_seed import QUOTES
from app.models import DailyQuote, QuoteFavorite, QuotePreference


@pytest.fixture
def clock(monkeypatch):
    timestamp = datetime(2026, 11, 8, 12, 0)
    monkeypatch.setattr(router_quotes, "now", lambda: timestamp)
    return timestamp


def today(client, **params):
    response = client.get("/api/quotes/today", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_seed_has_two_categories_and_valid_fields(client, db_session):
    rows = db_session.scalars(select(DailyQuote)).all()
    assert len(rows) == len(QUOTES)
    counts = Counter(row.category for row in rows)
    assert counts["inspiration"] >= 40
    assert counts["reflection"] >= 40
    assert {row.category for row in rows} == {"inspiration", "reflection"}
    assert len({row.text for row in rows}) == len(rows)
    for row in rows:
        assert 0 < len(row.text) <= 40
        assert row.author and row.source
        assert row.source.startswith("《")
        assert row.active is True
        assert row.tags is None or isinstance(row.tags, list)


def test_seed_repeated_init_is_idempotent(client, db_session):
    before = db_session.scalar(select(func.count()).select_from(DailyQuote))
    first = db_session.scalar(select(func.count()).select_from(QuoteFavorite))
    db.init_db()
    db.init_db()
    db_session.expire_all()
    assert db_session.scalar(select(func.count()).select_from(DailyQuote)) == before == len(QUOTES)
    assert db_session.scalar(select(func.count()).select_from(QuoteFavorite)) == first


def test_today_is_stable_within_same_day(client, clock):
    first = today(client)
    second = today(client)
    assert first == second
    assert first["date"] == "2026-11-08"
    assert first["favorite"] is False
    quote = first["quote"]
    assert set(quote) == {"id", "text", "author", "source", "category"}
    assert quote["category"] in {"inspiration", "reflection"}
    assert 0 < len(quote["text"]) <= 40


def test_today_changes_on_next_day(client, monkeypatch):
    monkeypatch.setattr(router_quotes, "now", lambda: datetime(2026, 11, 8, 12, 0))
    first = today(client)
    monkeypatch.setattr(router_quotes, "now", lambda: datetime(2026, 11, 9, 12, 0))
    second = today(client)
    assert first["date"] == "2026-11-08"
    assert second["date"] == "2026-11-09"
    assert first["quote"]["id"] != second["quote"]["id"]


def test_today_category_filter(client, clock):
    inspiration = today(client, category="inspiration")
    reflection = today(client, category="reflection")
    everything = today(client, category="all")
    assert inspiration["quote"]["category"] == "inspiration"
    assert reflection["quote"]["category"] == "reflection"
    assert everything["quote"]["category"] in {"inspiration", "reflection"}
    # 同一天不同类别的候选池相互独立。
    assert inspiration["quote"] != reflection["quote"]


def test_today_invalid_category_is_rejected(client, clock):
    response = client.get("/api/quotes/today", params={"category": "history"})
    assert response.status_code == 422
    assert "category" in response.json()["detail"]


def test_preferences_defaults_and_are_read_only(client, db_session):
    response = client.get("/api/quotes/preferences")
    assert response.status_code == 200
    assert response.json() == {"quote_categories": "all", "quote_enabled": True}
    assert db_session.get(QuotePreference, "local") is None


def test_preferences_drive_default_category_and_can_disable(client, clock, db_session):
    response = client.put("/api/quotes/preferences", json={"quote_categories": "reflection"})
    assert response.status_code == 200, response.text
    assert response.json() == {"quote_categories": "reflection", "quote_enabled": True}
    assert today(client)["quote"]["category"] == "reflection"
    # 显式查询参数覆盖偏好。
    assert today(client, category="inspiration")["quote"]["category"] == "inspiration"

    response = client.put("/api/quotes/preferences", json={"quote_enabled": False})
    assert response.status_code == 200
    disabled = today(client)
    assert disabled["quote"] is None
    assert disabled["favorite"] is False
    assert disabled["date"] == "2026-11-08"

    # 部分更新不会清掉之前的类别选择。
    data = client.get("/api/quotes/preferences").json()
    assert data == {"quote_categories": "reflection", "quote_enabled": False}
    client.put("/api/quotes/preferences", json={"quote_enabled": True})
    assert today(client)["quote"] is not None


def test_preferences_reject_unknown_fields_and_bad_values(client):
    assert client.put("/api/quotes/preferences", json={"categories": "all"}).status_code == 422
    assert client.put("/api/quotes/preferences", json={"quote_categories": "poem"}).status_code == 422


def test_favorite_lifecycle_and_detail(client, clock):
    quote = today(client)["quote"]
    url = f"/api/quotes/{quote['id']}/favorite"

    response = client.post(url)
    assert response.status_code == 200, response.text
    assert response.json() == {"quote_id": quote["id"], "favorite": True}
    # 幂等重复收藏。
    assert client.post(url).json() == {"quote_id": quote["id"], "favorite": True}

    detail = client.get(f"/api/quotes/{quote['id']}")
    assert detail.status_code == 200
    assert detail.json()["favorite"] is True
    assert detail.json()["text"] == quote["text"]
    assert today(client)["favorite"] is True

    favorites = client.get("/api/quotes/favorites").json()
    assert [item["id"] for item in favorites] == [quote["id"]]

    assert client.delete(url).json() == {"quote_id": quote["id"], "favorite": False}
    assert client.delete(url).json() == {"quote_id": quote["id"], "favorite": False}
    assert client.get("/api/quotes/favorites").json() == []
    assert client.get(f"/api/quotes/{quote['id']}").json()["favorite"] is False
    assert today(client)["favorite"] is False


def test_favorite_unknown_quote_returns_404(client):
    assert client.get("/api/quotes/not-a-quote").status_code == 404
    assert client.post("/api/quotes/not-a-quote/favorite").status_code == 404
    assert client.delete("/api/quotes/not-a-quote/favorite").status_code == 404


def test_favorites_and_preferences_are_isolated_per_user(client, db_session, monkeypatch):
    quote = today(client)["quote"]
    client.post(f"/api/quotes/{quote['id']}/favorite")
    client.put("/api/quotes/preferences", json={"quote_enabled": False})

    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get("/api/quotes/favorites").json() == []
    assert client.get("/api/quotes/preferences").json() == {
        "quote_categories": "all", "quote_enabled": True,
    }
    assert client.get(f"/api/quotes/{quote['id']}").json()["favorite"] is False
    # 另一用户可独立收藏同一条名言。
    client.post(f"/api/quotes/{quote['id']}/favorite")
    assert [item["id"] for item in client.get("/api/quotes/favorites").json()] == [quote["id"]]

    monkeypatch.setattr(get_settings(), "default_user_id", "local")
    assert [item["id"] for item in client.get("/api/quotes/favorites").json()] == [quote["id"]]
    assert client.get("/api/quotes/preferences").json()["quote_enabled"] is False
    assert db_session.scalar(select(func.count()).select_from(QuoteFavorite)) == 2


def test_inactive_quotes_disappear_from_all_reads(client, db_session, clock):
    quote = today(client)["quote"]
    client.post(f"/api/quotes/{quote['id']}/favorite")
    db_session.execute(update(DailyQuote).where(DailyQuote.id == quote["id"]).values(active=False))
    db_session.commit()

    assert client.get("/api/quotes/favorites").json() == []
    assert client.get(f"/api/quotes/{quote['id']}").status_code == 404
    assert client.post(f"/api/quotes/{quote['id']}/favorite").status_code == 404


def test_empty_category_pool_returns_no_quote(client, db_session, clock):
    db_session.execute(update(DailyQuote).where(
        DailyQuote.category == "inspiration").values(active=False))
    db_session.commit()
    data = today(client, category="inspiration")
    assert data["quote"] is None
    assert data["favorite"] is False
    assert today(client, category="reflection")["quote"] is not None
