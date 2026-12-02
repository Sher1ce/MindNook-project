from datetime import datetime, timedelta

import pytest

from app.models import KnowledgePoint, KnowledgePrerequisite, MistakeState, Subject
from app.services.knowledge import insights


URL = "/api/learning/insights/weekly-report"
START = datetime(2026, 11, 3, 16)
END = START + timedelta(days=7)
SECTION = "## 高频错因与前置卡点"


@pytest.fixture(autouse=True)
def weekly_clock(monkeypatch):
    monkeypatch.setattr(insights, "today", lambda: "2026-11-10")


def add_subject(db, name, user_id="local"):
    subject = Subject(name=name, user_id=user_id)
    db.add(subject)
    db.flush()
    return subject


def add_point(db, subject, name):
    point = KnowledgePoint(name=name, subject_id=subject.id, user_id=subject.user_id)
    db.add(point)
    db.flush()
    return point


def add_mistake(db, key, *, updated_at=START, **fields):
    db.add(MistakeState(item_key=key, created_at=START - timedelta(days=30),
                        updated_at=updated_at, **fields))


def add_prerequisite(db, target, prerequisite, user_id="local"):
    db.add(KnowledgePrerequisite(point_id=target.id, prerequisite_id=prerequisite.id,
                                 user_id=user_id))


def report(client, subject=None):
    response = client.get(URL, params={"subject_id": subject.id} if subject else {})
    assert response.status_code == 200, response.text
    return response.json()


def test_weekly_error_tags_rank_scoped_rows_once_and_respect_window(client, db_session):
    math = add_subject(db_session, "数学")
    physics = add_subject(db_session, "物理")
    math_point = add_point(db_session, math, "连续性")
    second_point = add_point(db_session, math, "极限")
    physics_point = add_point(db_session, physics, "能量")
    add_mistake(db_session, "explicit", subject_id=math.id,
                point_ids=[math_point.id, second_point.id], error_tag="formula", cause="概念混淆")
    add_mistake(db_session, "inferred", point_ids=[math_point.id], cause="公式记混",
                updated_at=END - timedelta(microseconds=1))
    add_mistake(db_session, "subject-only", subject_id=math.id, error_tag="calculation")
    add_mistake(db_session, "point-only", point_ids=[math_point.id], error_tag="concept")
    add_mistake(db_session, "below-cutoff", subject_id=math.id, error_tag="method")
    add_mistake(db_session, "too-old", subject_id=math.id, error_tag="calculation",
                updated_at=START - timedelta(microseconds=1))
    add_mistake(db_session, "at-end", subject_id=math.id, error_tag="concept", updated_at=END)
    add_mistake(db_session, "out-of-scope", subject_id=physics.id,
                point_ids=[physics_point.id], error_tag="calculation")
    db_session.commit()

    result = report(client, math)
    assert result["stats"]["has_records"] is False
    assert result["stats"]["top_error_tags"] == [
        {"tag": "formula", "label": "公式/定理记错", "count": 2},
        {"tag": "calculation", "label": "计算失误", "count": 1},
        {"tag": "concept", "label": "概念不清", "count": 1},
    ]
    assert SECTION in result["markdown"]
    assert "公式/定理记错（2 条）" in result["markdown"]


def test_weekly_bottleneck_takes_priority_and_preserves_path_scope(client, db_session):
    math = add_subject(db_session, "数学")
    foundations = add_subject(db_session, "基础")
    target = add_point(db_session, math, "偏导")
    prerequisite = add_point(db_session, foundations, "极限")
    other_target = add_point(db_session, foundations, "连续性")
    add_prerequisite(db_session, target, prerequisite)
    add_prerequisite(db_session, other_target, prerequisite)
    db_session.commit()

    result = report(client, math)
    assert result["stats"]["weak_points"][0]["name"] == target.name
    assert result["stats"]["prerequisite_bottlenecks"] == [{
        "id": prerequisite.id, "name": prerequisite.name, "subject_id": foundations.id,
        "understanding_status": prerequisite.understanding_status, "blocked_weak_count": 1,
    }]
    assert result["next_steps"][0].startswith("先补前置知识点「极限」")
    assert len(result["next_steps"]) == 2
    assert "极限（阻塞 1 个薄弱知识点）" in result["markdown"]
    assert report(client)["stats"]["prerequisite_bottlenecks"][0]["blocked_weak_count"] == 2


def test_weekly_insights_isolate_users_and_ignore_foreign_edges(client, db_session):
    own = add_subject(db_session, "数学")
    foreign = add_subject(db_session, "私有学科", user_id="other")
    own_point = add_point(db_session, own, "极限")
    foreign_point = add_point(db_session, foreign, "私有卡点")
    add_mistake(db_session, "owned", point_ids=[own_point.id], error_tag="concept")
    add_mistake(db_session, "foreign", user_id="other", subject_id=own.id,
                point_ids=[own_point.id], error_tag="method")
    add_mistake(db_session, "foreign-scope", subject_id=foreign.id,
                point_ids=[foreign_point.id], error_tag="reading")
    add_prerequisite(db_session, own_point, foreign_point)
    add_prerequisite(db_session, foreign_point, own_point, user_id="other")
    db_session.commit()

    for result in (report(client), report(client, own)):
        assert result["stats"]["top_error_tags"] == [{"tag": "concept", "label": "概念不清", "count": 1}]
        bottlenecks = result["stats"]["prerequisite_bottlenecks"]
        assert [(item["id"], item["blocked_weak_count"]) for item in bottlenecks] == [(own_point.id, 0)]
        assert result["next_steps"][0].startswith("优先复习「极限」")
        assert "私有" not in result["markdown"]


def test_weekly_insights_are_empty_without_current_matching_data(client, db_session):
    subject = add_subject(db_session, "数学")
    add_mistake(db_session, "old", subject_id=subject.id, error_tag="reading",
                updated_at=START - timedelta(days=1))
    db_session.commit()

    result = report(client, subject)
    assert result["stats"]["top_error_tags"] == result["stats"]["prerequisite_bottlenecks"] == []
    assert f"{SECTION}\n\n暂无\n" in result["markdown"]


def test_weekly_insights_degrade_only_bottleneck_recommendations_on_cycle(client, db_session):
    subject = add_subject(db_session, "数学")
    target = add_point(db_session, subject, "连续性")
    prerequisite = add_point(db_session, subject, "极限")
    add_prerequisite(db_session, target, prerequisite)
    add_prerequisite(db_session, prerequisite, target)
    add_mistake(db_session, "tag", subject_id=subject.id, error_tag="reading")
    db_session.commit()

    result = report(client, subject)
    assert result["stats"]["prerequisite_bottlenecks"] == []
    assert result["stats"]["top_error_tags"][0]["tag"] == "reading"
    assert "审题/条件遗漏（1 条）" in result["markdown"]
    assert result["next_steps"][0].startswith("优先复习")
