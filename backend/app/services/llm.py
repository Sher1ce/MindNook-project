"""OpenAI-compatible tool completions over the existing app.llm client."""

from dataclasses import dataclass
from functools import partial
from time import monotonic

from openai import APITimeoutError

from ..llm import LLMClient, LLMError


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


def _stream_reply(stream, deadline):
    chunks, calls = [], {}
    reason = None
    with stream:
        for event in stream:
            if monotonic() >= deadline:
                raise TimeoutError
            if not event.choices:
                continue
            choice = event.choices[0]
            if choice.delta.content:
                chunks.append(choice.delta.content)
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
                    timeout: float, stream: bool = False, allow_tools: bool = True) -> ToolReply:
    """Send one request. Buffer text until the completion is known to be a final answer."""
    deadline = monotonic() + timeout
    try:
        response = llm.client.chat.completions.create(
            model=llm.model, messages=messages, tools=tools,
            tool_choice="auto" if allow_tools else "none",
            extra_body={"thinking": {"type": "disabled"}},
            max_tokens=2000, temperature=0.3, timeout=timeout, stream=stream,
        )
        if stream:
            return _stream_reply(response, deadline)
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
