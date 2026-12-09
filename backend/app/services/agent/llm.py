"""Chat temperature policy and OpenAI-compatible completions over app.llm."""

import re
from dataclasses import dataclass
from functools import partial
from inspect import Parameter, signature
from queue import Empty, Queue
from threading import Event
from time import monotonic
from typing import TYPE_CHECKING

from openai import APITimeoutError

from ...llm import LLMClient, LLMError

if TYPE_CHECKING:
    from .research import Plan

_PRECISION_INTENT = re.compile(
    r"推导|证明|公式|算式|方程|极限|导数|求导|微分|积分|泰勒|矩阵|函数|编程|代码|算法|"
    r"画(?:个|张|一个|一张)?图|绘图|作图|画板|曲线|图像|图形|图示|动画|可视化|viz-scene|interactive-html|"
    r"(?<![a-z0-9_])(?:python|javascript|typescript|sql|latex|svg|canvas)(?![a-z0-9_])",
    re.IGNORECASE,
)


def resolve_chat_temperature(*, mode: str = "tutor", question: str = "", has_images: bool = False,
                             has_sources: bool = False, has_tools: bool = False, json_mode: bool = False,
                             assistant_preview: str = "") -> float:
    if has_tools or json_mode:
        return 0.15
    if (mode == "material" or has_images or has_sources or _PRECISION_INTENT.search(question)
            or "viz-scene" in assistant_preview.casefold()
            or "interactive-html" in assistant_preview.casefold()):
        return 0.40
    return 0.55


def latest_assistant_preview(messages: list[dict]) -> str:
    return next((message.get("content") or "" for message in reversed(messages) if message["role"] == "assistant"), "")


def resolve_plan_temperature(plan: "Plan") -> float:
    return resolve_chat_temperature(
        mode=plan.mode, question=plan.question, has_images=bool(plan.images or plan.staged_images),
        has_sources=bool(plan.document_ids or plan.hits or plan.sources),
        assistant_preview=latest_assistant_preview(plan.messages),
    )


def _accepts_keyword(method, name, *, allow_kwargs=True):
    try:
        parameters = signature(method).parameters.values()
    except (TypeError, ValueError):
        parameters = ()
    keyword_kinds = (Parameter.POSITIONAL_OR_KEYWORD, Parameter.KEYWORD_ONLY)
    return any((allow_kwargs and p.kind == Parameter.VAR_KEYWORD) or (p.name == name and p.kind in keyword_kinds)
               for p in parameters)


def supports_delta_streaming(chat):
    return _accepts_keyword(chat, "on_delta", allow_kwargs=False)


def call_with_temperature(method, messages, *, temperature: float, **kwargs):
    if _accepts_keyword(method, "temperature"):
        kwargs["temperature"] = temperature
    return method(messages, **kwargs)


def call_chat(llm, messages, *, temperature: float):
    return call_with_temperature(llm.chat, messages, temperature=temperature)


def stream_chat(llm, messages, *, temperature: float):
    streamer = getattr(llm, "chat_stream", None)
    if callable(streamer):
        return call_with_temperature(streamer, messages, temperature=temperature)
    return (call_chat(llm, messages, temperature=temperature),)


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class ToolReply:
    chunks: tuple[str, ...] = ()
    calls: tuple[ToolCall, ...] = ()


def _reply(chunks, calls, reason):
    if reason == "tool_calls" and calls and all(call.id and call.name for call in calls):
        return ToolReply(calls=tuple(calls))
    if reason == "stop" and not calls and "".join(chunks).strip():
        return ToolReply(chunks=tuple(chunks))
    raise LLMError("工具模型返回了不完整的响应")


def _stream_reply(stream, deadline, on_delta=None):
    chunks, calls = [], {}
    reason = None
    with stream:
        for event in stream:
            if monotonic() >= deadline:
                raise TimeoutError
            if not event.choices:
                continue
            choice = event.choices[0]
            if on_delta is not None and (choice.delta.tool_calls or choice.finish_reason == "tool_calls"):
                raise LLMError("最终回复中出现了意外的工具调用")
            if choice.delta.content:
                chunks.append(choice.delta.content)
                if on_delta is not None:
                    on_delta(choice.delta.content)
            for part in choice.delta.tool_calls or ():
                call = calls.setdefault(part.index, ["", "", ""])
                if part.id:
                    call[0] = part.id
                if part.function:
                    if part.function.name:
                        call[1] = part.function.name
                    call[2] += part.function.arguments or ""
            reason = choice.finish_reason or reason
    return _reply(chunks, [ToolCall(*calls[index]) for index in sorted(calls)], reason)


def chat_with_tools(llm: LLMClient, messages: list[dict], *, tools: list[dict],
                    timeout: float, stream: bool = False, allow_tools: bool = True,
                    temperature: float | None = None, on_delta=None) -> ToolReply:
    """Send one request and optionally emit text from the tool-disabled stream."""
    if allow_tools or temperature is None:
        temperature = resolve_chat_temperature(has_tools=allow_tools)
    deadline = monotonic() + timeout
    try:
        response = llm.client.chat.completions.create(
            model=llm.model, messages=messages, tools=tools,
            tool_choice="auto" if allow_tools else "none",
            extra_body={"thinking": {"type": "disabled"}},
            max_tokens=8192, temperature=temperature, timeout=timeout, stream=stream,
        )
        if stream:
            bind = getattr(on_delta, "_bind_stream", None)
            if callable(bind):
                bind(response)
            return _stream_reply(response, deadline, None if allow_tools else on_delta)
        choice = response.choices[0]
        message = choice.message
        calls = [ToolCall(call.id, call.function.name, call.function.arguments)
                 for call in message.tool_calls or ()]
        return _reply([message.content or ""], calls, choice.finish_reason)
    except APITimeoutError as exc:
        raise TimeoutError from exc
    except (LLMError, TimeoutError):
        raise
    except Exception as exc:
        raise LLMError("工具模型调用失败") from exc


def tool_chat_for(llm):
    if isinstance(llm, LLMClient):
        return partial(chat_with_tools, llm)
    # Alternate providers and test doubles can opt in without changing the legacy contract.
    method = getattr(llm, "chat_with_tools", None)
    return method if callable(method) else None


def iter_tool_text(request, executor, remaining):
    """Relay a blocking provider callback to a deadline-aware caller iterator."""
    updates = Queue()
    closed = Event()
    active_streams = []

    def bind_stream(stream):
        active_streams.append(stream)
        if closed.is_set() and callable(getattr(stream, "close", None)):
            stream.close()

    def on_delta(text):
        if closed.is_set():
            raise LLMError("最终回复流已关闭")
        updates.put(text)

    on_delta._bind_stream = bind_stream
    future = executor.submit(request, on_delta=on_delta)
    complete = object()
    future.add_done_callback(lambda _: updates.put(complete))
    received = False
    try:
        while True:
            try:
                update = updates.get(timeout=remaining())
            except Empty as exc:
                raise TimeoutError from exc
            remaining()
            if update is complete:
                reply = future.result()
                if reply.calls or not reply.chunks:
                    raise LLMError("工具模型返回了不完整的响应")
                if not received:
                    yield from reply.chunks
                return
            received = True
            yield update
    finally:
        closed.set()
        for stream in active_streams:
            close = getattr(stream, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass
        future.cancel()
