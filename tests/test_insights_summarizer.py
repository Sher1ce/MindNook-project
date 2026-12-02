"""T41 两个“老师”的后端 MVP：归纳师（知识点草稿）与学情师（日/周小结）。

模型一律用本地 fake，禁止真实调用；时间固定为北京时间 2026-11-09。
"""
import json
from datetime import datetime

import pytest
from sqlalchemy import func, select

from app import db
from app.config import get_settings
from app.models import (
    Course, CourseLesson, KnowledgeDraft, KnowledgeEvidence, KnowledgeNote,
    KnowledgePoint, LearningEvent, LectureBlock, Subject,
)
from app.services.knowledge import insights, summarizer

DAY = "2026-11-09"
SUMMARY_BODY = {"subject_id": "", "since": "2026-11-09T00:00:00"}
NOTE_MD = "这次学了变量与作用域：变量是标签，查找先局部后全局。卡在查找顺序，下次先画作用域链再做题。"


@pytest.fixture
def setup(db_session):
    subject = Subject(user_id="local", name="红岩 Python")
    other = Subject(user_id="other", name="别人的学科")
    db_session.add_all([subject, other])
    db_session.flush()
    course = Course(user_id="local", subject_id=subject.id, title="红岩 Python 课程")
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(user_id="local", course_id=course.id, order_index=1,
                          title="第一课", content_md="## 变量\n变量是标签。")
    db_session.add(lesson)
    db_session.flush()
    first = LectureBlock(course_id=course.id, lesson_id=lesson.id, order_index=1,
                         title="变量是标签",
                         content_md="Python 的变量是贴在对象上的标签。",
                         teaching_md="## 讲解\n变量不是盒子，而是贴在对象上的标签。")
    second = LectureBlock(course_id=course.id, lesson_id=lesson.id, order_index=2,
                          title="作用域查找",
                          content_md="名字查找先局部后全局。",
                          teaching_md="## 讲解\n查找顺序是 LEGB。")
    db_session.add_all([first, second])
    db_session.flush()
    db_session.add_all([
        # 2026-11-09 北京时间 10:00 = 数据库 UTC 02:00。
        LearningEvent(user_id="local", subject_id=subject.id, kind="practice",
                      block_id=first.id, correct=True, score=1.0, duration_ms=120000,
                      detail={"answer": "标签", "feedback": "回答正确。"},
                      created_at=datetime(2026, 11, 9, 2, 0)),
        LearningEvent(user_id="local", subject_id=subject.id, kind="practice",
                      block_id=second.id, correct=False, score=0.0, duration_ms=60000,
                      detail={"answer": "全局优先", "pitfall": "先局部后全局"},
                      created_at=datetime(2026, 11, 9, 2, 10)),
        LearningEvent(user_id="local", subject_id=subject.id, kind="note",
                      detail={"text": "今天卡在作用域查找顺序"},
                      created_at=datetime(2026, 11, 9, 3, 0)),
        LearningEvent(user_id="local", subject_id=subject.id, kind="practice",
                      block_id=first.id, correct=True, score=1.0, duration_ms=30000,
                      created_at=datetime(2026, 11, 8, 2, 0)),
        # 其他用户的事件不能进入当前用户的统计。
        LearningEvent(user_id="other", subject_id=subject.id, kind="practice",
                      correct=False, duration_ms=60000,
                      created_at=datetime(2026, 11, 9, 2, 30)),
    ])
    db_session.flush()
    point = KnowledgePoint(user_id="local", subject_id=subject.id, name="作用域查找",
                           understanding_status="见过")
    db_session.add(point)
    db_session.flush()
    db_session.add(KnowledgeEvidence(
        user_id="local", knowledge_point_id=point.id, correct=False, source="quiz",
        created_at=datetime(2026, 11, 9, 2, 30),
    ))
    db_session.commit()
    return {
        "subject_id": subject.id,
        "other_subject_id": other.id,
        "first_block": first.id,
        "second_block": second.id,
        "point_id": point.id,
    }


class FakeSummaryLLM:
    """返回固定 3 条草稿；第三条故意给不存在的块 id，用于验证来源清洗。"""

    def __init__(self, content=None):
        self.calls = 0
        self.payloads = []
        self.content = content

    def chat(self, messages, json_mode=False, temperature=0.3, max_tokens=2000):
        self.calls += 1
        payload = json.loads(messages[1]["content"])
        self.payloads.append(payload)
        if self.content is not None:
            return self.content
        blocks = payload.get("blocks") or []
        return json.dumps({
            "drafts": [
                {"name": "变量标签机制", "essence": "变量名只是对象的引用标签。",
                 "pitfall": "误以为变量是装值的盒子。",
                 "source_block_id": blocks[0]["block_id"] if blocks else None},
                {"name": "作用域查找顺序", "essence": "局部优先于全局，逐层向外查找。",
                 "pitfall": "误以为全局名字总先命中。",
                 "source_block_id": blocks[-1]["block_id"] if blocks else None},
                {"name": "闭包捕获时机", "essence": "闭包在调用时读取外层变量。",
                 "pitfall": "误以为定义时立即拷贝值。", "source_block_id": "missing-block"},
            ],
            "note_md": NOTE_MD,
        }, ensure_ascii=False)


@pytest.fixture
def fake_llm(monkeypatch):
    fake = FakeSummaryLLM()
    monkeypatch.setattr(summarizer, "get_llm", lambda: fake)
    return fake


def summarize(client, setup, **overrides):
    body = {"subject_id": setup["subject_id"], "since": "2026-11-09T00:00:00"}
    body.update(overrides)
    response = client.post("/api/learning/summarize", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def drafts_of(client, setup):
    response = client.get(f"/api/learning/drafts?subject_id={setup['subject_id']}")
    assert response.status_code == 200, response.text
    return response.json()


def test_summarize_payload_and_idempotency(client, setup, fake_llm):
    first = summarize(client, setup)
    assert first["cached"] is False
    assert [item["name"] for item in first["drafts"]] == [
        "变量标签机制", "作用域查找顺序", "闭包捕获时机",
    ]
    assert first["note_md"] == NOTE_MD
    assert all(item["id"] for item in first["drafts"])
    # 块按最近使用排序：先作用域块、再变量块；非法块 id 清洗为空。
    assert first["drafts"][0]["source_block_id"] == setup["second_block"]
    assert first["drafts"][1]["source_block_id"] == setup["first_block"]
    assert first["drafts"][2]["source_block_id"] is None

    # 归纳输入包含事件与讲义正文（teaching_md 优先于 content_md 存在时两者都带上）。
    payload = fake_llm.payloads[0]
    assert payload["subject"] == "红岩 Python"
    assert len(payload["events"]) == 3
    assert {item["kind"] for item in payload["events"]} == {"practice", "note"}
    assert payload["blocks"][0]["teaching_md"].endswith("查找顺序是 LEGB。")

    again = summarize(client, setup)
    assert again["cached"] is True
    assert again["drafts"] == first["drafts"]
    assert again["note_md"] == NOTE_MD
    assert fake_llm.calls == 1

    # 分钟粒度：同一分钟同一批；换一分钟视为新的一次归纳。
    next_minute = summarize(client, setup, since="2026-11-09T00:01:00")
    assert next_minute["cached"] is False
    assert fake_llm.calls == 2
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(KnowledgeNote)) == 2
        assert session.scalar(select(func.count()).select_from(KnowledgeDraft)) == 6


def test_summarize_without_records_returns_empty(client, setup, fake_llm):
    empty = summarize(client, setup, since="2026-11-10T00:00:00")
    assert empty == {"drafts": [], "note_md": "", "cached": False}
    assert fake_llm.calls == 0
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(KnowledgeNote)) == 0
        assert session.scalar(select(func.count()).select_from(KnowledgeDraft)) == 0
    assert drafts_of(client, setup) == []


def test_confirm_creates_knowledge_point_and_is_idempotent(client, setup, fake_llm):
    summarize(client, setup)
    pending = drafts_of(client, setup)
    assert [item["status"] for item in pending] == ["draft"] * 3
    target = next(item for item in pending if item["name"] == "作用域查找顺序")

    with db.SessionLocal() as session:
        before = session.scalar(select(func.count()).select_from(KnowledgePoint))

    confirmed = client.post(f"/api/learning/drafts/{target['id']}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()
    assert body["status"] == "confirmed"
    assert body["created"] is True
    assert body["draft_id"] == target["id"]

    with db.SessionLocal() as session:
        point = session.get(KnowledgePoint, body["knowledge_point_id"])
        assert point.subject_id == setup["subject_id"]
        assert point.user_id == "local"
        assert point.name == "作用域查找顺序"
        assert point.summary == "局部优先于全局，逐层向外查找。"
        assert point.detail == "误以为全局名字总先命中。"
        assert session.scalar(select(func.count()).select_from(KnowledgePoint)) == before + 1
        draft = session.get(KnowledgeDraft, target["id"])
        assert draft.status == "confirmed"
        assert draft.knowledge_point_id == point.id

    repeated = client.post(f"/api/learning/drafts/{target['id']}/confirm")
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["knowledge_point_id"] == body["knowledge_point_id"]
    assert repeated.json()["created"] is False
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(KnowledgePoint)) == before + 1

    # 已确认草稿不再出现在待确认列表；重复归纳仍返回同一批草稿。
    assert {item["name"] for item in drafts_of(client, setup)} == {"变量标签机制", "闭包捕获时机"}
    again = summarize(client, setup)
    assert any(item["id"] == target["id"] for item in again["drafts"])

    rejected = client.post(f"/api/learning/drafts/{target['id']}/reject")
    assert rejected.status_code == 409


def test_reject_blocks_confirm_and_is_idempotent(client, setup, fake_llm):
    summarize(client, setup)
    target = next(item for item in drafts_of(client, setup) if item["name"] == "闭包捕获时机")
    path = f"/api/learning/drafts/{target['id']}"
    with db.SessionLocal() as session:
        before = session.scalar(select(func.count()).select_from(KnowledgePoint))

    rejected = client.post(f"{path}/reject")
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["knowledge_point_id"] is None

    assert client.post(f"{path}/confirm").status_code == 409
    assert client.post(f"{path}/reject").status_code == 200
    with db.SessionLocal() as session:
        assert session.get(KnowledgeDraft, target["id"]).status == "rejected"
        assert session.scalar(select(func.count()).select_from(KnowledgePoint)) == before
    assert {item["name"] for item in drafts_of(client, setup)} == {"变量标签机制", "作用域查找顺序"}


def test_bad_model_output_returns_502_without_writing(client, setup, monkeypatch):
    fake = FakeSummaryLLM(content="这不是 JSON")
    monkeypatch.setattr(summarizer, "get_llm", lambda: fake)
    response = client.post("/api/learning/summarize", json={
        "subject_id": setup["subject_id"], "since": "2026-11-09T00:00:00",
    })
    assert response.status_code == 502
    assert fake.calls == 2
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(KnowledgeNote)) == 0
        assert session.scalar(select(func.count()).select_from(KnowledgeDraft)) == 0


def test_summarizer_isolated_per_user(client, setup, fake_llm, monkeypatch):
    summarize(client, setup)
    target = drafts_of(client, setup)[0]
    with db.SessionLocal() as session:
        before = session.scalar(select(func.count()).select_from(KnowledgePoint))

    # 别人的学科对当前用户不可见。
    assert client.post("/api/learning/summarize", json={
        "subject_id": setup["other_subject_id"],
    }).status_code == 404
    assert client.get(
        f"/api/learning/drafts?subject_id={setup['other_subject_id']}"
    ).status_code == 404

    monkeypatch.setattr(get_settings(), "default_user_id", "intruder")
    assert client.post("/api/learning/summarize", json={
        "subject_id": setup["subject_id"],
    }).status_code == 404
    assert client.get(
        f"/api/learning/drafts?subject_id={setup['subject_id']}"
    ).status_code == 404
    assert client.post(f"/api/learning/drafts/{target['id']}/confirm").status_code == 404
    assert client.post(f"/api/learning/drafts/{target['id']}/reject").status_code == 404
    assert client.get(
        f"/api/learning/insights/daily?subject_id={setup['subject_id']}"
    ).status_code == 404
    assert client.get(
        f"/api/learning/insights/weekly?subject_id={setup['subject_id']}"
    ).status_code == 404

    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(KnowledgePoint)) == before
        assert session.get(KnowledgeDraft, target["id"]).status == "draft"


def test_summarize_validation(client, setup, fake_llm):
    assert client.post("/api/learning/summarize", json={}).status_code == 422
    assert client.post("/api/learning/summarize", json={
        "subject_id": "missing",
    }).status_code == 404
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(KnowledgeNote)) == 0
    assert client.get("/api/learning/drafts").status_code == 422


def test_daily_summary_counts_events(client, setup):
    response = client.get(
        f"/api/learning/insights/daily?subject_id={setup['subject_id']}&day={DAY}"
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["date"] == DAY
    assert body["learned_blocks"] == 2
    assert body["answered"] == 2
    assert body["correct"] == 1
    assert body["duration_minutes"] == 3.0
    assert "2 个讲义块" in body["summary"]
    assert "2 道题" in body["summary"]
    assert "答对 1 道" in body["summary"]
    assert "3 分钟" in body["summary"]
    weak = body["weak_points"]
    assert len(weak) == 1
    assert weak[0]["knowledge_point_id"] == setup["point_id"]
    assert weak[0]["name"] == "作用域查找"
    assert weak[0]["understanding_status"] == "见过"
    assert weak[0]["wrong"] == 1
    assert isinstance(weak[0]["mastery"], float)
    assert "作用域查找" in body["suggestion"]


def test_daily_summary_empty_day_and_default(client, setup, monkeypatch):
    empty = client.get(
        f"/api/learning/insights/daily?subject_id={setup['subject_id']}&day=2026-11-01"
    )
    assert empty.status_code == 200, empty.text
    body = empty.json()
    assert body["summary"] == "今天还没有学习记录。"
    assert body["suggestion"]
    assert body["learned_blocks"] == 0 and body["answered"] == 0
    assert body["duration_minutes"] == 0.0
    assert [p["knowledge_point_id"] for p in body["weak_points"]] == [setup["point_id"]]
    assert body["weak_points"][0]["wrong"] == 0

    monkeypatch.setattr(insights, "today", lambda: "2026-11-01")
    default_day = client.get(f"/api/learning/insights/daily?subject_id={setup['subject_id']}")
    assert default_day.status_code == 200
    assert default_day.json()["date"] == "2026-11-01"
    assert default_day.json()["summary"] == "今天还没有学习记录。"

    for bad in ("2026-13-40", "not-a-date"):
        assert client.get(
            f"/api/learning/insights/daily?subject_id={setup['subject_id']}&day={bad}"
        ).status_code == 422


def test_weekly_summary_aggregates(client, setup, monkeypatch):
    monkeypatch.setattr(insights, "today", lambda: DAY)
    response = client.get(f"/api/learning/insights/weekly?subject_id={setup['subject_id']}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["days_active"] == 2
    assert body["events"] == 4
    assert body["accuracy"] == 0.67
    assert [item["name"] for item in body["weak_points"]] == ["作用域查找"]
    assert "2 天" in body["summary"]
    assert "4 条学习记录" in body["summary"]
    assert "67%" in body["summary"]
    assert "作用域查找" in body["summary"]
    assert "作用域查找" in body["suggestion"]

    monkeypatch.setattr(insights, "today", lambda: "2026-11-20")
    stale = client.get(f"/api/learning/insights/weekly?subject_id={setup['subject_id']}").json()
    assert [p["knowledge_point_id"] for p in stale["weak_points"]] == [setup["point_id"]]
    assert stale["weak_points"][0]["wrong"] == 0
    assert {key: value for key, value in stale.items() if key != "weak_points"} == {
        "days_active": 0, "events": 0, "accuracy": 0.0,
        "summary": "近 7 天还没有学习记录。",
        "suggestion": "先完成一次完整学习：听一个讲义块、做 1 道题，再回到这里看小结。",
    }


def test_daily_summary_wrong_without_linked_knowledge_point(client, db_session):
    subject = Subject(user_id="local", name="无证据学科")
    db_session.add(subject)
    db_session.flush()
    db_session.add(LearningEvent(
        user_id="local", subject_id=subject.id, kind="practice", correct=False,
        duration_ms=60000, created_at=datetime(2026, 11, 9, 2, 0),
    ))
    db_session.commit()
    body = client.get(
        f"/api/learning/insights/daily?subject_id={subject.id}&day={DAY}"
    ).json()
    assert body["weak_points"] == []
    assert "1 道还没做对" in body["summary"]
    assert "错题" in body["suggestion"]


def test_parse_summary_clips_long_fields_at_boundary():
    content = json.dumps({
        "drafts": [{
            "name": "超长知识点名称需要被截断到二十字以内",
            "essence": "第一段讲清概念与条件，" + "后面的解释一直继续，" * 5,
            "pitfall": "把条件记反，" + "并且忽略边界情况，" * 8,
            "source_block_id": "missing",
        }],
        "note_md": "第一句笔记内容。" + "第二句继续展开，" * 40,
    }, ensure_ascii=False)
    parsed = summarizer.parse_summary(content, set())
    draft = parsed["drafts"][0]
    assert len(draft["name"]) <= summarizer.NAME_LIMIT
    assert len(draft["essence"]) <= summarizer.ESSENCE_LIMIT
    assert draft["essence"].endswith("。")
    assert len(draft["pitfall"]) <= summarizer.PITFALL_LIMIT
    assert draft["pitfall"].endswith("。")
    assert len(parsed["note_md"]) <= summarizer.NOTE_LIMIT
    assert parsed["note_md"].endswith("。")
    assert draft["source_block_id"] is None


def test_insights_require_owned_subject(client, setup):
    assert client.get("/api/learning/insights/daily").status_code == 422
    assert client.get("/api/learning/insights/weekly").status_code == 422
    assert client.get(
        f"/api/learning/insights/daily?subject_id={setup['other_subject_id']}"
    ).status_code == 404
    assert client.get(
        f"/api/learning/insights/weekly?subject_id={setup['other_subject_id']}"
    ).status_code == 404
    assert client.get("/api/learning/insights/weekly?subject_id=missing").status_code == 404
