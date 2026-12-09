"""Parallel study workers over caller-authorized, read-only inputs."""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from operator import add
from time import monotonic
from typing import Annotated, TypedDict

SUBAGENT_LABELS = {
    "material_reader": "资料精读",
    "academic_search": "学术检索",
    "math_verifier": "数学验算",
    "viz_designer": "可视化设计",
    "memory_curator": "记忆顾问",
}
_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class SubagentJob:
    subagent_id: str
    run: Callable[[], dict]


class _WorkerInput(TypedDict):
    job: SubagentJob
    order: int
    step: int


class _SubagentState(TypedDict, total=False):
    jobs: list[SubagentJob]
    step: int
    outcomes: Annotated[list[tuple[int, dict, dict]], add]
    results: list[dict]
    events: list[dict]


class _SubagentOutput(TypedDict):
    results: list[dict]
    events: list[dict]


def _run_worker(state: _WorkerInput):
    job = state["job"]
    started = monotonic()
    try:
        result = job.run()
        if not isinstance(result, dict):
            raise TypeError("subagent output must be a dictionary")
        status = result.get("status", "ok")
        preview = result.get("output_preview")
        if not isinstance(preview, str):
            preview = json.dumps(result.get("output", ""), ensure_ascii=False, default=str)
    except TimeoutError:
        result, status, preview = {}, "timeout", ""
    except Exception:
        _LOGGER.exception("Harness subagent failed: %s", job.subagent_id)
        result, status, preview = {}, "error", ""
    label = SUBAGENT_LABELS[job.subagent_id]
    event = {
        "step": state["step"], "node": "subagent", "subagent_id": job.subagent_id, "label": label,
        "status": status, "duration_ms": round((monotonic() - started) * 1000, 2),
        "summary": label, "output_preview": preview[:180],
    }
    return {"outcomes": [(state["order"], {**result, "subagent_id": job.subagent_id, "status": status}, event)]}


def synthesize(state: _SubagentState) -> _SubagentOutput:
    # Merge into one ordered handoff. Source payloads retain their identifiers and locators.
    outcomes = sorted(state.get("outcomes", []), key=lambda item: item[0])
    return {"results": [item[1] for item in outcomes], "events": [item[2] for item in outcomes]}


@lru_cache(maxsize=1)
def build_subagent_graph():
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import Send

    def fan_out(state):
        return [Send("subagent", {"job": job, "order": index, "step": state.get("step", 0)})
                for index, job in enumerate(state["jobs"])] or "synthesize"

    graph = StateGraph(_SubagentState, output_schema=_SubagentOutput)
    graph.add_node("subagent", _run_worker)
    graph.add_node("synthesize", synthesize)
    graph.add_conditional_edges(START, fan_out, ["subagent", "synthesize"])
    graph.add_edge("subagent", "synthesize")
    graph.add_edge("synthesize", END)
    return graph.compile()


def run_subagents(jobs: list[SubagentJob], *, step: int = 0) -> _SubagentOutput:
    if any(job.subagent_id not in SUBAGENT_LABELS for job in jobs):
        raise ValueError("unknown Harness subagent")
    return build_subagent_graph().invoke({"jobs": jobs, "step": step})
