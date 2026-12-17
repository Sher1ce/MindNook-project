"""Wave 1 service and public-entry regression coverage."""
import json
from datetime import timedelta
from threading import Barrier
from time import monotonic

from sqlalchemy import select

from app.llm import FakeLLM, LLMError
from app.models import Course, KnowledgeEvidence, KnowledgePoint, now
from app.models.memory_models import LearnerMemory, MemoryCreateIn
from app.services.agent import agent_engine, ai_tools, chat_router_helpers
from app.services.agent.ai_contract import COURSE_CREATE_TOOL_TIMEOUT_SECONDS, normalize_timeout
from app.services.agent.harness_graph import HarnessToolCall, build_agent_harness_graph
from app.services.agent.llm import ToolCall, ToolReply
from app.services.knowledge.memory_bank import create_memory
from app.services.knowledge.memory_lifecycle import resolve_mastered_failure_memories
from app.services.knowledge.memory_self_manage import (
    compute_decay_urgency,
    decide_memory_action,
    select_wakeup_memories,
)
from app.services.teaching import course_bootstrap
from app.services.teaching.teaching_visualization import INTERACTIVE_ANIMATION_RULE


def test_state_graph_compacts_history_and_dispatches_parallel_reads():
    graph = build_agent_harness_graph()
    assert {"prepare_context", "execute_tools", "verify_math", "finalize"} <= graph.get_graph().nodes.keys()
    rendezvous = Barrier(2, timeout=3)
    order = []

    def read(number):
        order.append(number)
        rendezvous.wait()
        return {"status": "ok", "data": {"reading": number}}, 0.1

    def write():
        assert set(order) == {0, 1}
        order.append("write")
        return {"status": "ok"}, 0.1

    def math():
        assert order[-1] == "write"
        return {"status": "ok", "data": {"result": True}}, 0.1

    messages = [{"role": "system", "content": "教学"}, {"role": "user", "content": "继续"}]
    constraint = {"role": "user", "content": "后续必须用拉格朗日余项。"}
    history = [constraint, {"role": "assistant", "content": "旧内容" * 500},
               {"role": "assistant", "content": "最近一轮"}]
    state = graph.invoke({
        "context": messages, "history": history, "context_budget": 250,
        "calls": [
            HarnessToolCall(0, "search_chunks", lambda: read(0)),
            HarnessToolCall(1, "get_mastery", lambda: read(1)),
            HarnessToolCall(2, "create_study_course", write),
            HarnessToolCall(3, "verify_math", math),
        ], "cursor": 0, "deadline": monotonic() + 5,
        "results": [{} for _ in range(4)], "durations": [0.0] * 4,
    })
    assert state["context"] == [messages[0], constraint, history[-1], messages[1]]
    assert all(result["status"] == "ok" for result in state["results"])
    assert [result["data"]["reading"] for result in state["results"][:2]] == [0, 1]
    assert state["results"][-1]["data"] == {"result": True}


def test_verify_math_node_rejects_invalid_result():
    state = build_agent_harness_graph().invoke({
        "calls": [HarnessToolCall(0, "verify_math", lambda: ({"status": "ok", "data": {"value": True}}, 0.1))],
        "cursor": 0, "deadline": monotonic() + 3, "results": [{}], "durations": [0.0],
    })
    assert state["results"][0]["reason_code"] == "INTERNAL"


def memory(id_, summary, **fields):
    return LearnerMemory(id=id_, **{
        "user_id": "local", "tier": "chapter", "title": "链式法则", "status": "active",
        "summary": summary, **fields,
    })


def test_decide_memory_actions_and_require_evidence_for_recovery():
    weak = memory("weak", "容易混淆外函数和内函数")
    assert decide_memory_action(weak, []).action == "ADD"
    assert decide_memory_action(memory("equal", weak.summary), [weak]).action == "NOOP"
    merge = decide_memory_action(memory("variant", "容易混淆内函数的导数"), [weak, memory("other", weak.summary)])
    assert (merge.action, merge.target_id, merge.duplicate_ids) == ("MERGE", "weak", ("other",))
    recovered = memory("recovered", "已经掌握链式法则")
    correction = decide_memory_action(weak, [recovered])
    assert correction.action == "UPDATE" and correction.contradiction
    self_report = decide_memory_action(recovered, [weak])
    assert self_report.action == "NOOP" and self_report.contradiction
    assert decide_memory_action(weak, [memory("foreign", weak.summary, user_id="other")]).action == "ADD"


def test_memory_write_merges_and_formal_resolution_stops_decay(db_session):
    point = KnowledgePoint(user_id="local", name="函数复合")
    db_session.add(point)
    db_session.flush()
    args = {"tier": "chapter", "title": "链式法则", "knowledge_point_id": point.id, "error_tag": "concept"}
    first = create_memory(db_session, MemoryCreateIn(**args, summary="容易混淆外函数和内函数"), "local")
    second = create_memory(db_session, MemoryCreateIn(**args, summary="不会识别内函数"), "local")
    assert first.id == second.id and "外函数" in second.summary and "内函数" in second.summary
    saved = second.summary
    assert create_memory(db_session, MemoryCreateIn(**args, summary="不会识别内函数"), "local").summary == saved
    assert create_memory(db_session, MemoryCreateIn(**args, summary="已经掌握链式法则"), "local").summary == saved
    current = now()
    first.created_at = current - timedelta(days=10)
    first.updated_at = current - timedelta(days=10)
    first.detail = {"importance": 5}
    db_session.add_all([
        memory("young", "不会识别内函数", created_at=current),
        memory("reviewed", "不会识别内函数", created_at=first.created_at, detail={
            "last_reviewed_at": current.isoformat(), "review_count": 3,
        }),
        memory("foreign", "不会识别内函数", user_id="other", created_at=first.created_at),
        memory("resolved", "不会识别内函数", status="resolved", created_at=first.created_at),
    ])
    db_session.flush()
    assert compute_decay_urgency(first, current) > 4
    assert [row.id for row in select_wakeup_memories(db_session, "local")] == [first.id]
    resolve_mastered_failure_memories(db_session, "local", evidence_at=current, knowledge_point_id=point.id)
    assert first.status == "resolved"
    assert select_wakeup_memories(db_session, "local") == []
    assert db_session.scalar(select(KnowledgeEvidence.id)) is None


def test_zero_material_generation_public_route_uses_structured_model(client, monkeypatch):
    titles = ("函数复合", "链式法则", "多层复合", "反例")
    stages = []

    class Model(FakeLLM):
        def chat_once(self, messages, **kwargs):
            payload = json.loads(messages[1]["content"])
            if "任务：课程大纲" in messages[0]["content"]:
                assert payload == {"title": "函数复合", "goal": "掌握链式法则", "lesson_count": 4,
                                   "duration_hours": 4, "learner_level": "会计算简单导数", "sources": []}
                stages.append("outline")
                return json.dumps({"title": "函数复合", "description": "函数复合与求导", "lessons": [
                    {"title": title, "objectives": [f"解释{title}的关键条件"], "assessment_focus": title}
                    for title in titles
                ]})
            stages.append("lesson")
            assert all(not lesson["sources"] for lesson in payload["lessons"])
            return super().chat_once(messages, **kwargs)

    monkeypatch.setattr(course_bootstrap, "get_fast_llm", Model)
    response = client.post("/api/courses/generate", json={
        "title": "函数复合", "goal": "掌握链式法则", "document_ids": [], "duration_hours": 4,
        "request_id": "q4-function-composition", "learner_level": "会计算简单导数",
    })
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["title"] == "函数复合" and payload["source_document_ids"] == []
    assert not payload["bootstrap_meta"]["degraded"]
    assert [lesson["title"] for lesson in payload["lessons"]] == list(titles)
    assert stages == ["outline", "lesson", "lesson"]
    assert all("独立练习" in lesson["content_md"] and "[通用]" in lesson["content_md"] for lesson in payload["lessons"])
    assert client.get(f"/api/courses/{payload['id']}").json()["id"] == payload["id"]


def _go_syllabus_json(titles):
    return json.dumps({"description": "Go 基础语法", "extra": "ignored", "lessons": [
        {"title": title, "objectives": ["理解短变量声明"],
         "content_md": "在 Go 函数中，x := 1 声明并初始化 x。再次修改 x 时使用 x = 2，因为短声明需要引入至少一个新变量。",
         "micro_checks": ["单独一行 x := 1 可以写在包级吗？", "同一个块中两次执行 x := 1 会怎样？"],
         "extra": "ignored"}
        for title in titles
    ]})


def test_general_course_accepts_fenced_json_with_five_distinct_lessons(monkeypatch):
    titles = ["变量", "类型", "条件", "循环", "函数"]

    class Model:
        def chat_once(self, messages, *, json_mode, timeout, **kwargs):
            assert json.loads(messages[1]["content"])["lesson_count"] == 6
            assert json_mode and timeout == 90.0
            return "```json\n" + _go_syllabus_json([" 变量 ", "", *titles]) + "\n```"

    monkeypatch.setattr(course_bootstrap, "get_fast_llm", Model)
    body = course_bootstrap.CourseBootstrapIn(title="Go 基础语法", duration_hours=8)
    plan = course_bootstrap._general_course_plan(body, None)
    assert plan["degraded"] is True
    assert [lesson["title"] for lesson in plan["lessons"]] == titles
    assert all("x := 1" in lesson["content_md"] for lesson in plan["lessons"])


def test_general_course_retries_without_json_mode(monkeypatch):
    calls = []

    class Model:
        def chat_once(self, messages, *, json_mode, timeout, **kwargs):
            calls.append((json_mode, timeout))
            if json_mode:
                raise LLMError("provider rejects JSON mode")
            return _go_syllabus_json(["变量", "类型", "条件"])

    monkeypatch.setattr(course_bootstrap, "get_fast_llm", Model)
    body = course_bootstrap.CourseBootstrapIn(title="Go 基础语法")
    plan = course_bootstrap._general_course_plan(body, monotonic() + 60)
    assert plan["degraded"] is True
    assert [mode for mode, _ in calls] == [True, False]
    assert 10 < calls[1][1] <= calls[0][1] <= 60


def test_normalize_timeout_preserves_normal_tool_limit():
    assert normalize_timeout(None) == 2.0
    assert normalize_timeout(120.0) == 30.0
    assert COURSE_CREATE_TOOL_TIMEOUT_SECONDS == 120.0
    assert normalize_timeout(180.0, max_timeout=COURSE_CREATE_TOOL_TIMEOUT_SECONDS) == 120.0


def test_course_tool_offline_stays_retryable_without_saving_and_rejects_outside_scope(
    client, db_session, document, monkeypatch,
):
    calls = []

    class Model:
        def chat_once(self, messages, *, json_mode, timeout, **kwargs):
            calls.append((json_mode, timeout))
            raise LLMError("provider unavailable")

    monkeypatch.setattr(course_bootstrap, "get_fast_llm", Model)
    arguments = {"title": "微积分", "goal": "理解微分"}
    scoped = ai_tools.call("create_study_course", {**arguments, "document_ids": [document["id"]]},
                           user_id="local", chunk_scope=ai_tools.ChunkScope(()))
    assert scoped["status"] == "forbidden"
    response = client.post("/api/ai/tools/create_study_course", json={"arguments": arguments})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "forbidden"
    from test_agent_harness_p1 import confirmed_result
    assert confirmed_result(client, "create_study_course", arguments)["status"] == "needs_confirmation"
    assert calls == []
    assert db_session.scalars(select(Course.id)).all() == []

    bootstrap = client.post("/api/courses/bootstrap", json=arguments)
    assert bootstrap.status_code == 502 and "重试" in bootstrap.json()["detail"]
    assert [mode for mode, _ in calls] == [True, False]
    assert 0 < calls[1][1] <= calls[0][1] <= 120
    assert db_session.scalars(select(Course.id)).all() == []


def test_chat_agent_exposes_course_tool_and_uses_persisted_link(client, db_session, monkeypatch):
    actual_call = ai_tools.call

    def call(name, arguments, *, timeout, **kwargs):
        assert name == "create_study_course" and 100 < timeout <= COURSE_CREATE_TOOL_TIMEOUT_SECONDS
        return actual_call(name, arguments, timeout=timeout, **kwargs)

    monkeypatch.setattr(ai_tools, "call", call)
    arguments = json.dumps({"title": "微积分", "goal": "学习导数"})

    class Model:
        def chat_with_tools(self, messages, *, tools, **kwargs):
            assert "create_study_course" in {entry["function"]["name"] for entry in tools}
            if messages[-1]["role"] != "tool":
                return ToolReply(calls=(ToolCall("course1", "create_study_course", arguments),))
            result = json.loads(messages[-1]["content"])
            assert result["status"] == "ok"
            return ToolReply(chunks=(result["data"]["url"],))

    messages = [{"role": "system", "content": "你是学习助手。"},
                {"role": "user", "content": "请帮我创建一门微积分课程，按默认快速建课。"}]
    sid = client.post("/api/chat/sessions", json={}).json()["id"]
    events = agent_engine.run_agent(db_session, Model(), messages, user_id="local", session_id=sid,
                                    question=messages[-1]["content"])
    stages = []
    while True:
        try:
            event = next(events)
            stages.append(event["stage"])
        except StopIteration as end:
            result = end.value
            break
    assert stages == ["agent_plan", "confirmation_required"]
    assert result.pending_run_id == event["run_id"]
    from test_agent_harness_p1 import approve
    assert not list(db_session.scalars(select(Course)))
    data = approve(client, event)["verification"]["result"]
    path = f"/api/courses/spec-drafts/{data['draft_id']}/confirm"
    created = client.post(path, json={"expected_version": 1, "mode": "defaults"}).json()
    assert client.get(f"/api/courses/{created['id']}").json()["id"] == created["id"]


def test_animation_rule_reaches_chat():
    assert INTERACTIVE_ANIMATION_RULE not in chat_router_helpers.chat_rules("detailed")
    prompt = chat_router_helpers.chat_rules("detailed", "请画图")
    assert INTERACTIVE_ANIMATION_RULE in prompt
    assert all(value in prompt for value in ("```interactive-html", "唯一", "内联", "禁止外部 CDN", "不要输出裸"))
