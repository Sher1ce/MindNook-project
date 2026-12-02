"""知域 R1: weakness follows six levels despite contradictory legacy caches."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import literal, select
from sqlalchemy.sql import visitors

from app.models import KnowledgePoint, Subject, now
from app.services.knowledge import mastery_policy as policy
from app.services.knowledge.knowledge_evidence import STATUSES


@pytest.mark.parametrize("index,status", enumerate(STATUSES))
def test_six_level_boundaries(index, status):
    assert policy.is_weak(status) is (index < 3)
    assert policy.is_weak(SimpleNamespace(understanding_status=status, mastery=100 - index * 20)) is (index < 3)
    assert policy.progress_percent(status, 0) == index * 20
    assert policy.progress_percent(status, 1000) == index * 20


@pytest.mark.parametrize("status", [None, "未接触", "初步理解", "已掌握", "unknown", *STATUSES])
def test_sql_and_python_predicate_match(db_session, status):
    # NULL is tested as an SQL scalar because the current schema forbids storing it.
    column = KnowledgePoint.understanding_status.expression
    expression = visitors.replacement_traverse(
        policy.weak_condition(), {},
        lambda node: literal(status) if node.compare(column) else None,
    )
    assert db_session.scalar(select(expression)) is policy.is_weak(status)


@pytest.fixture
def six_points(db_session):
    subject = Subject(id="policy-subject", name="统一口径")
    second = Subject(id="policy-second", name="另一学科")
    db_session.add_all([subject, second])
    db_session.flush()
    names = ("零初识", "壹印象", "贰跟练", "叁独立", "肆稳定", "伍解释")
    rows = [KnowledgePoint(
        id=f"policy-{index}", name=name, subject_id=subject.id,
        understanding_status=status, mastery=100 if index < 3 else 0,
        wrong_count=0 if index < 3 else 99, review_count=100, review_correct=100,
        last_activity_at=now() - timedelta(days=60),
    ) for index, (name, status) in enumerate(zip(names, STATUSES))]
    db_session.add_all(rows)
    db_session.commit()
    return subject, second, rows


def test_today_report_profile_and_weekly_share_weak_set(client, db_session, six_points):
    subject, _, rows = six_points
    expected = [row.id for row in rows[:3]]
    today = client.get("/api/today").json()["knowledge_points"]["items"]
    profile = client.get("/api/profile/insights").json()["weak_points"]
    response = client.get("/api/learning/report", params={"subject_id": subject.id})
    assert response.status_code == 200, response.text
    section = response.json()["markdown"].split("## 薄弱点\n", 1)[1].split("\n## ", 1)[0]
    assert [item["id"] for item in today] == expected
    assert [item["id"] for item in profile] == expected
    assert [row.name for row in rows if row.name in section] == [row.name for row in rows[:3]]
    assert [item["mastery"] for item in profile] == [0, 20, 40]
    weekly = client.get("/api/learning/insights/weekly-report", params={"subject_id": subject.id}).json()
    assert [item["knowledge_point_id"] for item in weekly["stats"]["weak_points"]] == expected
    for period in ("daily", "weekly"):
        snapshot = client.get(f"/api/learning/insights/{period}", params={"subject_id": subject.id}).json()
        assert [item["knowledge_point_id"] for item in snapshot["weak_points"]] == expected
    assert [point.id for point in policy.weak_points(db_session, subject.id)] == expected
    heatmap = client.get("/api/mastery/map").json()
    assert [item["id"] for item in heatmap["weak"]] == expected
    cram = client.get("/api/cram/today").json()
    assert cram["summary"]["weak"] == 3 and cram["summary"]["critical"] == 2
    listing = client.get("/api/knowledge-points", params={"sort": "mastery"}).json()
    assert [item["id"] for item in listing] == [row.id for row in rows]


def test_query_owner_subject_limits_and_shared_order(client, db_session, six_points):
    subject, second, rows = six_points
    db_session.add_all([
        KnowledgePoint(id="foreign", user_id="other", name="私密", subject_id=subject.id),
        KnowledgePoint(id="other-subject", subject_id=second.id, name="其他"),
        KnowledgePoint(id="policy-extra", subject_id=subject.id, name="另一个见过",
                       understanding_status=STATUSES[1], wrong_count=4, mastery=100),
    ])
    db_session.commit()
    expected = [rows[0].id, "policy-extra", rows[1].id, rows[2].id]
    assert [p.id for p in policy.weak_points(db_session, subject.id)] == expected
    assert [p.id for p in policy.weak_points(db_session, subject.id, 2)] == expected[:2]
    assert policy.weak_points(db_session, subject.id, 0) == []
    assert policy.weak_points(db_session, "missing") == []
    assert [p.id for p in policy.weak_points(db_session, user_id="other")] == ["foreign"]
    with pytest.raises(ValueError):
        policy.weak_points(db_session, limit=-1)
    weekly = client.get("/api/learning/insights/weekly-report").json()["stats"]
    per_subject = {item["subject_id"]: item["weak_points"] for item in weekly["subjects"]}
    assert {item["knowledge_point_id"] for item in per_subject[second.id]} == {"other-subject"}
    assert all(item["subject_id"] == subject.id for item in per_subject[subject.id])


def test_same_name_group_uses_actual_weak_member(client, db_session):
    db_session.add_all([
        KnowledgePoint(id="group-strong", name="同名知识", understanding_status=STATUSES[4],
                       created_at=now() - timedelta(days=2), wrong_count=99),
        KnowledgePoint(id="group-weak", name=" 同名知识 ", understanding_status=STATUSES[2],
                       created_at=now() - timedelta(days=1), mastery=100),
    ])
    db_session.commit()
    assert [item["id"] for item in client.get("/api/today").json()["knowledge_points"]["items"]] == ["group-weak"]
    assert client.get("/api/cram/today").json()["summary"] == {"total": 1, "weak": 1, "critical": 0}


def test_same_name_strong_points_are_not_downgraded_by_missing_evidence(client, db_session):
    db_session.add_all([
        KnowledgePoint(id="strong-first", name="同名强知识", understanding_status=STATUSES[4]),
        KnowledgePoint(id="strong-second", name=" 同名强知识 ", understanding_status=STATUSES[5]),
    ])
    db_session.commit()
    assert client.get("/api/today").json()["knowledge_points"]["items"] == []
    assert client.get("/api/cram/today").json()["summary"] == {"total": 1, "weak": 0, "critical": 0}
