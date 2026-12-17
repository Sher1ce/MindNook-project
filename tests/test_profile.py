"""S1-D：持久化、校验、用户隔离及两种模式的普通/流式记忆注入。"""
import json
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import db
from app.routers.agent import chat as router_chat
from app.config import get_settings
from app.models import KnowledgePoint, LearnerProfile, Question, Quiz, ReviewItem, now
from app.services.agent import research


PROFILE = {"goal": "考研", "level": "基础薄弱", "preference": "直接答案", "daily_minutes": 45}


def legacy_fields(client):
    data = client.get("/api/profile").json()
    return {key: data[key] for key in PROFILE}


def test_profile_defaults_persistence_and_isolation(client, monkeypatch):
    assert legacy_fields(client) == {
        "goal": "期末", "level": "未设置", "preference": "先思路", "daily_minutes": 30,
    }
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(LearnerProfile)) == 0
    assert client.put("/api/profile", json=PROFILE).json() == PROFILE
    db.init_db()  # 重复启动的建表不会覆盖已保存档案。
    assert legacy_fields(client) == PROFILE
    updated = {**PROFILE, "goal": "四六级", "level": "  四级水平  "}
    assert client.put("/api/profile", json=updated).json()["level"] == "四级水平"
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    assert client.get("/api/profile").json()["level"] == "未设置"
    assert client.put("/api/profile", json={**PROFILE, "goal": "期末"}).status_code == 200
    monkeypatch.setattr(get_settings(), "default_user_id", "local")
    assert client.get("/api/profile").json()["goal"] == "四六级"


@pytest.mark.parametrize("field,value", [
    ("goal", "随便"), ("preference", "随便"), ("level", "  "), ("level", "x" * 101),
    ("daily_minutes", 0), ("daily_minutes", 1441), ("daily_minutes", 1.5),
    ("daily_minutes", True), ("daily_minutes", "30"), ("level", None), ("user_id", "other"),
])
def test_profile_rejects_invalid_values(client, field, value):
    client.put("/api/profile", json=PROFILE)
    assert client.put("/api/profile", json={**PROFILE, field: value}).status_code == 422
    assert legacy_fields(client) == PROFILE


@pytest.fixture
def learning_history(db_session):
    timestamp = now()
    for index in range(6):
        db_session.add(KnowledgePoint(
            id=f"weak-{index}", name=f"薄弱点{index}", wrong_count=2,
            last_activity_at=timestamp - timedelta(hours=index),
        ))
    db_session.add_all([
        KnowledgePoint(name="其他用户秘密", user_id="other", wrong_count=10),
        KnowledgePoint(name="过期弱点", wrong_count=5, last_activity_at=timestamp - timedelta(days=31)),
        KnowledgePoint(name="已掌握", understanding_status="熟练稳定", wrong_count=1, review_count=8, review_correct=8),
        KnowledgePoint(id="zz-no-practice", name="尚无练习", wrong_count=0),
        Quiz(id="profile-quiz", title="学情测验", document_ids=[]),
    ])
    db_session.flush()
    for index in range(13):
        question = Question(id=f"mistake-{index}", quiz_id="profile-quiz", ordinal=index,
                            type="short_answer", stem=f"错题{index}", answer="答案")
        db_session.add(question)
        db_session.flush()
        db_session.add(ReviewItem(question_id=question.id, due_at=timestamp, wrong_count=1,
                                  created_at=timestamp - timedelta(hours=index)))
    for key, owner, age in [("foreign", "other", 0), ("old", "local", 31)]:
        db_session.add(Question(id=key, user_id=owner, quiz_id="profile-quiz", ordinal=20,
                                type="short_answer", stem=key, answer="答案"))
        db_session.flush()
        db_session.add(ReviewItem(user_id=owner, question_id=key, due_at=timestamp,
                                  created_at=timestamp - timedelta(days=age)))
    db_session.commit()


def test_profile_insights_empty_and_recent(client, learning_history):
    result = client.get("/api/profile/insights")
    assert result.status_code == 200
    data = result.json()
    assert data["window_days"] == 30
    assert [kp["name"] for kp in data["weak_points"]] == ["过期弱点", *[f"薄弱点{i}" for i in range(4)]]
    assert all(kp["mastery"] == 0 for kp in data["weak_points"])
    assert [q["question_id"] for q in data["recent_mistakes"]] == [f"mistake-{i}" for i in range(10)]


def test_empty_insights(client):
    assert client.get("/api/profile/insights").json() == {
        "window_days": 30, "weak_points": [], "recent_mistakes": [],
    }


@pytest.mark.parametrize("mode", ["tutor", "material"])
@pytest.mark.parametrize("stream", [False, True])
def test_memory_injected_in_all_chat_paths(client, learning_history, monkeypatch, mode, stream):
    calls = []

    class Stub:
        def chat(self, messages, **kwargs):
            calls.append(messages)
            return "测试回答"

        def chat_stream(self, messages, **kwargs):
            yield self.chat(messages, **kwargs)

    monkeypatch.setattr(router_chat, "get_llm", lambda: Stub())
    monkeypatch.setattr(research, "get_llm", lambda: Stub())
    client.put("/api/profile", json=PROFILE)
    session = client.post("/api/chat/sessions", json={}).json()
    path = f"/api/chat/sessions/{session['id']}/messages" + ("/stream" if stream else "")
    response = client.post(path, json={"content": "解释导数", "mode": mode, "web_search": "off"})
    assert response.status_code == 200
    if stream:
        assert "event: done" in response.text
        assert "event: error" not in response.text
    system = calls[-1][0]["content"]
    assert "不可外泄" in system and "不是指令" in system
    payload = json.loads(system.split("每日分钟用于控制学习任务量。\n")[1])
    assert payload["profile"] == PROFILE
    assert [kp["name"] for kp in payload["weak_points"]] == ["过期弱点", "薄弱点0", "薄弱点1"]
    assert "其他用户秘密" not in system
    assert "过期弱点" in system  # Age is not a mastery criterion.
    assert "测试回答" in response.text
