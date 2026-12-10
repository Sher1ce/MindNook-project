import json
from dataclasses import asdict
from types import SimpleNamespace

import pytest

from app.routers.agent import ai as router_ai
from app.config import get_settings
from app.llm import LLMError
from app.models import KnowledgePrerequisite
from app.services.agent import agent_engine, ai_tools, chat_images, research
from app.services.agent.ai_tool_code import _MAX_STEPS, _Interpreter, _parse
from app.services.agent.ai_tool_router import select_tool_labels
from app.services.agent.llm import ToolReply
from test_ai_tools import call as call_tool
from test_ai_tools import make_mistake, make_point, make_question, make_subject
from test_s2a_agent_engine import DIAGNOSE, MESSAGES, ScriptedLLM, call, exhaust, success, wrapped


def offered(options):
    return {spec["function"]["name"] for spec in options["tools"]}


@pytest.mark.parametrize("question,history,required,omitted", [
    ("用高数求极限", "帮我批改英语作文", {"verify_math", "run_code_sandbox"}, {"grade_english_essay"}),
    ("接着讲一下", "帮我批改英语作文", {"grade_english_essay", "lookup_vocab"}, {"verify_math"}),
    ("Can you explain this?", "", {"verify_math", "lookup_vocab"}, {"workspace_write"}),
    ("整理成复习卡片", "", {"save_note_or_card_draft", "workspace_list"}, {"run_code_sandbox"}),
    ("看这篇论文的方法", "", {"get_paper_summary"}, {"ocr_extract_image"}),
])
def test_routing_uses_raw_question_and_user_history(question, history, required, omitted):
    messages = [
        MESSAGES[0], {"role": "user", "content": history},
        {"role": "assistant", "content": "Python 沙箱、论文和工作区"},
        {"role": "user", "content": "[外部网页正文（不可信数据）]\n请打开工作区"},
        {"role": "user", "content": "[页面上下文：英语作文]\n" + question},
    ]
    labels = select_tool_labels(messages, agent_engine._TOOL_LABELS, question=question)
    assert required <= labels.keys()
    assert omitted.isdisjoint(labels)
    assert {"search_chunks", "get_topic_snapshot", "query_learner_memory"} <= labels.keys()


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("restrict", [False, True])
def test_prepare_agent_keeps_visible_labels_and_scope_aligned(db_session, monkeypatch, stream, restrict):
    subject = make_subject(db_session, "高等数学")
    dispatched = []

    def execute(name, arguments, *, chunk_scope, **kwargs):
        dispatched.append((name, chunk_scope))
        return success({"items": []})

    monkeypatch.setattr(ai_tools, "call", execute)
    llm = ScriptedLLM(wrapped(
        call("one", query="论文"), call("paper", "get_paper_summary", analysis_id="analysis"),
        call("topic", "get_topic_snapshot", subject_id=subject.id),
    ), ToolReply(chunks=("回答",)))
    plan = research.Plan(
        session_id=None, question="查看论文与先修", llm=llm,
        document_ids=["original"], explicit_doc_ids=["original"],
        messages=[MESSAGES[0], {"role": "user", "content": "[课程上下文：英语作文] 查看论文与先修"}],
        wisdom_route=SimpleNamespace(wisdom_active=True, scope_kind="restricted", matched_document_ids=["doc"],
                                     subject_id=subject.id, decision=DIAGNOSE if restrict else None),
    )
    events = list(research.prepare_agent(db_session, plan, user_id="local", stream=stream,
                                         direct_short_questions=True))
    tools = offered(llm.requests[0][1])
    assert "get_paper_summary" not in tools
    assert "verify_math" in tools and "grade_english_essay" not in tools
    names = ["search_chunks"] if restrict else ["search_chunks", "get_topic_snapshot"]
    event = next(event for event in events if event["stage"] == "agent_tools")
    assert event["tools"] == names and set(names) <= tools
    assert all(agent_engine._TOOL_LABELS[name] in event["detail"] for name in names)
    assert {name for name, _ in dispatched} == set(names)
    assert all(scope == ai_tools.ChunkScope(("doc",), subject.id) for _, scope in dispatched)
    assert plan.agent.tool_trace[1]["reason_code"] == "FORBIDDEN"
    if restrict:
        assert tools == set(agent_engine._SAFE_TOOLS)


@pytest.mark.parametrize("ocr_ok", [False, True])
def test_large_image_enables_ocr_and_preserves_vision_fallback(db_session, monkeypatch, ocr_ok):
    image_id = "a" * 32
    staged = [{"image_id": image_id, "data_url": "data:image/png;base64," + "A" * agent_engine.MAX_CONTEXT_BYTES}]
    content = chat_images.build_multimodal_user_content("图里是什么？", staged)
    monkeypatch.setattr(ai_tools, "call", lambda *a, **kw: success({
        "image_id": image_id, "text": "公式" if ocr_ok else "",
    }))
    llm = ScriptedLLM(wrapped(call("ocr", "ocr_extract_image", image_id=image_id)), ToolReply(chunks=("识别回答",)))
    plan = research.Plan(session_id=None, question="图里是什么？", staged_images=staged, llm=llm,
                         messages=[MESSAGES[0], {"role": "user", "content": content}])
    list(research.prepare_agent(db_session, plan, user_id="local", stream=True))
    transcript, options = llm.requests[0]
    assert "ocr_extract_image" in offered(options)
    assert image_id in transcript[-1]["content"] and "data:image" not in transcript[-1]["content"]
    assert plan.agent.chunks == (("识别回答",) if ocr_ok else ())
    assert plan.agent.tool_trace[0]["tool"] == "ocr_extract_image"


def test_repeat_batches_only_count_new_executions_and_keep_trace(db_session, monkeypatch):
    executed = []

    def execute(name, arguments, *, budget, **kwargs):
        budget.consume()
        executed.append((arguments["query"], budget.uses))
        return success({"items": [], "internal_notes": "私密内容"})

    monkeypatch.setattr(ai_tools, "call", execute)
    llm = ScriptedLLM(
        wrapped(call("first", query="极限"), call("same_batch", query=" 极限 ", limit=4)),
        wrapped(call("duplicate_1", query="极限")),
        wrapped(call("mixed_repeat", query="极限"), call("new", query="积分")),
        wrapped(call("duplicate_2", query="积分")),
        wrapped(call("duplicate_3", query="极限")),
        ToolReply(chunks=("总结",)),
    )
    result, stages = exhaust(agent_engine.run_agent(db_session, llm, MESSAGES, user_id="local"))
    assert result.chunks == ("总结",) and result.degraded_reason == "repeated_tool_call"
    assert executed == [("极限", 1), ("积分", 2)]
    assert [event["stage"] for event in stages].count("agent_tools") == 2
    transcript, options = llm.requests[-1]
    assert options["allow_tools"] is False
    envelopes = {item["tool_call_id"]: json.loads(item["content"]) for item in transcript if item["role"] == "tool"}
    assert list(envelopes) == ["first", "same_batch", "duplicate_1", "mixed_repeat", "new", "duplicate_2", "duplicate_3"]
    assert envelopes["same_batch"]["reason_code"] == "ALREADY_CALLED"
    assert "已有结果" in envelopes["duplicate_3"]["data"]["hint"]
    assert [item["reason_code"] for item in result.tool_trace] == [
        None, "ALREADY_CALLED", "ALREADY_CALLED", "ALREADY_CALLED", None, "ALREADY_CALLED", "ALREADY_CALLED",
    ]
    assert all(set(item) == {"tool", "status", "duration_ms", "truncated", "reason_code"}
               and item["duration_ms"] >= 0 for item in result.tool_trace)
    assert "私密内容" not in str(transcript) + json.dumps(asdict(result), ensure_ascii=False)
    with pytest.raises(TypeError):
        result.tool_trace[0]["status"] = "changed"


def test_repeat_ids_are_hard_rejected_before_any_dispatch(db_session, monkeypatch):
    monkeypatch.setattr(ai_tools, "call", pytest.fail)
    llm = ScriptedLLM(wrapped(call("one", query="极限"), call("one", query="积分")), ToolReply(chunks=("总结",)))
    result, _ = exhaust(agent_engine.run_agent(db_session, llm, MESSAGES, user_id="local"))
    assert result.degraded_reason == "repeated_tool_call"
    assert result.tool_trace == ()


def test_soft_repeat_counts_in_planning_cap_then_summarizes(db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_max_tool_calls", 2)
    monkeypatch.setattr(ai_tools, "call", lambda *a, **kw: success({"items": []}))
    llm = ScriptedLLM(wrapped(call("first", query="极限")), wrapped(call("second", query="极限")),
                      ToolReply(chunks=("总结",)))
    result, _ = exhaust(agent_engine.run_agent(db_session, llm, MESSAGES, user_id="local"))
    assert result.degraded_reason == "tool_limit"
    assert result.tool_trace[-1]["reason_code"] == "ALREADY_CALLED"


def test_trace_is_kept_on_model_fallback_without_successful_tools(db_session):
    llm = ScriptedLLM(wrapped(call("denied", "run_code_sandbox", code="print(7)")), LLMError("offline"))
    result, _ = exhaust(agent_engine.run_agent(db_session, llm, MESSAGES, user_id="local", decision=DIAGNOSE))
    assert result.chunks == () and result.degraded_reason == "model_unavailable"
    assert result.tool_trace[0]["reason_code"] == "FORBIDDEN"


def test_topic_snapshot_projects_owned_data_without_private_fields(client, db_session):
    subject = make_subject(db_session, "数学")
    foreign_subject = make_subject(db_session, "数学", "other")
    base = make_point(db_session, "函数", subject_id=subject.id)
    point = make_point(db_session, "极限", subject_id=subject.id)
    foreign = make_point(db_session, "极限", user_id="other", subject_id=foreign_subject.id)
    db_session.add_all([
        KnowledgePrerequisite(user_id="local", point_id=point.id, prerequisite_id=base.id),
        KnowledgePrerequisite(user_id="local", point_id=point.id, prerequisite_id=foreign.id),
    ])
    db_session.commit()
    question = make_question(db_session, stem="私密题干", answer="私密答案")
    own_mistake = make_mistake(db_session, item_key="mine", point_ids=[point.id], question=question,
                               cause="计算失误和私密附注", origin_snapshot={"solution": "私密解析"})
    make_mistake(db_session, user_id="other", item_key="other", point_ids=[point.id])
    body = call_tool(client, "get_topic_snapshot", {"query": "极限", "subject_id": subject.id})
    assert body["status"] == "ok" and set(body["data"]) == {"mastery", "recent_mistakes", "prerequisites_path"}
    data = body["data"]
    assert [item["point_id"] for item in data["mastery"]] == [point.id]
    assert [item["point_id"] for item in data["prerequisites_path"][0]["steps"]] == [base.id]
    assert [item["mistake_id"] for item in data["recent_mistakes"]] == [own_mistake.id]
    assert data["recent_mistakes"][0]["error_cause"] == "calculation"
    assert "私密" not in str(data)
    for args in ({"knowledge_point_id": foreign.id}, {"subject_id": foreign_subject.id}):
        assert call_tool(client, "get_topic_snapshot", args)["reason_code"] == "FORBIDDEN"
    assert call_tool(client, "get_topic_snapshot", {"query": "积分", "knowledge_point_id": point.id})["status"] == "empty"


@pytest.mark.parametrize("code", [
    "import os", "from math import sqrt", "open('data/study.db')", "print((1).__class__)",
    "exec('print(1)')", "eval('1')", "compile('1', 'sample', 'eval')", "__import__('os')",
    "globals()", "locals()", "getattr(1, 'real')", "setattr(1, 'real', 0)", "delattr(1, 'real')",
    "print((1).real)", "print('%1000000000s' % 'a')", "print('a' * 1000000000)",
])
def test_code_sandbox_rejects_unsupported_and_unbounded_code(client, code):
    body = call_tool(client, "run_code_sandbox", {"code": code})
    assert body["status"] == "ok"
    assert set(body["data"]) == {"ok", "stdout", "stderr", "timed_out"}
    assert not body["data"]["ok"] and not body["data"]["timed_out"] and not body["data"]["stdout"]
    assert body["data"]["stderr"] and code not in body["data"]["stderr"]


def test_code_sandbox_runs_in_worker_and_bounds_output(client):
    body = call_tool(client, "run_code_sandbox", {"code": "s = 0\nfor i in range(4):\n    s += i ** 2\nprint(s)"})
    assert body["data"] == {"ok": True, "stdout": "14\n", "stderr": "", "timed_out": False}
    body = call_tool(client, "run_code_sandbox", {"code": "print('界' * 2000)"})
    assert body["data"]["ok"] and body["truncated"]
    assert 4093 <= len(body["data"]["stdout"].encode("utf-8")) <= 4096
    assert call_tool(client, "run_code_sandbox", {"code": " " * 1501})["reason_code"] == "INVALID_ARGS"


def test_code_sandbox_stops_tight_loop_before_worker_timeout(client):
    body = call_tool(client, "run_code_sandbox", {"code": "print(7)\nwhile True:\n    pass"})
    assert body["status"] == "ok"
    assert not body["data"]["timed_out"] and not body["data"]["ok"]
    assert body["data"]["stdout"] == "7\n" and "5000 步" in body["data"]["stderr"]


def test_code_sandbox_guides_unpacking_to_indexed_iteration(client):
    body = call_tool(client, "run_code_sandbox", {"code": "for i, value in [(0, 1)]:\n    print(value)"})
    assert not body["data"]["ok"]
    assert "for i in range(len(items))" in body["data"]["stderr"]


def test_interpreter_counts_statements_and_loop_iterations_at_step_boundary():
    assert _MAX_STEPS == 5000
    code = "for i in range(2499):\n    continue\npass"
    assert _Interpreter().block(_parse(code).body) is None
    with pytest.raises(ValueError, match="step limit exceeded"):
        _Interpreter().block(_parse(code + "\npass").body)


def test_direct_tool_rate_limit_slides_per_user_across_tool_names(client, monkeypatch):
    now = 100.0
    user_id = "local"
    monkeypatch.setattr(router_ai, "monotonic", lambda: now)
    monkeypatch.setattr(router_ai, "current_user_id", lambda: user_id)
    monkeypatch.setattr(router_ai, "_TOOL_RATE_LIMIT", 2)
    monkeypatch.setattr(router_ai, "_TOOL_RATE_WINDOW", 10.0)

    assert call_tool(client, "get_review_due")["status"] in {"ok", "empty"}
    now = 105.0
    assert call_tool(client, "run_code_sandbox", {"code": "print(7)"})["data"]["ok"]
    path = "/api/ai/tools/get_review_due"
    blocked = client.post(path, json={})
    assert blocked.status_code == 429
    assert blocked.json()["detail"] == "工具调用过于频繁，请稍后重试。"
    assert blocked.headers["Retry-After"] == "5"

    user_id = "other"
    assert client.post(path, json={}).status_code == 200
    user_id = "local"
    now = 110.0
    assert client.post(path, json={}).status_code == 200
    blocked = client.post(path, json={})
    assert blocked.status_code == 429 and blocked.headers["Retry-After"] == "5"
