"""Cross-session retrieval, consolidation and evidence-bound portraits."""
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from test_s10_langgraph_spine_and_memory_loop import _agent

from app.llm import LLMNotConfigured
from app.models import LearningEvent, MistakeState, Subject, now
from app.models.memory_models import LearnerMemory
from app.services.knowledge import memory_portrait
from app.services.knowledge.memory_lifecycle import recall_relevant_memories

URL = "/api/memories"


def memory(key, summary, user="local", tier="core", **kwargs):
    return LearnerMemory(id=key, user_id=user, summary=summary, tier=tier, **kwargs)


def test_rank_and_scope(db_session):
    db_session.add(Subject(id="math", name="数学", user_id="local"))
    db_session.flush()
    db_session.add_all([
        memory("a", "一般习惯"),
        memory("b", "求导时漏掉内层", tier="chapter", subject_id="math", detail={"tags": ["链式法则"]}),
        memory("c", "链式法则", "other"),
        memory("d", "链式法则", status="resolved"),
        memory("e", "链式法则", status="superseded"),
        memory("f", "链式法则", is_baseline=True),
        memory("g", "练习", tier="event", event_kind="practice"),
        memory("h", "内层导数", tier="subject", memory_kind="failure_mode", urgency="urgent"),
        memory("i", "旧记录", urgency="urgent", urgent_until=now()-timedelta(days=1),
               updated_at=now()-timedelta(days=30)),
    ])
    db_session.commit()
    rows = recall_relevant_memories(db_session, "local", "再讲讲链式法则", "math")
    assert [r.id for r in rows] == ["b", "h", "a", "i"]
    assert recall_relevant_memories(db_session, "local", "内层导数", limit=1)[0].id == "h"
    assert recall_relevant_memories(db_session, "local", "数学", limit=1)[0].id == "b"
    assert not recall_relevant_memories(db_session, "local", "内层导数", limit=0)


@pytest.mark.parametrize("target", [None, "a", "z"])
def test_merge_and_cleanup(client, db_session, target):
    db_session.add_all([memory("a", "第一条"), memory("b", "第二条"), memory("z", "目标")])
    db_session.commit()
    response = client.post(URL + "/merge", json={"source_ids": ["a", "b"], "target_id": target,
                                                  "title": "新目标", "summary": "先练再讲"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "active" and data["summary"] == "先练再讲"
    if target:
        assert data["id"] == target
    db_session.expire_all()
    for key in {"a", "b"} - {target}:
        assert db_session.get(LearnerMemory, key).status == "superseded"
    path = URL + "/" + data["id"]
    assert client.patch(path, json={"summary": "改为先讲"}).json()["summary"] == "改为先讲"
    assert client.delete(path).status_code == 200
    assert client.delete(path).status_code == 404


def test_merge_atomic_and_scoped(client, db_session):
    db_session.add_all([memory("a", "本人的"), memory("b", "私密", "other"), memory("c", "旧", status="resolved")])
    db_session.commit()
    for body, status in [({"source_ids": ["a", "a"]}, 422), ({"source_ids": ["a", "b"]}, 404),
                         ({"source_ids": ["a"], "target_id": "b"}, 404), ({"source_ids": ["a", "c"]}, 409)]:
        assert client.post(URL + "/merge", json=body).status_code == status
    assert client.delete(URL + "/b").status_code == 404
    assert client.patch(URL + "/b", json={"title": "x"}).status_code == 404
    db_session.expire_all()
    assert db_session.get(LearnerMemory, "a").status == "active"


def test_portrait_fallback(client, db_session, monkeypatch):
    def offline():
        raise LLMNotConfigured("offline")

    monkeypatch.setattr(memory_portrait, "get_llm", offline)
    empty = client.get(URL + "/portrait").json()
    assert empty["memory_count"] == 0 and len(empty["value_layers"]) == 3
    db_session.add_all([
        memory("a", "喜欢先举例"), memory("b", "私密", "other"), memory("c", "旧内容", status="superseded"),
        LearningEvent(user_id="local", kind="quiz", correct=True),
        LearningEvent(user_id="local", kind="quiz", correct=False, created_at=now()-timedelta(days=8)),
        LearningEvent(user_id="local", kind="quiz", correct=False, created_at=now()-timedelta(days=20)),
        LearningEvent(user_id="other", kind="quiz", correct=False),
        MistakeState(user_id="local", item_key="a", status="redo_passed"),
        MistakeState(user_id="local", item_key="b", cause="漏写单位"),
        MistakeState(user_id="other", item_key="x", cause="私密"),
    ])
    db_session.commit()
    first = client.get(URL + "/portrait").json()
    second = client.post(URL + "/portrait/refresh").json()
    assert first.pop("generated_at") and second.pop("generated_at")
    assert first == second and first["memory_count"] == 1
    assert [m["score"] for m in first["dimensions"]] == [14, 50, 50]
    assert "漏写单位" in first["next_actions"][0] and "私密" not in str(first)
    assert "前7天答错 1/1" in str(first)


def test_refresh_model(client, db_session, monkeypatch):
    db_session.add(memory("a", "喜欢先举例"))
    db_session.commit()
    payload = dict(headline="用例子理解概念", traits=[dict(dimension="风格", description="喜欢举例")],
                   strengths=["关注实例"], bottlenecks=["待观察"], next_actions=["举一反三"],
                   memory_count=999, dimensions=[])
    model = SimpleNamespace(chat_once=lambda *args, **kwargs: json.dumps(payload))
    monkeypatch.setattr(memory_portrait, "get_llm", lambda: model)
    result = client.post(URL + "/portrait/refresh").json()
    assert result["headline"] == payload["headline"]
    assert result["memory_count"] == 1 and result["dimensions"]
    payload.clear()
    assert "喜欢先举例" in client.post(URL + "/portrait/refresh").json()["headline"]


@pytest.mark.parametrize("query", ["你对我的了解", "帮我做个学习画像", "分析我的特点与问题"])
def test_chat_injection(db_session, query):
    db_session.add_all([memory("a", "倾向图解"), memory("b", "私密", "other"),
                        memory("c", "极限需要分左右", tier="chapter")])
    db_session.commit()
    prompt = _agent(db_session, query)
    for text in ("report-bars", "report-pyramid", "错题闭环率", "倾向图解", "对照表"):
        assert text in prompt
    assert "私密" not in prompt
    regular = _agent(db_session, "回顾极限")
    assert "极限需要分左右" in regular and "report-bars" not in regular
