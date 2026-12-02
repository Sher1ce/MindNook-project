"""T35 单词例句与音标：生成、缓存、幂等、重生成、音标字段、隔离与降级。"""
import json

from app.config import get_settings
from app.llm import LLMNotConfigured
from app.services.review import wordbook as service


class CountingLLM:
    """确定性假模型：按调用次数返回不同例句，用于验证缓存与重生成。"""

    def __init__(self):
        self.example_calls = 0
        self.phonetic_calls = 0

    def chat(self, messages, json_mode=False, temperature=0.3, max_tokens=2000):
        task = messages[0]["content"]
        payload = json.loads(messages[1]["content"]) if len(messages) > 1 else {}
        word = payload.get("word", "")
        if "任务：单词例句" in task:
            self.example_calls += 1
            n = self.example_calls
            return json.dumps({"examples": [
                {"en": f"She improved her ability to plan, example {n}.",
                 "zh": f"她提高了计划能力，例句{n}。"},
                {"en": f"The test checked our ability to work together, run {n}.",
                 "zh": f"这次测试检验了合作能力，例句{n}。"},
            ]}, ensure_ascii=False)
        if "任务：单词音标" in task:
            self.phonetic_calls += 1
            return json.dumps({"phonetic_uk": "uk-test", "phonetic_us": "us-test"}, ensure_ascii=False)
        return "{}"


def install_llm(monkeypatch):
    llm = CountingLLM()
    monkeypatch.setattr(service, "get_llm", lambda: llm)
    return llm


def test_phonetic_fields_present(client):
    client.post("/api/wordbook", json={"word": "ability"})
    detail = client.get("/api/words/ability").json()
    for key in ("phonetic_uk", "phonetic_us"):
        assert isinstance(detail[key], str)
    assert detail["examples"] == []
    search = client.get("/api/words/search", params={"q": "abilit", "limit": 5}).json()
    found = next(e for e in search["local"] if e["word"] == "ability")
    assert set(("phonetic_uk", "phonetic_us", "examples")) <= set(found)
    assert found["examples"] == []
    listing = client.get("/api/wordbook").json()
    assert set(("phonetic_uk", "phonetic_us", "examples")) <= set(listing[0])


def test_phonetic_filled_via_llm(client, monkeypatch):
    llm = install_llm(monkeypatch)
    item = client.post("/api/wordbook", json={"word": "ability"}).json()
    assert item["phonetic_uk"] == "uk-test" and item["phonetic_us"] == "us-test"
    assert llm.phonetic_calls >= 1
    # 已加入后重复添加不再重复调用模型。
    client.post("/api/wordbook", json={"word": "ability"})
    assert llm.phonetic_calls == 1


def test_phonetic_prefers_local_dict(client, monkeypatch):
    monkeypatch.setattr(service, "lookup", lambda word: {
        "word": word, "phonetic": "", "phonetic_uk": "local-uk", "phonetic_us": "local-us",
        "pos": "", "translation": [], "definition": [], "levels": [],
    })
    llm = install_llm(monkeypatch)
    item = client.post("/api/wordbook", json={"word": "ability"}).json()
    assert item["phonetic_uk"] == "local-uk" and item["phonetic_us"] == "local-us"
    assert llm.phonetic_calls == 0


def test_examples_generate_cache_and_idempotent(client, monkeypatch):
    llm = install_llm(monkeypatch)
    first = client.post("/api/words/ability/examples", json={})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["cached"] is False
    assert len(body["examples"]) == 2
    assert all("en" in e and "zh" in e and e["en"] and e["zh"] for e in body["examples"])
    assert llm.example_calls == 1
    second = client.post("/api/words/ability/examples", json={})
    assert second.json()["cached"] is True
    assert second.json()["examples"] == body["examples"]
    assert llm.example_calls == 1
    assert client.get("/api/words/ability").json()["examples"] == body["examples"]


def test_examples_regenerate(client, monkeypatch):
    llm = install_llm(monkeypatch)
    first = client.post("/api/words/ability/examples", json={}).json()
    second = client.post("/api/words/ability/examples", json={"regenerate": True}).json()
    assert second["cached"] is False
    assert second["examples"] != first["examples"]
    assert llm.example_calls == 2
    assert client.get("/api/words/ability").json()["examples"] == second["examples"]


def test_examples_unknown_word_404(client):
    assert client.get("/api/words/zzunknownzz").status_code == 404
    assert client.post("/api/words/zzunknownzz/examples", json={}).status_code == 404


def test_examples_unknown_fields_422(client):
    assert client.post("/api/words/ability/examples", json={"force": True}).status_code == 422
    assert client.post("/api/words/ability/examples", json={"n": 2}).status_code == 422


def test_examples_llm_failure_degrades(client, monkeypatch):
    def boom():
        raise LLMNotConfigured("未配置 DEEPSEEK_API_KEY")
    monkeypatch.setattr(service, "get_llm", boom)
    response = client.post("/api/words/ability/examples", json={})
    assert response.status_code == 200
    body = response.json()
    assert body["examples"] == [] and body["cached"] is False
    assert body.get("message")


def test_examples_invalid_output_degrades(client, monkeypatch):
    class BadLLM:
        def chat(self, *args, **kwargs):
            return "not-json"
    monkeypatch.setattr(service, "get_llm", lambda: BadLLM())
    response = client.post("/api/words/ability/examples", json={})
    assert response.status_code == 200
    body = response.json()
    assert body["examples"] == [] and body["cached"] is False
    assert body.get("message")


def test_examples_duplicate_or_short_output_degrades(client, monkeypatch):
    class DuplicateLLM:
        def chat(self, *args, **kwargs):
            return json.dumps({"examples": [
                {"en": "same sentence", "zh": "翻译一"},
                {"en": " same   sentence ", "zh": "翻译二"},
            ]}, ensure_ascii=False)
    monkeypatch.setattr(service, "get_llm", lambda: DuplicateLLM())
    body = client.post("/api/words/ability/examples", json={}).json()
    assert body["examples"] == [] and body["cached"] is False and body.get("message")


def test_examples_user_isolation(client, monkeypatch):
    install_llm(monkeypatch)
    first = client.post("/api/words/ability/examples", json={}).json()
    assert len(first["examples"]) == 2
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get("/api/words/ability").json()["examples"] == []
    other = client.post("/api/words/ability/examples", json={}).json()
    assert other["cached"] is False and len(other["examples"]) == 2
    assert other["examples"] != first["examples"]
    monkeypatch.setattr(get_settings(), "default_user_id", "local")
    assert client.get("/api/words/ability").json()["examples"] == first["examples"]
