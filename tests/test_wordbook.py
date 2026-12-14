from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import WordReview, now
from app.config import get_settings
from app.services.review import wordbook as service
from app.services.agent import websearch


def add(client, word="abandon"):
    r = client.post("/api/wordbook", json={"word": word})
    assert r.status_code == 200, r.text
    return r.json()


def test_dictionary(client):
    assert len(service.load_words()) == 5805
    for query in ("aband", "放弃"):
        r = client.get("/api/words/search", params={"q": query, "limit": 500})
        assert r.status_code == 200
        assert "abandon" in [e["word"] for e in r.json()["local"]]
    assert client.get("/api/words/ABANDON").json()["in_wordbook"] is False
    add(client)
    assert client.get("/api/words/abandon").json()["in_wordbook"] is True
    assert client.get("/api/words/zzunknownzz").status_code == 404
    assert client.get("/api/words/search?q=").json()["local"] == []


def test_crud(client):
    first = add(client, " ABANDON ")
    assert first == add(client)
    assert client.get("/api/wordbook").json() == [first]
    assert client.get("/api/wordbook?status=learning").json() == []
    assert len(client.get("/api/wordbook?due=true").json()) == 1
    assert client.delete("/api/wordbook/ABANDON").json() == {"ok": True}
    assert client.get("/api/wordbook").json() == []
    assert client.delete("/api/wordbook/abandon").status_code == 404
    assert add(client, "zzunknownzz")["translation"] == []


@pytest.mark.parametrize("word", ["", "   ", "a" * 101])
def test_invalid_words(client, word):
    for path in ("/api/wordbook", "/api/words/lookup"):
        assert client.post(path, json={"word": word}).status_code == 422
    if word:
        assert client.post(f"/api/wordbook/{word}/review", json={"result": "known"}).status_code == 422
        assert client.delete(f"/api/wordbook/{word}").status_code == 422


def test_reviews(client, db_session):
    add(client)
    before = now()
    known = client.post("/api/wordbook/abandon/review", json={"result": "known"}).json()
    assert known["interval_days"] == 1
    assert known["ease"] == 2.6
    assert known["mastery"] == 60
    assert known["next_due_at"] > before.isoformat()
    assert client.get("/api/wordbook?due=true").json() == []
    fuzzy = client.post("/api/wordbook/abandon/review", json={"result": "fuzzy"}).json()
    assert fuzzy["interval_days"] == 2 and fuzzy["mastery"] == 60
    forgot = client.post("/api/wordbook/abandon/review", json={"result": "forgot"}).json()
    assert forgot["interval_days"] == 0 and forgot["mastery"] == 45
    item = client.get("/api/wordbook").json()[0]
    assert item["review_count"] == 3 and item["wrong_count"] == 1 and item["correct_count"] == 1
    assert item["ease"] == pytest.approx(2.4)
    assert len(client.get("/api/wordbook?due=true").json()) == 1
    logs = db_session.scalars(select(WordReview)).all()
    assert [i.result for i in logs] == ["known", "fuzzy", "forgot"]
    assert client.post("/api/wordbook/abandon/review", json={"result": "bad"}).status_code == 422
    assert client.post("/api/wordbook/zzunknownzz/review", json={"result": "known"}).status_code == 404


@pytest.mark.parametrize("result,interval,ease,expected,status", [
    ("known", 24, 2.5, 60, "learning"), ("known", 25, 2.5, 62, "mastered"),
    ("known", 40, 2.8, 112, "mastered"), ("forgot", 100, 1.3, 0, "learning"),
    ("fuzzy", 10, 2.5, 15, "learning"),
])
def test_srs_boundaries(client, db_session, result, interval, ease, expected, status):
    add(client)
    item = service.get(db_session, "local", "abandon")
    item.interval_days, item.ease = interval, ease
    db_session.commit()
    r = client.post("/api/wordbook/abandon/review", json={"result": result}).json()
    assert r["interval_days"] == expected and r["status"] == status
    assert 1.3 <= r["ease"] <= 2.8


def test_today_stats(client, db_session):
    add(client)
    add(client, "ability")
    item = service.get(db_session, "local", "ability")
    item.status = "mastered"
    item.due_at = now() + timedelta(days=80)
    db_session.commit()
    tasks = client.get("/api/wordbook/today?new=3&review=1").json()
    assert tasks[0]["mode"] == "review" and tasks[0]["word"]["word"] == "abandon"
    expected = sorted((e for e in service.load_words().values() if e["word"] not in {"abandon", "ability"}), key=service.frequency)[:3]
    assert [t["word"]["word"] for t in tasks[1:]] == [e["word"] for e in expected]
    assert all(t["user_word"] is None and t["mode"] == "new" for t in tasks[1:])
    stats = client.get("/api/wordbook/stats").json()
    assert {k: stats[k] for k in ("total", "due_today", "new_today", "mastered")} == dict(total=2, due_today=1, new_today=2, mastered=1)
    for level in ("cet4", "cet6"):
        assert stats[level + "_total"] == sum(level in e["levels"] for e in service.load_words().values())
    assert client.get("/api/wordbook/today?new=0&review=0").json() == []


def test_lookup_offline_and_web(client, monkeypatch):
    assert client.post("/api/words/lookup", json={"word": "abandon"}).json()["web"] == []
    assert client.post("/api/words/lookup", json={"word": "zzunknownzz"}).status_code == 503
    monkeypatch.setattr(get_settings(), "tavily_api_key", "fake")
    def unavailable(query):
        raise websearch.SearchError("上游搜索失败")

    monkeypatch.setattr(websearch, "search_web", unavailable)
    assert client.post("/api/words/lookup", json={"word": "zzunknownzz"}).status_code == 502
    calls = []

    def fake(query):
        calls.append(query)
        return [{"title": "释义", "url": "https://example.org", "snippet": "解释"}]
    monkeypatch.setattr(websearch, "search_web", fake)
    assert client.post("/api/words/lookup", json={"word": "abandon"}).json()["local"]["word"] == "abandon"
    assert not calls
    assert client.post("/api/words/lookup", json={"word": "zzunknownzz"}).json()["web"][0]["snippet"] == "解释"
    assert len(calls) == 1


def test_missing_dictionary(client, monkeypatch, tmp_path):
    monkeypatch.setattr(service, "WORDLIST_PATH", tmp_path / "missing.json")
    assert not service.wordlist_available()
    response = client.get("/api/words/search?q=aband").json()
    assert response["local"] == [] and "词库" in response["message"]
    assert client.get("/api/words/abandon").status_code == 404
    assert client.get("/api/wordbook/today").json() == []
    assert add(client)["translation"] == []


def test_frequency_and_search(monkeypatch):
    entries = [{"word": w, "translation": ["测试"], **extra} for w, extra in [
        ("abandon", {}), ("abacus", {"frq": 2}), ("zab", {"frq": 1}), ("abate", {"frq": 0})]]
    monkeypatch.setattr(service, "load_words", lambda: {e["word"]: e for e in entries})
    assert [e["word"] for e in service.search("ab")] == ["abacus", "abandon", "abate", "zab"]
    assert [e["word"] for e in service.search("测试")] == ["zab", "abacus", "abandon", "abate"]
    assert service.search("abandno")[0]["word"] == "abandon"


def test_user_isolation(client, monkeypatch):
    add(client)
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get("/api/wordbook").json() == []
    assert client.get("/api/wordbook/stats").json()["total"] == 0
    assert client.delete("/api/wordbook/abandon").status_code == 404
    assert client.post("/api/wordbook/abandon/review", json={"result": "forgot"}).status_code == 200
    assert client.get("/api/wordbook").json()[0]["wrong_count"] == 1
    monkeypatch.setattr(get_settings(), "default_user_id", "local")
    assert client.get("/api/wordbook").json()[0]["review_count"] == 0
    assert client.get("/api/cram/today").json()["items"][0]["word"]["wrong_count"] == 0
    assert add(client)["word"] == "abandon"


def test_cram_merge(client):
    client.post("/api/knowledge-points", json={"name": "测试知识点", "importance": 5})
    add(client)
    client.post("/api/wordbook/abandon/review", json={"result": "forgot"})
    items = client.get("/api/cram/today").json()["items"]
    assert {i["type"] for i in items} == {"word", "knowledge_point"}
    assert [i["priority"] for i in items] == sorted([i["priority"] for i in items], reverse=True)
    word = next(i for i in items if i["type"] == "word")
    assert word["priority"] == 47 and "已到期" in word["reason"]
    assert len(client.get("/api/cram/today?limit=1").json()["items"]) == 1
