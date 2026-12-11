"""Q10 热力图/弱项数据接口测试：六档计数比例、NaN 防护、真薄弱过滤与分组。"""
import json
import math
from datetime import timedelta

from app.models import (
    Course,
    CourseLesson,
    KnowledgeEvidence,
    KnowledgePoint,
    LessonPoint,
    MistakeState,
    Subject,
    now,
)
from app.services.knowledge import mastery_overview
from app.services.knowledge.knowledge_evidence import STATUSES


def overview(client):
    response = client.get("/api/mastery/overview")
    assert response.status_code == 200, response.text
    return response.json()


def weak(client, **params):
    response = client.get("/api/mastery/weak", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def make_subject(db_session, name="高等数学", user_id="local"):
    row = Subject(user_id=user_id, name=name)
    db_session.add(row)
    db_session.commit()
    return row


def make_point(db_session, name, *, subject=None, status="没接触过", wrong=0,
               user_id="local", subject_id=None):
    row = KnowledgePoint(user_id=user_id, name=name,
                         subject_id=subject.id if subject else subject_id,
                         understanding_status=status, wrong_count=wrong)
    db_session.add(row)
    db_session.commit()
    return row


def test_grouped_points_are_counted_once_and_explicit_deletion_refreshes_views(client, db_session):
    subject = make_subject(db_session, "计算机网络")
    point = make_point(db_session, "传输层协议", subject=subject)
    alias = make_point(db_session, "传输层协议！", subject=subject)
    foreign = make_point(db_session, "传输层协议", user_id="another")
    add_evidence(db_session, alias)
    link_course(db_session, subject, alias)
    ids = [point.id, alias.id]
    listing = client.get("/api/knowledge-points", params={"subject_id": subject.id})
    assert listing.status_code == 200
    assert [item["id"] for item in listing.json()] == [point.id]
    detail = client.get(f"/api/knowledge-points/{alias.id}").json()
    assert detail["id"] == point.id
    assert {member["id"] for member in detail["grouped_records"]} == set(ids)
    assert overview(client)["summary"]["total"] == 1
    assert overview(client)["summary"]["changed_recently"] == 1

    rejected = client.post("/api/knowledge-points/batch-delete", json={"ids": [point.id, foreign.id]})
    assert rejected.status_code == 404
    assert overview(client)["summary"]["total"] == 1

    deleted = client.post("/api/knowledge-points/batch-delete", json={"ids": ids})
    assert deleted.status_code == 200, deleted.text
    for identifier in ids:
        assert client.get(f"/api/knowledge-points/{identifier}").status_code == 404
    assert client.get("/api/knowledge-points", params={"subject_id": subject.id}).json() == []
    assert overview(client)["summary"]["total"] == weak(client)["pending_learn_count"] == 0
    db_session.expire_all()
    assert db_session.query(Course).count() == 1
    assert db_session.query(CourseLesson).count() == 1
    assert db_session.query(KnowledgeEvidence).count() == 0
    assert db_session.get(KnowledgePoint, foreign.id) is not None


def add_evidence(db_session, point, *, correct=True, independent=False,
                 created_at=None, source="quiz", user_id=None):
    row = KnowledgeEvidence(user_id=user_id or point.user_id,
                            knowledge_point_id=point.id, correct=correct,
                            independent=independent, source=source)
    if created_at is not None:
        row.created_at = created_at
    db_session.add(row)
    db_session.commit()
    return row


def add_mistake(db_session, point, cause, *, key, user_id="local"):
    row = MistakeState(user_id=user_id, item_key=key, point_ids=[point.id],
                       subject_id=point.subject_id, cause=cause, status="pending")
    db_session.add(row)
    db_session.commit()
    return row


def link_course(db_session, subject, point, title="高等数学考点精讲"):
    course = Course(user_id=subject.user_id, subject_id=subject.id, title=title,
                    source_document_ids=[])
    db_session.add(course)
    db_session.flush()
    lesson = CourseLesson(user_id=subject.user_id, course_id=course.id,
                          order_index=1, title="第一讲")
    db_session.add(lesson)
    db_session.flush()
    db_session.add(LessonPoint(lesson_id=lesson.id, point_id=point.id, order_index=1))
    db_session.commit()
    return course, lesson


def test_overview_empty_and_zero_division_guard(client, db_session):
    assert overview(client) == {"subjects": [], "summary": {
        "total": 0, "mastered": 0, "changed_recently": 0, "pending_learn": 0}}
    subject = make_subject(db_session, "空学科")
    body = overview(client)
    group = body["subjects"][0]
    assert group["subject_id"] == subject.id and group["subject_name"] == "空学科"
    assert group["total"] == 0 and group["mastered"] == 0
    assert group["counts"] == dict.fromkeys(STATUSES, 0)
    assert group["ratios"] == dict.fromkeys(STATUSES, 0.0)
    assert all(math.isfinite(value) for value in group["ratios"].values())
    assert "NaN" not in json.dumps(body) and body["summary"]["mastered"] == 0


def test_overview_six_stage_counts_ratios_and_mastered(client, db_session):
    subject = make_subject(db_session)
    points = {}
    for index, stage in enumerate(STATUSES):
        points[stage] = make_point(db_session, f"点{index}", subject=subject, status=stage)
    extra = make_point(db_session, "点6", subject=subject, status="能独立做")
    add_evidence(db_session, points["能独立做"],
                 created_at=now() - timedelta(days=1))
    add_evidence(db_session, extra, created_at=now() - timedelta(days=3))
    add_evidence(db_session, points["见过"], created_at=now() - timedelta(days=10))
    add_evidence(db_session, points["熟练稳定"], created_at=now() - timedelta(days=20))

    body = overview(client)
    group = body["subjects"][0]
    assert group["total"] == 7
    assert group["counts"] == {"没接触过": 1, "见过": 1, "能跟做": 1,
                               "能独立做": 2, "熟练稳定": 1, "能讲明白": 1}
    assert group["mastered"] == 4 and isinstance(group["mastered"], int)
    assert abs(sum(group["ratios"].values()) - 1.0) < 1e-3
    assert group["changed_recently"] == 3
    assert body["summary"] == {"total": 7, "mastered": 4,
                               "changed_recently": 3, "pending_learn": 1}
    assert all(math.isfinite(value) for value in group["ratios"].values())


def test_overview_multiple_subjects_and_unassigned(client, db_session):
    first = make_subject(db_session, "数学")
    second = make_subject(db_session, "物理")
    make_point(db_session, "数学点", subject=first, status="熟练稳定")
    make_point(db_session, "物理点", subject=second, status="没接触过")
    make_point(db_session, "无归属点", status="能跟做")
    body = overview(client)
    assert [group["subject_name"] for group in body["subjects"]] == [
        "数学", "物理", "未归属学科"]
    assert body["subjects"][-1]["subject_id"] is None
    assert body["summary"] == {"total": 3, "mastered": 1,
                               "changed_recently": 0, "pending_learn": 1}


def test_weak_requires_evidence_and_excludes_untouched(client, db_session):
    subject = make_subject(db_session)
    seen_wrong = make_point(db_session, "符号错题点", subject=subject, status="见过",
                            wrong=2)
    seen_low = make_point(db_session, "低证据点", subject=subject, status="见过")
    follow = make_point(db_session, "跟做点", subject=subject, status="能跟做")
    independent = make_point(db_session, "独立点", subject=subject, status="能独立做")
    independent_wrong = make_point(db_session, "独立错题点", subject=subject,
                                   status="能独立做", wrong=1)
    make_point(db_session, "无证据点", subject=subject, status="见过", wrong=3)
    untouched = make_point(db_session, "未接触点", subject=subject, status="没接触过")
    add_evidence(db_session, seen_wrong, correct=False,
                 created_at=now() - timedelta(days=1))
    add_evidence(db_session, seen_low, created_at=now() - timedelta(days=5))
    add_evidence(db_session, follow, created_at=now() - timedelta(days=2))
    add_evidence(db_session, independent, created_at=now() - timedelta(days=1))
    add_evidence(db_session, independent_wrong, correct=False,
                 created_at=now() - timedelta(hours=6))
    add_evidence(db_session, untouched, created_at=now() - timedelta(days=1))
    add_mistake(db_session, seen_wrong, "符号运算错误", key="seen-wrong")
    add_mistake(db_session, seen_wrong, "符号运算错误", key="seen-wrong-2")
    add_mistake(db_session, untouched, "概念混淆", key="untouched")

    body = weak(client)
    assert body["pending_learn_count"] == 1
    assert body["per_subject"] == 3
    assert len(body["groups"]) == 1
    group = body["groups"][0]
    assert group["subject_id"] == subject.id and group["total_weak"] == 4
    names = [item["name"] for item in group["items"]]
    assert names[:2] == ["符号错题点", "独立错题点"]
    assert len(group["items"]) == 3
    for item in group["items"]:
        assert set(item) == {"point_id", "name", "subject", "course", "stage",
                             "wrong_count", "error_cause_summary", "last_at"}
        assert item["subject"] == subject.name
        assert item["stage"] in STATUSES and item["stage"] != "没接触过"
        assert item["last_at"].endswith("+00:00")
    wrong_item = group["items"][0]
    assert wrong_item["wrong_count"] == 2
    assert "计算" in wrong_item["error_cause_summary"]
    assert "无证据点" not in names and "未接触点" not in names
    assert "独立点" not in names


def test_weak_sorting_recency_and_per_subject_limit(client, db_session):
    subject = make_subject(db_session)
    seed = [("二重积分", 2, 1), ("泰勒级数", 5, 60), ("拉格朗日乘数法", 4, 3),
            ("偏导数", 1, 10), ("极限定义", 0, 20)]
    for index, (name, wrong, days) in enumerate(seed):
        point = make_point(db_session, name, subject=subject, status="见过", wrong=wrong)
        add_evidence(db_session, point, correct=False,
                     created_at=now() - timedelta(days=days))
        add_mistake(db_session, point, "条件漏看", key=f"sort-{index}")

    body = weak(client, per_subject=3)
    group = body["groups"][0]
    assert group["total_weak"] == 5
    assert [item["name"] for item in group["items"]] == ["拉格朗日乘数法", "二重积分", "泰勒级数"]
    limited = weak(client, per_subject=1)["groups"][0]["items"]
    assert [item["name"] for item in limited] == ["拉格朗日乘数法"]
    assert len(weak(client, per_subject=5)["groups"][0]["items"]) == 5
    assert client.get("/api/mastery/weak", params={"per_subject": 0}).status_code == 422
    assert client.get("/api/mastery/weak", params={"per_subject": 11}).status_code == 422


def test_weak_groups_courses_and_user_isolation(client, db_session):
    math = make_subject(db_session, "数学")
    physics = make_subject(db_session, "物理")
    math_point = make_point(db_session, "矩阵点", subject=math, status="能跟做")
    physics_point = make_point(db_session, "力点", subject=physics, status="见过")
    other_subject = make_subject(db_session, "别人学科", user_id="other")
    other_point = make_point(db_session, "别人的点", subject=other_subject,
                             status="见过", user_id="other")
    for point in (math_point, physics_point, other_point):
        add_evidence(db_session, point)
    link_course(db_session, math, math_point, "线性代数精讲")
    add_mistake(db_session, other_point, "符号错误", key="other", user_id="other")

    body = weak(client)
    assert body["pending_learn_count"] == 0
    assert [group["subject_name"] for group in body["groups"]] == ["数学", "物理"]
    math_item = body["groups"][0]["items"][0]
    assert math_item["course"] == "线性代数精讲"
    assert math_item["error_cause_summary"] is None
    assert math_item["last_at"].endswith("+00:00")
    assert body["groups"][1]["items"][0]["course"] is None
    assert all(item["name"] != "别人的点"
               for group in body["groups"] for item in group["items"])

    view = overview(client)
    assert view["summary"]["total"] == 2  # 其他用户知识点不计入


def test_weak_empty_data(client):
    assert weak(client) == {"per_subject": 3, "pending_learn_count": 0, "groups": []}
    assert mastery_overview.MASTERED_STAGES == STATUSES[3:]


def test_no_evidence_points_not_weak_even_with_legacy_wrong_count(client, db_session):
    subject = make_subject(db_session)
    make_point(db_session, "旧计数点", subject=subject, status="能跟做", wrong=9)
    assert weak(client)["groups"] == []
    assert overview(client)["subjects"][0]["mastered"] == 0
