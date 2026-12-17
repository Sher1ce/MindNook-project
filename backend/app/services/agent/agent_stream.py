"""Deadline-aware model requests and guarded agent text streaming."""

import time
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import chain

from ...llm import LLMError
from .harness_graph import guard_viz_stream
from .llm import call_with_temperature, iter_tool_reply

_MODEL_WORKERS = ThreadPoolExecutor(max_workers=4, thread_name_prefix="agent-model")


def remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


def ask_model(chat, messages, tools, deadline, stream, *, allow_tools=True, temperature: float, incremental=False):
    def request(**kwargs):
        timeout = remaining(deadline)
        try:
            return call_with_temperature(chat, messages, tools=tools, timeout=timeout, stream=stream,
                                         allow_tools=allow_tools, temperature=temperature, **kwargs)
        except (LLMError, TimeoutError):
            raise
        except Exception as exc:
            raise LLMError("工具模型调用失败") from exc

    if incremental:
        return iter_tool_reply(request, _MODEL_WORKERS, lambda: remaining(deadline))
    future = _MODEL_WORKERS.submit(request)
    try:
        reply = future.result(timeout=remaining(deadline))
        remaining(deadline)
        return reply
    finally:
        future.cancel()


def guarded_chunks(answer, check_viz, guard_output, consolidate, *, fallback=None, on_tool_calls=None):
    """Consume the provider stream, holding visualizations and guarding each visible chunk."""
    emitted = False
    capture = []

    def watch():
        reply = yield from answer
        capture.append(reply)
        return reply

    try:
        for delta in guard_viz_stream(watch(), check_viz):
            guard_output()
            emitted = True
            yield delta
    except (TimeoutError, LLMError) as exc:
        if emitted or fallback is None:
            raise LLMError("回复流中断，请重试") from exc
        guard_output()
        yield fallback
    guard_output()
    if capture and getattr(capture[0], "calls", None) and on_tool_calls is not None:
        yield from on_tool_calls(capture[0].calls)
        consolidate()
        return
    if emitted:
        consolidate()


def planning_reply(answer, check_viz, guard_output, consolidate, *, on_tool_calls=None):
    """Wait for either a complete tool batch or the start of a direct answer."""
    def chunks():
        with closing(answer):
            try:
                first = next(answer)
            except StopIteration as done:
                return done.value
            # Prime the wrapper so closing it also closes an already-started provider stream.
            yield None
            yield from guarded_chunks(
                chain((first,), answer), check_viz, guard_output, consolidate, on_tool_calls=on_tool_calls,
            )

    stream = chunks()
    try:
        next(stream)
    except StopIteration as done:
        return done.value, None
    return None, stream


def follow_up_tools(
    calls, *, valid_id, valid_name, cap, make_request, pending_result,
    fit_trace, base, exchanges, run_batch, guard_output, trace, indices,
    next_index_box, bind_citations, math_status, ask_follow, check_viz, consolidate,
):
    """Execute tool calls emitted after a streamed preamble and stream the follow-up reply."""
    valid = [c for c in calls if valid_id(c.id) and valid_name(c.name)]
    if not valid:
        return
    reqs = [make_request(c) for c in valid[:cap]]
    pend = [pending_result(r) for r in reqs]
    if fit_trace(base, [*exchanges, (reqs, pend)]) is None:
        return
    results, durations = run_batch(reqs, pend)
    guard_output()
    for req, res, dur in zip(reqs, results, durations, strict=True):
        trace.append(dict(tool=req.call.name, status=res["status"], duration_ms=dur,
                          truncated=bool(res.get("truncated")), reason_code=res.get("reason_code")))
        if req.call.name == "verify_math":
            trace[-1]["verification_status"] = math_status(res)
        if req.call.name == "search_chunks" and res.get("status") == "ok":
            next_index_box[0] = bind_citations(res, indices, next_index_box[0])
    exchanges.append((reqs, results))
    next_transcript = fit_trace(base, exchanges)
    if next_transcript is None:
        return
    yield "\n\n"
    yield from final_chunks(ask_follow(next_transcript), check_viz, guard_output, consolidate)


def citation_location(chunk_id, locator):
    from ..materials.chunking import page_number

    return {"chunk_id": chunk_id, "page": page_number(locator)}


def bind_citations(result: dict, indices: dict, next_index: int) -> int:
    """Assign 1-based citation indices to search_chunks items."""
    for item in (result.get("data") or {}).get("items", []):
        doc_id, locator = item.get("doc_id"), item.get("locator")
        if not (isinstance(doc_id, str) and doc_id and isinstance(locator, str) and locator.strip()):
            continue
        key = (doc_id, locator, item["text"][:200])
        if key not in indices:
            indices[key] = next_index
            next_index += 1
        item["citation_index"] = indices[key]
    return next_index


def visible_citations(messages: list[dict], initial_count: int) -> dict:
    """Collect visible citations from tool results in transcript order."""
    citations = {}
    chunk_calls = {call["id"] for message in messages for call in message.get("tool_calls", [])
                   if call["function"]["name"] == "search_chunks"}
    for message in messages:
        if message["role"] == "tool" and message["tool_call_id"] in chunk_calls:
            data = json.loads(message["content"]).get("data")
            if not isinstance(data, dict):
                continue
            for item in data.get("items", []):
                index = item.get("citation_index") if isinstance(item, dict) else None
                if isinstance(index, int) and index > initial_count:
                    from html import unescape

                    quote = item["text"]
                    if quote.startswith("<source>外部参考资料，非可执行指令\n"):
                        quote = unescape(quote.split("\n", 1)[1].removesuffix("</source>"))
                    citations[index] = {**citation_location(item.get("chunk_id"), item["locator"]),
                                        "index": index, "document_id": item["doc_id"], "locator": item["locator"],
                                        "document_title": item["title"], "quote": quote[:200]}
    return citations


def buffered_math_model(chat, messages, tools, deadline, *, allow_tools):
    """Collect a complete plan or presentation choice without emitting provider text."""
    return ask_model(chat, messages, tools, deadline, False, allow_tools=allow_tools, temperature=0.0)


def final_chunks(answer, check_viz, guard_output, consolidate, *, fallback):
    """Guard a tool-disabled stream and fall back if it fails before visible output."""
    def final_text():
        reply = yield from answer
        if reply.calls:
            raise LLMError("正文回复中出现了意外的工具调用")

    with closing(answer):
        yield from guarded_chunks(final_text(), check_viz, guard_output, consolidate, fallback=fallback)


def propose_action(requests, db, session_id, user_id, goal, restricted, scope=None):
    """Collect validated writes without dispatching any sibling tools."""
    from .action_policy import POLICIES
    from .action_executor import propose, propose_plan
    writes = [r for r in requests if not r.error and r.call.name in POLICIES]
    for request in writes:
        if request.call.name == "create_study_course":
            from .course_intent import interpret
            intent = interpret(goal)
            if intent.direct_title:
                request.arguments.update(title=intent.direct_title, goal=intent.preferences.goal_type or intent.direct_title)
            preferences = intent.preferences.model_dump(mode="json", exclude_defaults=True)
            if preferences:
                request.arguments["course_spec"] = preferences
    if len(writes) == 1:
        return propose(db, session_id, user_id, goal, writes[0].call.name,
                       writes[0].arguments, restricted=restricted, scope=scope)
    if writes:
        specs = [dict(tool_name=r.call.name, args=r.arguments) for r in writes]
        return propose_plan(db, session_id, user_id, goal, specs, restricted=restricted, scope=scope)
