import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest

from app.config import get_settings
from app.routers.agent import chat
from app.services.agent import ai_tool_math, ai_tools, research
from app.services.agent.llm import ToolCall, ToolReply
from app.services.agent.math_problem import math_problem
from app.services.platform.heavy_work import COURSE_WORK, PDF_WORK, heavy_work_slot
from app.services.teaching import teaching, teaching_math_check


class MathModel:
    def __init__(self, planned=None, draft="错答案 FINAL_WRONG"):
        self.planned = planned if planned is not None else {"operation": "diff", "expression": "x**2"}
        self.draft = draft
        self.requests = []

    def chat_with_tools(self, messages, *, allow_tools, stream, **kwargs):
        self.requests.append((allow_tools, stream))
        if allow_tools and self.planned:
            call = ToolCall("proof", "verify_math", json.dumps(self.planned))
            return ToolReply(chunks=("错答案 PLAN_WRONG",), calls=(call,))
        return ToolReply(chunks=(self.draft,))

    def chat_once(self, *args, **kwargs):
        pytest.fail("验算轮次不应另行调用标题模型")

    def chat(self, *args, **kwargs):
        pytest.fail("验算轮次不应回退到未核验模型回答")

    chat_stream = chat


def _messages_path(client):
    session = client.post("/api/chat/sessions", json={})
    assert session.status_code == 200
    return f"/api/chat/sessions/{session.json()['id']}/messages"


def _events(response):
    assert response.status_code == 200
    parsed = []
    for block in response.text.strip().split("\n\n"):
        event, data = block.splitlines()
        parsed.append((event.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    assert not any(name == "error" for name, _ in parsed), response.text
    return parsed


def _model(monkeypatch, model):
    monkeypatch.setattr(chat, "get_llm", lambda: model)
    monkeypatch.setattr(research, "get_llm", lambda: model)


def _envelope(status, exact="unknown"):
    return {"status": "ok", "elapsed_ms": 0.25, "data": {"verification_status": status, "result": exact}}


def test_stream_holds_both_drafts_and_persists_exact_receipt(client, monkeypatch):
    model = MathModel()
    _model(monkeypatch, model)
    calls = []
    real_call = ai_tools.call

    def verify(name, args, **kwargs):
        calls.append((name, args, kwargs["timeout"]))
        return real_call(name, args, **kwargs)

    monkeypatch.setattr(ai_tools, "call", verify)
    path = _messages_path(client)
    response = client.post(path + "/stream", json={"content": "求 x^2 的导数", "web_search": "off"})
    events = _events(response)
    assert not any(text in response.text for text in ("PLAN_WRONG", "FINAL_WRONG"))
    assert "2*x" in "".join(data["text"] for name, data in events if name == "delta")
    ran = [data["stage"] for name, data in events if name == "stage"]
    assert ran.index("agent_plan") < ran.index("agent_tools") < ran.index("agent_summary")
    assert model.requests == [(True, False), (False, False)]
    assert len(calls) == 1 and calls[0][0] == "verify_math" and 0 < calls[0][2] <= 2
    meta = next(data for name, data in events if name == "meta")
    trace = meta["tool_trace"][0]
    assert trace["verification_status"] == "verified"
    assert trace["receipt"] == {
        "input": "x ** 2", "operation": "diff", "engine": "SymPy", "exact_result": "2*x", "variable": "x",
    }
    assert client.get(path).json()[-1]["tool_trace"] == [trace]


@pytest.mark.parametrize("state", ["unknown", "timeout"])
def test_unverified_result_never_runs_final_model_or_releases_candidate(client, monkeypatch, state):
    model = MathModel()
    _model(monkeypatch, model)
    monkeypatch.setattr(ai_tools, "call", lambda *args, **kwargs: _envelope(state, "UNVERIFIED_NUMBER"))
    response = client.post(_messages_path(client), json={"content": "求 x^2 的导数"})
    assert response.status_code == 200, response.text
    message = response.json()["assistant_message"]
    assert "验算" in message["content"] and "UNVERIFIED_NUMBER" not in message["content"]
    assert "WRONG" not in message["content"] and model.requests == [(True, False)]
    assert message["tool_trace"][0]["verification_status"] == state
    assert message["tool_trace"][0]["receipt"] is None


@pytest.mark.parametrize("planned", [{}, {"operation": "diff", "expression": "x**3"}])
def test_missing_or_mismatched_plan_releases_no_answer(client, monkeypatch, planned):
    model = MathModel(planned)
    _model(monkeypatch, model)
    monkeypatch.setattr(ai_tools, "call", lambda *args, **kwargs: pytest.fail("计划不能绑定原题"))
    response = client.post(_messages_path(client), json={"content": "对 x^2 求导"})
    assert response.status_code == 200, response.text
    message = response.json()["assistant_message"]
    assert "WRONG" not in message["content"]
    assert message["tool_trace"][0]["verification_status"] == "unknown"


def test_unsupported_extremum_degrades_without_automatic_web_search(client, monkeypatch):
    model = MathModel()
    _model(monkeypatch, model)
    monkeypatch.setattr(get_settings(), "tavily_api_key", "test-key")
    monkeypatch.setattr(research.websearch, "search_for_chat", lambda *args, **kwargs: pytest.fail("不需要预检索"))
    events = _events(client.post(_messages_path(client) + "/stream", json={"content": "求 x^2 的极值", "web_search": "auto"}))
    metadata = next(data for name, data in events if name == "meta")
    assert metadata["skip_reason"] == "not_needed"
    assert metadata["tool_trace"][0]["verification_status"] == "unknown"
    assert model.requests == []


def test_false_identity_is_a_verified_boolean_result(client, monkeypatch):
    model = MathModel({"operation": "equals", "expression": "x+1", "rhs": "x+2"})
    _model(monkeypatch, model)
    response = client.post(_messages_path(client), json={"content": "判断 x+1 = x+2 是否成立"})
    assert response.status_code == 200, response.text
    message = response.json()["assistant_message"]
    assert "两式不恒等" in message["content"]
    [trace] = message["tool_trace"]
    assert trace["verification_status"] == "verified" and trace["receipt"]["exact_result"] is False


@pytest.mark.parametrize("operation", [COURSE_WORK, PDF_WORK])
def test_busy_slot_skips_without_launching_sympy(client, monkeypatch, operation):
    model = MathModel()
    _model(monkeypatch, model)
    monkeypatch.setattr(ai_tool_math, "_verification_result",
                        lambda *args: pytest.fail("共享槽繁忙时不应启动数学验算"))
    path = _messages_path(client)
    entered, finish = Event(), Event()

    def occupy():
        with heavy_work_slot(operation):
            entered.set()
            assert finish.wait(5)

    with ThreadPoolExecutor(max_workers=1) as worker:
        busy = worker.submit(occupy)
        try:
            assert entered.wait(5)
            response = client.post(path, json={"content": "求 x^2 的导数"})
            assert response.status_code == 200, response.text
            message = response.json()["assistant_message"]
            assert message["tool_trace"][0]["verification_status"] == "skipped"
            assert "跳过自动验算" in message["content"]
            assert model.requests == [(True, False)]
        finally:
            finish.set()
        busy.result(5)


@pytest.mark.parametrize(("source", "operation", "variable"), [
    ("x² 的导数是多少？", "diff", "x"),
    ("differentiate t^2 with respect to t", "diff", "t"),
    ("判断 (x+1)^2=x^2+2x+1 是否正确", "equals", "x"),
    ("解方程 x^2=4", "solve", "x"),
    ("1/2 + 2/5 = ?", "simplify", "x"),
])
def test_parser_binds_operation_and_variable(source, operation, variable):
    args = math_problem(source)
    assert args is not None and (args.operation, args.variable) == (operation, variable)


@pytest.mark.parametrize("source", [
    "求 Abs(x) 的导数", "判断 x/x = 1 是否成立", "在 x=0 处求 x^2 的导数",
    "求 x^2 的导数，并且只在 x=2 作答",
])
def test_domain_and_point_conditions_cannot_be_dropped(source):
    assert math_problem(source) is None


def _question(answer, **extra):
    return {"id": "original", "stem": "求 x^2 的导数", "type": "short_answer",
            "answer": answer, "meta": {"self_check": {"version": 1, "passed": True}}, **extra}


def test_teaching_math_downgrades_wrong_answer_and_rechecks_changed_fingerprint(monkeypatch):
    block = SimpleNamespace(content_md="用基本法则练习符号变换。")
    lecture = block.content_md
    correct = teaching.self_check_questions(block, lecture, [_question("x*2")])[0]
    assert correct["answer"] == "x*2"
    verified = correct["meta"]["math_verification"]
    assert verified["status"] == "verified"

    with monkeypatch.context() as patch:
        patch.setattr(teaching_math_check, "verify_math", lambda *args, **kwargs: pytest.fail("内容指纹未变"))
        assert teaching.self_check_questions(block, lecture, [correct])[0] == correct

    incorrect = teaching.self_check_questions(block, lecture, [{**correct, "answer": "9*x"}])[0]
    assert incorrect["id"] != correct["id"] and incorrect["answer"] == ""
    assert teaching.is_open_question(incorrect)
    assert incorrect["meta"]["math_verification"]["status"] == "incorrect"
    assert incorrect["meta"]["math_verification"]["fingerprint"] != verified["fingerprint"]


def test_teaching_unknown_and_ambiguous_choice_are_open_exercises(monkeypatch):
    block = SimpleNamespace(content_md="用基本法则练习符号变换。")
    tied = _question("A", type="single_choice", options=[{"key": "A", "text": "2*x"}, {"key": "B", "text": "x*2"}])
    [choice] = teaching.self_check_questions(block, block.content_md, [tied])
    assert teaching.is_open_question(choice)
    monkeypatch.setattr(teaching_math_check, "verify_math",
                        lambda *args, **kwargs: SimpleNamespace(data={"verification_status": "unknown"}))
    [unknown] = teaching.self_check_questions(block, block.content_md, [_question("2*x")])
    assert teaching.is_open_question(unknown)
    assert unknown["meta"]["math_verification"]["status"] == "unknown"
