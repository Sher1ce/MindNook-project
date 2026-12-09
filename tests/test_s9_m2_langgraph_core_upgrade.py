"""S9-M2 verification at the static, graph, and public chat boundaries."""

import json
from threading import Barrier
from time import monotonic

import pytest
from test_s2a_agent_engine import ScriptedLLM, chat_path, events, install_llm

from app.services.agent import harness_graph
from app.services.agent.harness_graph import HarnessToolCall, build_agent_harness_graph, run_harness
from app.services.agent.harness_subagents import SUBAGENT_LABELS, SubagentJob, build_subagent_graph, run_subagents
from app.services.agent.llm import ToolReply
from app.services.agent.viz_template_catalog import _TEMPLATES
from app.services.agent.viz_verifier import verify_interactive_html, verify_viz_scene

_MATRIX = {"kind": "matrix-attention", "title": "Attention", "tokens": ["a", "b"],
           "q": [[0, 1], [1, 0]], "k": [[1, 0], [0, 1]], "v": [[2], [3]], "dk": 2}
_FLOW = {"kind": "stepper-flow", "title": "Handshake", "nodes": [{"id": "b", "label": "B"}],
         "steps": [{"title": "Start", "description": "Send", "activeNodes": ["b"],
                    "edge": {"from": "b", "to": "b"}}]}
_PLOT = {"kind": "function-plot", "title": "Sine", "xRange": [-6, 6],
         "params": [{"name": "a", "label": "Amplitude", "min": 0, "max": 2, "step": 0.1, "default": 1}],
         "curves": [{"label": "Wave", "expr": "a * sin(x) + pow(.5, 2) - x^-2"}]}
_INVALID = '<canvas style="background: #0f172a"></canvas>'
_VALID = '<canvas style="background: var(--ground)"></canvas>'


def _fence(source, kind="interactive-html"):
    return f"```{kind}\n{source}\n```"


@pytest.mark.parametrize("scene", [_MATRIX, _FLOW, _PLOT])
def test_runtime_scene_schemas(scene):
    assert verify_viz_scene(json.dumps(scene)) == []


@pytest.mark.parametrize(("scene", "path"), [
    ({**_MATRIX, "q": [[1], [1, 2]]}, "q"),
    ({**_MATRIX, "q": [[1], [2]]}, "k"),
    ({**_MATRIX, "v": [[float("inf")], [2]]}, "scene"),
    ({**_FLOW, "steps": [{"title": "Start", "description": "Send", "activeNodes": [{}]}]}, "steps[0].activeNodes"),
    ({**_PLOT, "xRange": [2, -1]}, "xRange"),
    ({**_PLOT, "xRange": ["2", 4]}, "xRange"),
    ({**_PLOT, "curves": [{"label": "Invalid", "expr": "pow(x)"}]}, "curves[0].expr"),
    ({**_PLOT, "curves": [{"label": "Invalid", "expr": "a + q"}]}, "curves[0].expr"),
    ({**_PLOT, "curves": [{"label": "Invalid", "expr": "x.constructor()"}]}, "curves[0].expr"),
    ({**_PLOT, "curves": [{"label": "Invalid", "expr": "sin(x,)"}]}, "curves[0].expr"),
])
def test_rejects_invalid_scenes(scene, path):
    assert verify_viz_scene(json.dumps(scene))[0].path == path


@pytest.mark.parametrize("source", [*_TEMPLATES.values(), _VALID,
    '<style>@media (prefers-color-scheme: dark) {.card {background: #0f172a}}</style><svg></svg>',
    '<style>[data-theme="night"] .card {background-color: #111827} .card {color: #111}</style><svg/>',
    '<div><script>const x = `${String("}")} ${`${1 + 2}`}`; const re = /[)]/g; // [\n</script></div>',
])
def test_accepts_offline_html_and_dark_theme_scopes(source):
    assert verify_interactive_html(source) == []


@pytest.mark.parametrize(("source", "code"), [
    (_INVALID, "dark_background"),
    ('<style>.stage {background: #000}</style><canvas></canvas>', "dark_background"),
    ('<style>.dark .stage, .stage{background: #111827}</style><svg/>', "dark_background"),
    ('<style>.stage {background:#111}</style><svg/>', "dark_background"),
    ('<style>:not(.dark) .stage{background: #111827}</style><svg/>', "dark_background"),
    ('<canvas></canvas><SCRIPT SRC="//cdn.example/test.js"></SCRIPT>', "external_asset"),
    ('<link rel="stylesheet" href="https://cdn.example/test.css"><canvas/>', "external_asset"),
    ('<style>@import "https://cdn.example/test.css";</style><canvas></canvas>', "external_asset"),
    ("<script>fetch('https://cdn.example/test')</script>", "external_asset"),
    ("<script>function run() {</script>", "js_balance"),
    ('<script>const x = "unclosed;</script>', "js_balance"),
    ("<script>const x = `${(2 + 3}`;</script>", "js_balance"),
    ("<script>const x = 1;", "html_tags"),
    ("<style>.stage {color: #111}", "html_tags"),
    ("<div><svg></div></svg>", "html_tags"),
])
def test_rejects_invalid_interactive_html(source, code):
    assert code in {issue.code for issue in verify_interactive_html(source)}


@pytest.mark.parametrize("repair_kind", ["success", "invalid", "plain"])
def test_verify_viz_routes_at_most_one_repair(repair_kind):
    feedback = []
    graph = build_agent_harness_graph()
    assert {"verify_viz", "verify_math", "repair_viz"} <= graph.get_graph().nodes.keys()

    def repair(issues):
        feedback.append(issues)
        return {"success": _fence(_VALID), "invalid": _fence(_INVALID), "plain": "文本"}[repair_kind]

    state = graph.invoke({"draft": f"开头\n\n{_fence(_INVALID)}\n\n结尾", "repair": repair})
    assert state["viz_attempts"] == len(feedback) == 1
    assert feedback[0]["issues"][0]["code"] == "dark_background"
    assert feedback[0]["retryable"]
    assert "#0f172a" not in state["draft"]
    assert state["draft"].startswith("开头") and state["draft"].endswith("结尾")
    assert [event["status"] for event in state["events"] if event["node"] == "verify_viz"] == [
        "invalid", "ok" if repair_kind == "success" else "degraded",
    ]
    if repair_kind == "success":
        assert _VALID in state["draft"] and state["viz_feedback"] is None
    else:
        assert "交互暂不可用" in state["draft"] and state["viz_feedback"]["retryable"] is False


def test_unclosed_duplicate_and_legacy_fences_are_checked():
    for draft, code in [
        ("```viz-scene\n{}", "unclosed_fence"),
        (_fence(_VALID) + "\n" + _fence(_VALID), "multiple_fences"),
        (_fence(_INVALID, "viz-html"), "dark_background"),
        (_fence(_INVALID, "html"), "dark_background"),
    ]:
        state = run_harness({"draft": draft})
        assert state["viz_status"] == "degraded"
        assert [issue["code"] for issue in state["viz_feedback"]["issues"]] == [code]


def test_lifecycle_hooks_append_events_and_report_final_tool_status():
    original = {"step": 8, "node": "prior", "subagent_id": None, "status": "ok", "duration_ms": 1,
                "summary": "previous batch"}
    previous, pre, post = [original], [], []

    def record_tool(event):
        post.append(dict(event))
        event["status"] = "changed in hook"

    state = run_harness({"events": previous, "step": 8, "deadline": monotonic() + 5,
                         "results": [{}, {}], "durations": [0.0, 0.0], "calls": [
                             HarnessToolCall(0, "search_chunks", lambda: ({"status": "ok"}, 0.2)),
                             HarnessToolCall(1, "verify_math", lambda: ({"status": "ok", "data": {}}, 0.1)),
                         ]}, {"pre_step": pre.append, "post_tool": record_tool})
    assert state["events"][0] == original and previous == [original]
    assert [event["node"] for event in pre] == ["prepare_context", "execute_tools", "verify_math", "finalize"]
    assert [event["step"] for event in pre] == [9, 10, 11, 12]
    assert [event["status"] for event in post] == ["ok", "unavailable"]
    assert all(event in state["events"] for event in post)


def test_send_parallel_workers_synthesize_in_order():
    rendezvous = Barrier(len(SUBAGENT_LABELS), timeout=6)

    def work(role):
        rendezvous.wait()
        return {"output": {"text": role, "locator": "page:3"}, "output_preview": role}

    graph = build_subagent_graph()
    assert {"subagent", "synthesize"} <= graph.get_graph().nodes.keys()
    jobs = [SubagentJob(role, lambda role=role: work(role)) for role in SUBAGENT_LABELS]
    state = run_harness({"subagents": jobs})
    subagent_events = [event for event in state["events"] if event["node"] == "subagent"]
    assert [event["subagent_id"] for event in subagent_events] == list(SUBAGENT_LABELS)
    assert all(event["status"] == "ok" for event in subagent_events)
    assert [event["label"] for event in subagent_events] == list(SUBAGENT_LABELS.values())
    assert [event["output_preview"] for event in subagent_events] == list(SUBAGENT_LABELS)
    assert [item["output"]["locator"] for item in state["subagent_results"]] == ["page:3"] * len(jobs)
    assert run_subagents([]) == {"results": [], "events": []}


def test_mixed_role_read_calls_use_send_and_keep_tool_slot_order():
    rendezvous = Barrier(2, timeout=6)

    def read(value):
        rendezvous.wait()
        return {"status": "ok", "data": value}, 0.5

    state = run_harness({"results": [{}, {}], "durations": [0.0, 0.0], "deadline": monotonic() + 8,
                         "calls": [HarnessToolCall(1, "get_viz_template", lambda: read("viz")),
                                   HarnessToolCall(0, "search_chunks", lambda: read("material"))]})
    assert [item["data"] for item in state["results"]] == ["material", "viz"]
    assert [event["subagent_id"] for event in state["events"] if event["node"] == "subagent"] == [
        "viz_designer", "material_reader",
    ]


def test_context_injection_projects_and_caps_evidence_backed_preferences():
    system = {"role": "system", "content": "课程动作约束。"}
    user = {"role": "user", "content": "请继续。"}
    notes = [{"summary": "未证实的偏好"}, {"summary": "先看相同例题", "evidence_id": "attempt:42", "rubric": "private"}]
    state = build_agent_harness_graph().invoke({"context": [system, user], "context_budget": 400},
                                              context={"harness_notes": notes})
    text = state["context"][0]["content"]
    assert text.startswith(system["content"]) and "先看相同例题" in text and "attempt:42" in text
    assert "未证实" not in text and "private" not in text and state["context"][-1] == user
    assert run_harness({"context": [system, user], "context_budget": 12, "harness_notes": notes})[
        "context"
    ] == [system, user]


def test_stream_releases_text_and_holds_a_split_visualization_fence():
    guarded = harness_graph.guard_viz_stream(["引言\n`", "`", "`interactive-html\n", _INVALID, "\n```\n后文"],
                                            harness_graph.check_viz_reply)
    assert next(guarded) == "引言\n"
    assert "".join(guarded) == "交互暂不可用，请参考文字说明。\n后文"


@pytest.mark.parametrize("stream", [False, True])
def test_public_chat_delivers_repaired_viz_without_feedback(client, monkeypatch, stream):
    def repair(messages, **options):
        assert options["allow_tools"] is False
        assert "dark_background" in messages[-1]["content"]
        return ToolReply(chunks=(_fence(_VALID),))

    llm = ScriptedLLM(ToolReply(chunks=("下图演示。\n", _fence(_INVALID))), repair)
    install_llm(monkeypatch, llm)
    path = chat_path(client)
    response = client.post(path + ("/stream" if stream else ""), json={
        "content": "请画一个画板演示正弦曲线", "web_search": "off",
    })
    assert response.status_code == 200, response.text
    text = ("".join(payload["text"] for name, payload in events(response) if name == "delta")
            if stream else client.get(path).json()[-1]["content"])
    assert len(llm.requests) == 2 and _VALID in text and "下图演示" in text and _INVALID not in text
