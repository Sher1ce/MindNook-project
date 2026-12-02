from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models import KnowledgeEvidence, KnowledgePoint, Subject
from app.services.knowledge import mastery_map
from app.services.knowledge.knowledge_evidence import STATUSES


def point(db_session, name="应力集中", **values):
    row = KnowledgePoint(name=name, **values)
    db_session.add(row)
    db_session.commit()
    return row


def evidence(db_session, row, *, correct=True, created_at=None, user_id="local", **values):
    item = KnowledgeEvidence(knowledge_point_id=row.id, user_id=user_id,
                             correct=correct, source="quiz", **values)
    if created_at is not None:
        item.created_at = created_at
    db_session.add(item)
    db_session.commit()
    return item


def get_map(client, **params):
    response = client.get("/api/mastery/map", params=params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("heat,status", enumerate(STATUSES))
def test_status_mapping(client, db_session, heat, status):
    row = point(db_session, understanding_status=status)
    result = get_map(client)
    item = result["points"][0]
    assert item["id"] == row.id
    assert (item["status"], item["heat"], item["evidence_count"]) == (status, heat, 0)
    assert result["subjects"][0]["levels"] == {name: int(name == status) for name in STATUSES}
    assert result["summary"] == {"total": 1, "mastered": int(heat >= 3),
                                 "learning": int(0 < heat < 3), "untouched": int(heat == 0),
                                 "accuracy_7d": None}


def test_aggregation_and_subject_filter(client, db_session):
    first, second, empty = [Subject(name=name) for name in ("力学", "数学", "英语")]
    db_session.add_all([first, second, empty])
    db_session.commit()
    for index, status in enumerate(STATUSES):
        point(db_session, name=f"概念{index}", subject_id=first.id if index < 3 else second.id,
              understanding_status=status)
    result = get_map(client)
    assert result["summary"] == {"total": 6, "mastered": 3, "learning": 2,
                                 "untouched": 1, "accuracy_7d": None}
    assert {subject["name"]: subject["total"] for subject in result["subjects"]} == {"力学": 3, "数学": 3, "英语": 0}
    assert all(sum(subject["levels"].values()) == subject["total"] for subject in result["subjects"])
    filtered = get_map(client, subject_id=first.id)
    assert len(filtered["subjects"]) == 1
    assert len(filtered["points"]) == 3
    assert all(item["subject_name"] == "力学" for item in filtered["weak"])
    assert filtered["summary"]["mastered"] == 0
    assert get_map(client, subject_id="") == result


def test_empty_data_and_empty_subject(client, db_session):
    empty = {"subjects": [], "points": [], "weak": [], "summary": {
        "total": 0, "mastered": 0, "learning": 0, "untouched": 0, "accuracy_7d": None}}
    assert get_map(client) == empty
    subject = Subject(name="新学科")
    db_session.add(subject)
    db_session.commit()
    result = get_map(client, subject_id=subject.id)
    assert result["summary"] == empty["summary"]
    assert result["points"] == result["weak"] == []
    assert result["subjects"] == [{"id": subject.id, "name": subject.name, "total": 0,
                                   "levels": dict.fromkeys(STATUSES, 0)}]


def test_evidence_counts_wrong_counts_activity_and_rolling_accuracy(client, db_session, monkeypatch):
    clock = datetime(2026, 11, 10, 4)
    monkeypatch.setattr(mastery_map, "now", lambda: clock)
    subject = Subject(name="力学")
    db_session.add(subject)
    db_session.commit()
    row = point(db_session, subject_id=subject.id, wrong_count=1, last_activity_at=clock - timedelta(days=9))
    evidence(db_session, row, correct=False, created_at=clock - timedelta(days=8))
    evidence(db_session, row, correct=False, created_at=clock - timedelta(days=7))
    evidence(db_session, row, created_at=clock - timedelta(days=1))
    evidence(db_session, row, created_at=clock)
    evidence(db_session, row, correct=False, created_at=clock - timedelta(days=7, microseconds=1))
    evidence(db_session, row, correct=False, created_at=clock + timedelta(days=1))
    evidence(db_session, row, correct=False, created_at=clock, user_id="other")
    result = get_map(client)
    item = result["points"][0]
    assert item["evidence_count"] == 6
    assert item["wrong_count"] == 4
    assert item["last_activity_at"] == (clock + timedelta(days=1)).isoformat() + "+00:00"
    assert result["summary"]["accuracy_7d"] == 66.7
    assert get_map(client, subject_id=subject.id)["summary"]["accuracy_7d"] == 66.7
    assert item["heat"] == 0  # Evidence count never upgrades the maintained status by itself.


def test_accuracy_is_scoped_to_subject_and_zero_is_not_missing(client, db_session):
    first, second = Subject(name="数学"), Subject(name="英语")
    db_session.add_all([first, second])
    db_session.commit()
    wrong = point(db_session, subject_id=first.id)
    correct = point(db_session, subject_id=second.id)
    evidence(db_session, wrong, correct=False)
    evidence(db_session, correct)
    assert get_map(client)["summary"]["accuracy_7d"] == 50
    assert get_map(client, subject_id=first.id)["summary"]["accuracy_7d"] == 0
    assert get_map(client, subject_id=second.id)["summary"]["accuracy_7d"] == 100


def test_weak_limit_priority_reasons_and_stored_wrong_count(client, db_session):
    for index in range(12):
        point(db_session, name=f"概念{index:02}", wrong_count=index, understanding_status=STATUSES[index % 5])
    result = get_map(client)
    assert len(result["weak"]) == 8
    assert [item["wrong_count"] for item in result["weak"]] == [10, 5, 0, 11, 6, 1, 7, 2]
    assert all(item["reason"] for item in result["weak"])
    assert set(result["weak"][0]) == {"id", "name", "subject_name", "status", "wrong_count", "reason"}


def test_mastered_without_mistakes_is_not_weak(client, db_session):
    point(db_session, understanding_status="熟练稳定")
    assert get_map(client)["weak"] == []


def test_user_isolation_including_malformed_cross_owner_links(client, db_session, monkeypatch):
    own, foreign = Subject(name="自己的学科"), Subject(name="私有学科", user_id="other")
    db_session.add_all([own, foreign])
    db_session.commit()
    visible = point(db_session, subject_id=own.id)
    hidden = point(db_session, name="私有知识点", user_id="other", subject_id=foreign.id, wrong_count=9)
    point(db_session, name="错误归属", subject_id=foreign.id)
    point(db_session, name="他人指向自己学科", user_id="other", subject_id=own.id)
    evidence(db_session, visible, correct=False, user_id="other")
    evidence(db_session, hidden, user_id="local")
    result = get_map(client)
    assert [item["id"] for item in result["points"]] == [visible.id]
    assert [item["id"] for item in result["subjects"]] == [own.id]
    assert result["points"][0]["evidence_count"] == 0
    assert result["summary"]["accuracy_7d"] is None
    for identifier in (foreign.id, "missing-subject"):
        assert client.get("/api/mastery/map", params={"subject_id": identifier}).status_code == 404
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    result = get_map(client)
    assert [item["id"] for item in result["points"]] == [hidden.id]
    assert result["points"][0]["evidence_count"] == 0
    assert client.get("/api/mastery/map", params={"subject_id": own.id}).status_code == 404


def test_unassigned_and_unknown_legacy_status_are_safe_and_get_is_read_only(client, db_session):
    row = point(db_session, understanding_status="旧状态")
    before = row.version, row.updated_at, row.understanding_status
    result = get_map(client)
    assert result["points"][0]["subject_id"] is None
    assert result["points"][0]["subject_name"] == "未归属学科"
    assert result["points"][0]["heat"] == 0
    assert result["subjects"][0]["total"] == 1
    assert get_map(client) == result
    db_session.refresh(row)
    assert (row.version, row.updated_at, row.understanding_status) == before
    assert db_session.scalars(select(KnowledgeEvidence)).all() == []
