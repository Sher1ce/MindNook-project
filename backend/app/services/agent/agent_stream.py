"""Deadline-aware model requests and guarded agent text streaming."""

import time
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


def guarded_chunks(answer, check_viz, guard_output, consolidate, *, fallback=None):
    """Consume the provider stream, holding visualizations and guarding each visible chunk."""
    emitted = False
    try:
        for delta in guard_viz_stream(answer, check_viz):
            guard_output()
            emitted = True
            yield delta
    except (TimeoutError, LLMError) as exc:
        if emitted or fallback is None:
            raise LLMError("回复流中断，请重试") from exc
        guard_output()
        yield fallback
    guard_output()
    if emitted:
        consolidate()


def planning_reply(answer, check_viz, guard_output, consolidate):
    """Wait for either a complete tool batch or the start of a direct answer."""
    def chunks():
        with closing(answer):
            try:
                first = next(answer)
            except StopIteration as done:
                return done.value
            # Prime the wrapper so closing it also closes an already-started provider stream.
            yield None
            yield from guarded_chunks(chain((first,), answer), check_viz, guard_output, consolidate)

    stream = chunks()
    try:
        next(stream)
    except StopIteration as done:
        return done.value, None
    return None, stream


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
