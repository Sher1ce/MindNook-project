import json
from types import SimpleNamespace

import pytest

from app.models import KnowledgePoint, KnowledgePointQuestion, KnowledgePrerequisite, Subject
from app.services.agent import assistant_ask
from app.services.agent.assistant_context import build_context
from test_ai_tools import failure, success
from test_assistant_context import assistant_data  # noqa: F401


TOOL = "get_learning_path"
FOUNDATION = {"point_id": "foundation", "name": "先修基础", "stage": "见过"}


@pytest.fixture
def path_data(assistant_data):
    db = assistant_data["db"]
    db.add_all([
        KnowledgePoint(id="foundation", name=FOUNDATION["name"], understanding_status="见过",
                       summary="SECRET_SUMMARY", detail="SECRET_DETAIL"),
        KnowledgePoint(id="bridge", name="中间知识点", understanding_status="能独立做"),
    ])
    db.flush()
    db.add_all([
        KnowledgePrerequisite(point_id="as-point", prerequisite_id="bridge"),
        KnowledgePrerequisite(point_id="bridge", prerequisite_id="foundation"),
    ])
    db.commit()
    return assistant_data


def test_read_path_and_recommendations_envelopes(client, path_data):
    path = success(client, TOOL, {"point_id": "as-point"})
    assert path["status"] == "ok"
    assert path["source_versions"] == ["knowledge_path"]
    assert path["truncated"] is False
    assert path["data"] == {
        "target": {"point_id": "as-point", "name": "极限", "stage": "见过"},
        "steps": [FOUNDATION], "truncated": False,
    }

    shallow = success(client, TOOL, {
        "point_id": "as-point", "max_depth": 1, "include_mastered": True,
    })
    assert shallow["status"] == "ok"
    assert shallow["truncated"] is True
    assert shallow["data"]["steps"] == [
        {"point_id": "bridge", "name": "中间知识点", "stage": "能独立做"},
    ]

    recommendations = success(client, TOOL, {"subject_id": "as-sub", "limit": 1})
    assert recommendations["status"] == "ok"
    assert recommendations["source_versions"] == ["knowledge_path"]
    assert recommendations["truncated"] is False
    assert recommendations["data"] == {"recommendations": [{**FOUNDATION, "blocked_weak_count": 1}]}


@pytest.mark.parametrize("arguments", [
    {"point_id": "p", "subject_id": "s"}, {"point_id": ""}, {"subject_id": "s" * 65},
    {"limit": 0}, {"limit": 11}, {"max_depth": 0}, {"max_depth": 31}, {"unknown": True},
])
def test_learning_path_rejects_invalid_arguments(client, arguments):
    failure(client, TOOL, arguments, status="unavailable", code="INVALID_ARGS")


@pytest.mark.parametrize("key", ["point_id", "subject_id"])
def test_learning_path_hides_missing_and_foreign_scopes(client, db_session, key):
    db_session.add_all([
        KnowledgePoint(id="foreign", user_id="other", name="外部知识点"),
        Subject(id="foreign", user_id="other", name="外部学科"),
    ])
    db_session.commit()
    for identifier in ("missing", "foreign"):
        failure(client, TOOL, {key: identifier}, status="forbidden", code="FORBIDDEN")


@pytest.mark.parametrize("arguments", [{}, {"point_id": "as-point"}])
def test_cycle_is_unavailable_in_tool_and_context(client, path_data, arguments):
    db = path_data["db"]
    db.add(KnowledgePrerequisite(point_id="foundation", prerequisite_id="as-point"))
    db.commit()
    failure(client, TOOL, arguments, status="unavailable", code="UNAVAILABLE")

    surface = "course" if arguments else "home"
    context = build_context(db, "local", surface, arguments)
    assert context["context_meta"]["unavailable"]
    assert {"learning_path", "learning_paths"}.isdisjoint(context["facts"])


def test_empty_path_and_recommendations(client, db_session):
    db_session.add(KnowledgePoint(id="standalone", name="独立知识点", understanding_status="能独立做"))
    db_session.commit()
    path = success(client, TOOL, {"point_id": "standalone"})
    assert path["status"] == "empty" and path["data"]["steps"] == []
    recommendations = success(client, TOOL, {})
    assert recommendations["status"] == "empty" and recommendations["data"] == {"recommendations": []}
    assert "learning_path" not in build_context(db_session, "local", "course", {"point_id": "standalone"})["facts"]
    assert "learning_paths" not in build_context(db_session, "local", "home", {})["facts"]


@pytest.mark.parametrize("surface,anchors,key,items", [
    ("home", {}, "learning_paths", "recommendations"),
    ("course", {"point_id": "as-point"}, "learning_path", "steps"),
    ("review", {"review_item_id": "as-review"}, "learning_path", "steps"),
])
def test_assistant_context_and_actions(path_data, surface, anchors, key, items):
    context = build_context(path_data["db"], "local", surface, anchors)
    assert context["context_meta"]["used_tools"].count(TOOL) == 1
    assert context["context_meta"]["bytes"] <= 8192
    [path] = context["facts"][key]
    assert [point["point_id"] for point in path[items]] == ["foundation"]
    assert "SECRET" not in json.dumps(context)

    actions = assistant_ask.allowed_actions(context)
    target = {"point_id": "foundation"}
    assert [action["kind"] for action in actions if action["target"] == target] == ["practice", "reteach"]
    assert all(action["target"].get("point_id") != "bridge" for action in actions)

    # 同一知识点也可能出现在原有薄弱点白名单中。
    context["facts"].setdefault("weak_points", []).append(FOUNDATION)
    actions = assistant_ask.allowed_actions(context)
    assert [action["kind"] for action in actions if action["target"] == target] == ["practice", "reteach"]


def test_context_bounds_the_path_without_changing_step_order(db_session):
    ids = [f"chain-{i}" for i in range(8)]
    db_session.add_all([KnowledgePoint(id=identifier, name=identifier) for identifier in ids])
    db_session.flush()
    db_session.add_all([KnowledgePrerequisite(point_id=point_id, prerequisite_id=required)
                        for point_id, required in zip(ids, ids[1:])])
    db_session.commit()

    context = build_context(db_session, "local", "course", {"point_id": ids[0]})
    [path] = context["facts"]["learning_path"]
    assert [step["point_id"] for step in path["steps"]] == ids[2:7][::-1]
    assert path["truncated"] is True


def test_review_ask_revalidates_path_and_actions_within_budget(client, path_data, monkeypatch, caplog):
    db = path_data["db"]
    for identifier in ("a-linked", "b-linked"):
        db.add(KnowledgePoint(id=identifier, name=identifier))
        db.flush()
        db.add(KnowledgePointQuestion(knowledge_point_id=identifier, question_id="as-question"))
    db.commit()

    def reply(messages, **kwargs):
        payload = json.loads(messages[1]["content"])
        [path] = payload["context"]["facts"]["learning_path"]
        assert path["target"]["point_id"] == "as-point"
        action = next(action for action in payload["allowed_actions"] if action["kind"] == "practice")
        return json.dumps({
            "answer_md": "先复习先修基础。",
            "citations": [{"source": "task:learning_path:as-point", "locator": ""}],
            "suggested_actions": [action],
        })

    monkeypatch.setattr(assistant_ask, "get_llm", lambda: SimpleNamespace(chat_once=reply))
    with caplog.at_level("INFO", logger=assistant_ask.__name__):
        response = client.post("/api/ai/assistant/ask", json={
            "surface": "review", "anchors": {"review_item_id": "as-review", "point_id": "as-point"},
            "question": "该先复习哪个知识点？",
        })
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["degraded"] is False
    assert result["used_tools"] == ["get_mastery", TOOL]
    [action] = result["suggested_actions"]
    assert action["kind"] == "practice" and action["target"] == {"point_id": "foundation"}
    record = next(record.message for record in caplog.records if record.message.startswith("assistant_ask "))
    assert json.loads(record.removeprefix("assistant_ask "))["tool_calls"] == 8
