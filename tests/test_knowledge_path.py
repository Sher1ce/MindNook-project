import pytest
from sqlalchemy import func, select

from app.models import KnowledgeEvidence, KnowledgePoint, KnowledgePrerequisite, Subject
from app.services.knowledge.knowledge_path import _topological_order


RECOMMENDED = "/api/knowledge-points/learning-paths/recommended"


def path(point_id):
    return f"/api/knowledge-points/{point_id}/learning-path"


def point(point_id, *, status="见过", **fields):
    return KnowledgePoint(
        id=point_id, user_id=fields.pop("user_id", "local"), name=point_id,
        understanding_status=status, importance=fields.pop("importance", 3),
        wrong_count=fields.pop("wrong_count", 0), **fields,
    )


def seed(db_session, points, prerequisites=(), *, subjects=()):
    db_session.add_all([Subject(id=item, name=item, user_id="local") for item in subjects])
    db_session.flush()
    db_session.add_all(points)
    db_session.flush()
    db_session.add_all([
        KnowledgePrerequisite(user_id="local", point_id=downstream, prerequisite_id=upstream)
        for downstream, upstream in prerequisites
    ])
    db_session.commit()


def ids(rows):
    return [row["id"] for row in rows]


def test_kahn_priority_applies_whenever_another_point_becomes_ready():
    points = [
        point("c", wrong_count=3),
        point("b", wrong_count=3),
        point("a", wrong_count=2),
        point("lower-level", status="没接触过", wrong_count=0),
        point("higher-importance", importance=4, status="能独立做"),
        point("dependent", importance=5),
    ]
    by_id = {item.id: item for item in points}
    graph = {item.id: set() for item in points}
    graph["dependent"] = {"higher-importance"}

    assert _topological_order(by_id, graph, set(by_id)) == [
        "higher-importance", "dependent", "lower-level", "b", "c", "a",
    ]


def test_path_orders_cross_subject_prerequisites_through_mastered_bridge(client, db_session):
    seed(db_session, [
        point("target", subject_id="math", status="熟练稳定"),
        point("leaf", subject_id="math", importance=5),
        point("bridge", subject_id="math", importance=1, status="能独立做", mastery=0, wrong_count=99),
        point("foundation", subject_id="physics", importance=1, status="旧状态", mastery=100),
        point("direct", subject_id="math", importance=4, status="能跟做"),
    ], [
        ("target", "leaf"), ("target", "direct"), ("leaf", "bridge"), ("bridge", "foundation"),
    ], subjects=["math", "physics"])

    response = client.get(path("target"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"target", "steps", "truncated"}
    assert body["target"]["id"] == "target"
    assert body["target"]["progress_percent"] == 80
    assert body["target"]["is_weak"] is False
    assert body["truncated"] is False
    assert ids(body["steps"]) == ["direct", "foundation", "leaf"]
    foundation = body["steps"][1]
    assert foundation["subject_id"] == "physics"
    assert foundation["understanding_status"] == "没接触过"
    assert foundation["progress_percent"] == 0
    assert foundation["is_weak"] is True
    assert set(foundation) == {
        "id", "name", "subject_id", "importance", "wrong_count",
        "understanding_status", "is_weak", "progress_percent",
    }

    full = client.get(path("target"), params={"include_mastered": True})
    assert full.status_code == 200, full.text
    assert ids(full.json()["steps"]) == ["direct", "foundation", "bridge", "leaf"]
    assert full.json()["steps"][2]["progress_percent"] == 60
    assert db_session.scalar(select(func.count()).select_from(KnowledgeEvidence)) == 0
    assert db_session.get(KnowledgePoint, "foundation").understanding_status == "旧状态"


def test_depth_sorts_induced_graph_and_counts_only_unvisited_prerequisites(client, db_session):
    seed(db_session, [
        point("target"), point("a", importance=5), point("b", importance=4),
        point("shared", importance=1, status="能讲明白"),
    ], [("target", "a"), ("target", "b"), ("a", "shared")])

    shallow = client.get(path("target"), params={"max_depth": 1}).json()
    assert ids(shallow["steps"]) == ["a", "b"]
    assert shallow["truncated"] is True
    full = client.get(path("target"), params={"max_depth": 2}).json()
    assert ids(full["steps"]) == ["b", "a"]
    assert full["truncated"] is False

    seed(db_session, [], [("target", "shared")])
    shared = client.get(path("target"), params={"max_depth": 1, "include_mastered": True}).json()
    assert ids(shared["steps"]) == ["b", "shared", "a"]
    assert shared["truncated"] is False


def test_default_depth_is_ten(client, db_session):
    chain = [str(index) for index in range(12)]
    seed(db_session, [point(item) for item in chain], zip(chain, chain[1:]))

    default = client.get(path("0")).json()
    assert ids(default["steps"]) == chain[1:11][::-1]
    assert default["truncated"] is True
    full = client.get(path("0"), params={"max_depth": 30}).json()
    assert ids(full["steps"]) == chain[1:][::-1]
    assert full["truncated"] is False


def test_recommendations_use_full_closure_and_deduplicate_filtered_targets(client, db_session):
    seed(db_session, [
        point("frontier", subject_id="physics", importance=1),
        point("second", subject_id="physics", importance=5),
        point("weak-middle", subject_id="physics"),
        point("bridge-a", status="能独立做"),
        point("bridge-b", status="熟练稳定"),
        point("target-a", subject_id="math"),
        point("target-b", subject_id="math"),
        point("standalone", subject_id="math"),
        point("other-target", subject_id="physics"),
        point("unassigned-target"),
    ], [
        ("weak-middle", "frontier"), ("bridge-a", "weak-middle"), ("bridge-b", "frontier"),
        ("target-a", "bridge-a"), ("target-a", "bridge-b"), ("target-b", "target-a"),
        ("target-b", "second"), ("other-target", "frontier"), ("unassigned-target", "frontier"),
    ], subjects=["math", "physics"])

    response = client.get(RECOMMENDED, params={"subject_id": "math"})
    assert response.status_code == 200, response.text
    rows = response.json()
    assert ids(rows) == ["frontier", "second", "standalone"]
    assert [row["blocked_weak_count"] for row in rows] == [2, 1, 0]
    assert [ids(row["blocked_targets"]) for row in rows] == [["target-a", "target-b"], ["target-b"], []]
    assert rows[0]["subject_id"] == "physics"

    unassigned = client.get(RECOMMENDED, params={"subject_id": "none"}).json()
    assert ids(unassigned) == ["frontier"]
    assert unassigned[0]["blocked_weak_count"] == 1
    assert ids(unassigned[0]["blocked_targets"]) == ["unassigned-target"]
    all_subjects = client.get(RECOMMENDED).json()
    assert all_subjects[0]["blocked_weak_count"] == 5
    assert client.get(RECOMMENDED, params={"subject_id": "unknown"}).json() == []
    assert db_session.scalar(select(func.count()).select_from(KnowledgeEvidence)) == 0


def test_recommendation_ties_limit_and_stable_sample(client, db_session):
    targets = [f"target-{index}" for index in range(4)]
    seed(db_session, [
        point("a"), point("b", wrong_count=50), point("c", importance=4),
        *(point(item) for item in targets),
        *(point(item, importance=2) for item in ("d", "e", "f")),
    ], [(target, root) for target in targets for root in ("b", "c", "a")])

    default = client.get(RECOMMENDED).json()
    assert ids(default) == ["c", "a", "b", "d", "e"]
    assert [row["blocked_weak_count"] for row in default] == [4, 4, 4, 0, 0]
    assert ids(default[0]["blocked_targets"]) == targets[:3]
    assert client.get(RECOMMENDED).json() == default
    assert ids(client.get(RECOMMENDED, params={"limit": 1}).json()) == ["c"]
    assert ids(client.get(RECOMMENDED, params={"limit": 50}).json()) == ["c", "a", "b", "d", "e", "f"]


def test_missing_foreign_and_foreign_edges_are_isolated(client, db_session):
    seed(db_session, [
        point("local", status="能讲明白"), point("foreign", user_id="other"),
        point("other-local", status="能讲明白"),
    ], [("local", "foreign")])
    db_session.add(KnowledgePrerequisite(user_id="other", point_id="local", prerequisite_id="other-local"))
    db_session.commit()

    assert client.get(path("missing")).status_code == 404
    assert client.get(path("foreign")).status_code == 404
    response = client.get(path("local"), params={"include_mastered": True})
    assert response.status_code == 200, response.text
    assert response.json()["steps"] == []
    assert response.json()["truncated"] is False
    assert client.get(RECOMMENDED).json() == []


def test_cycles_in_target_closure_return_structured_conflict(client, db_session):
    seed(db_session, [point(item) for item in ("target", "a", "b", "isolated")], [
        ("target", "a"), ("a", "b"), ("b", "a"),
    ])

    for response in (client.get(path("target"), params={"max_depth": 1}), client.get(RECOMMENDED)):
        assert response.status_code == 409, response.text
        assert response.json()["detail"]["code"] == "DAG_CYCLE_DETECTED"
    assert client.get(path("isolated")).status_code == 200
    assert client.get(RECOMMENDED, params={"subject_id": "unknown"}).json() == []


@pytest.mark.parametrize(("url", "params"), [
    (RECOMMENDED, {"limit": 0}), (RECOMMENDED, {"limit": 51}),
    (path("target"), {"max_depth": 0}), (path("target"), {"max_depth": 31}),
    (path("target"), {"include_mastered": "invalid"}),
])
def test_invalid_queries_return_422(client, url, params):
    assert client.get(url, params=params).status_code == 422


def test_empty_graph_recommendations_are_200(client):
    response = client.get(RECOMMENDED)
    assert response.status_code == 200
    assert response.json() == []
