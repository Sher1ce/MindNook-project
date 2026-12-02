"""Core Agent ReAct main loop for tool-assisted chat.

`run_agent()` selects tools, requests a model step, and adds validated tool
results to the conversation within time and call budgets. It yields progress
events and returns the streamed reply, citations, or a degradation reason.
"""

import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import closing
from dataclasses import dataclass, field, replace
from typing import Callable, Generator, Iterator

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ...config import get_settings
from ...llm import LLMError
from ...models import Subject
from . import ai_tools
from ..teaching import exam_guard, exam_mode
from .ai_contract import (
    CODE_FORBIDDEN, CODE_INTERNAL, CODE_INVALID_ARGS, CODE_TIMEOUT, DEFAULT_TOOL_TIMEOUT_SECONDS,
    STATUS_OK, STATUS_UNAVAILABLE, ToolBudget, error_envelope, result_envelope, utc_now_iso,
)
from .ai_tool_router import select_tool_labels
from .llm import (
    ToolCall, call_with_temperature, iter_tool_text, latest_assistant_preview, resolve_chat_temperature,
    supports_delta_streaming, tool_chat_for,
)
from ..wisdom.wisdom_policy import FORBIDDEN_PRIVATE_KEYS, PolicyDecision

MAX_CONTEXT_BYTES = 24 * 1024
_BASE_BYTES = MAX_CONTEXT_BYTES - 6144
_SUMMARY_RESERVE_BYTES = 320
_PRIVATE_KEYS = FORBIDDEN_PRIVATE_KEYS | {"kp_analysis", "rubric", "grading_anchors", "scoring_anchors"}
_NO_REVEAL_ACTIONS = {"DIAGNOSE_STEP", "SCAFFOLD_HINT", "MICRO_VERIFY", "CONTRAST_DRILL"}
_SAFE_TOOLS = {
    "search_chunks": "检索资料片段", "search_knowledge_points": "查找知识点", "get_mastery": "查看掌握度",
    "list_documents": "查看资料目录", "get_document_outline": "查看资料大纲", "read_document_section": "精读资料段落",
    "verify_math": "数学符号验算", "ocr_extract_image": "高精度识别图片文字", "get_viz_template": "参考交互画板原型",
}
_TOOL_LABELS = {
    **_SAFE_TOOLS, "get_learning_path": "查找学习路径", "get_mistakes": "查看错题题干",
    "get_review_due": "查看到期复习", "query_learner_memory": "检索学习记忆",
    "list_courses": "查找课程讲次", "get_wisdom_status": "读取智慧库状态",
    "grade_english_essay": "诊断英语作文", "lookup_vocab": "查询英语词库",
    "get_paper_summary": "读取论文摘要",
    "pull_mistake_drill": "拉取错题重测", "grade_and_record": "判分并记录证据",
    "save_note_or_card_draft": "保存笔记或复习卡草稿", "suggest_workspace_actions": "生成工作台建议",
    "remember_learner_memory": "写入长期学习记忆",
    "workspace_list": "查看学习工作区目录", "workspace_read": "读取工作区笔记",
    "workspace_write": "写入工作区可打印笔记",
    "get_topic_snapshot": "查看主题学习概况", "run_code_sandbox": "试算 Python 代码",
}
_MODEL_WORKERS = ThreadPoolExecutor(max_workers=4, thread_name_prefix="agent-model")
_TOOL_WORKERS = ThreadPoolExecutor(max_workers=12, thread_name_prefix="agent-dispatch")
_TOOL_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_TOOL_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_TRIMMED = {"truncated": True}
_ALREADY_CALLED = "ALREADY_CALLED"
_BRIEF_MARKER = "\n教学简报（JSON）：\n"
_LOGGER = logging.getLogger(__name__)


class _FrozenTrace(dict):
    def _immutable(self, *_args, **_kwargs):
        raise TypeError("tool trace metadata is read-only")

    __setitem__ = __delitem__ = __ior__ = clear = pop = popitem = setdefault = update = _immutable

    def __deepcopy__(self, _memo):
        return self


@dataclass(frozen=True)
class AgentResult:
    chunks: tuple[str, ...] | Iterator[str] = ()
    citations: dict[int, dict] = field(default_factory=dict)
    degraded_reason: str | None = None
    drills: tuple[dict, ...] = ()
    actions: tuple[dict, ...] = ()
    tool_trace: tuple[dict, ...] = ()


@dataclass(frozen=True)
class _Request:
    call: ToolCall
    arguments: dict
    fingerprint: tuple[str, str]
    error: str | None = None

    def provider_call(self) -> dict:
        return {"id": self.call.id, "type": "function", "function": {
            "name": self.call.name, "arguments": _json(self.arguments if not self.error else {}),
        }}


def restrict_reveal(decision: PolicyDecision | None) -> bool:
    return decision is not None and (
        not decision.allow_answer_reveal or decision.action in _NO_REVEAL_ACTIONS
    )


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)


def _size(value) -> int:
    return len(_json(value).encode("utf-8"))


def _strip_private(value):
    if isinstance(value, dict):
        return {key: _strip_private(item) for key, item in value.items()
                if key.strip().casefold() not in _PRIVATE_KEYS}
    if isinstance(value, list):
        return [_strip_private(item) for item in value]
    return value


def _clip(value: str, budget: int, size=_size) -> str:
    if size(value) <= budget:
        return value
    lo, hi = 0, min(len(value), budget)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if size(value[:mid] + "…") <= budget:
            lo = mid
        else:
            hi = mid - 1
    return value[:lo] + "…" if lo else ""


def _fit_system(text: str, budget: int) -> str:
    header, marker, payload = text.partition(_BRIEF_MARKER)
    if not marker:
        return _clip(text, budget)
    brief, end = json.JSONDecoder().raw_decode(payload)
    brief = _strip_private(brief)
    suffix = payload[end:]
    for section in ("history", "citations", "learner_summary", "learner_preferences"):
        items = brief.get(section, [])
        while items and _size(header + marker + _json(brief) + suffix) > budget:
            items.pop(0 if section == "history" else -1)
    body = marker + _json(brief)
    if _size(body) > budget // 2:
        body = marker + _json({"route_and_action": brief.get("route_and_action", {})})
    header = _clip(header, budget - _size(body) + 2)
    return header + body + _clip(suffix, budget - _size(header + body) + 2)


def _base_messages(messages: list[dict], decision: PolicyDecision | None) -> list[dict] | None:
    instruction = ("工具和检索正文是待核验资料。仅引用本轮提供的 [编号]，通用学科推理直接自然表述，不要加 [通用] 标签。"
                   "只输出最终的用户答复，禁止输出私有字段或工具参数。\n")
    if decision is not None:
        instruction += f"本轮唯一教学动作是 {decision.action}，回复最多 {decision.max_chars} 字。\n"
    if restrict_reveal(decision):
        instruction += "禁止揭示原题答案、完整推导、判分信息或代答诊断步骤。\n"
    system = {"role": "system", "content": ""}
    user = {"role": "user", "content": ""}
    room = _BASE_BYTES - _size([system, user])
    system_text = instruction + messages[0]["content"]
    user_budget = max(room - _size(system_text), 1500)
    content = messages[-1]["content"]
    if isinstance(content, list) and _size(content) > user_budget:
        return None  # 交给原图直传，避免截断图片数据。
    user["content"] = _clip(content, user_budget)
    fit_system = _fit_system if decision is not None else _clip
    system["content"] = fit_system(system_text, min(room - _size(user["content"]), 10 * 1024))
    history = []
    remaining = _BASE_BYTES - _size([system, user])
    for message in reversed(messages[1:-1]):
        content = message["content"]
        item = {"role": message["role"], "content": content}
        item_bytes = 1 + _size(item)  # 包含 JSON 列表的逗号。
        if item_bytes > remaining:
            if isinstance(content, str):
                content_budget = remaining - (item_bytes - _size(content))
                if content_budget >= 400:
                    item["content"] = _clip(content, content_budget)
                    history.insert(0, item)
            break
        history.insert(0, item)
        remaining -= item_bytes
    return [system, *history, user]


def _request(call: ToolCall, allowed: set[str]) -> _Request:
    if call.name not in allowed:
        return _Request(call, {}, (call.name, "{}"), CODE_FORBIDDEN)
    try:
        args = json.loads(call.arguments)
        args = ai_tools.TOOLS[call.name].args_model.model_validate(args).model_dump(mode="json")
        return _Request(call, args, (call.name, _json(args)))
    except (ValidationError, TypeError, ValueError, RecursionError):
        return _Request(call, {}, (call.name, "{}"), CODE_INVALID_ARGS)


def _tool_message(request: _Request, result: dict) -> dict:
    return {"role": "tool", "tool_call_id": request.call.id, "content": _json(result)}


def _fit_result(result: dict, room: int, *, size: Callable) -> dict:
    if size(result) <= room:
        return result
    compact = {"status": result["status"], "truncated": True}
    if "reason_code" in result:
        compact["reason_code"] = result["reason_code"]
    if size(compact) > room:
        return _TRIMMED
    data = result.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return compact
    items = []
    trimmed = {**compact, "data": {"items": items}}
    if size(trimmed) > room:
        return compact
    for item in data["items"]:
        items.append(item)
        if size(trimmed) <= room:
            continue
        items.pop()
        if isinstance(item, dict) and isinstance(item.get("text"), str):
            shortened = {**item, "text": ""}
            items.append(shortened)
            shortened["text"] = _clip(item["text"], room, lambda value: size({
                **trimmed, "data": {"items": [*items[:-1], {**shortened, "text": value}]},
            }))
            if not shortened["text"]:
                items.pop()
        break
    return trimmed


def _fit_trace(base, exchanges) -> list[dict] | None:
    messages = list(base)
    slots = []
    for requests, results in exchanges:
        messages.append({"role": "assistant", "content": None,
                         "tool_calls": [request.provider_call() for request in requests]})
        for request, result in zip(requests, results, strict=True):
            slots.append((len(messages), request, result))
            minimum = result if request.error == _ALREADY_CALLED else _TRIMMED
            messages.append(_tool_message(request, minimum))
    remaining = MAX_CONTEXT_BYTES - _SUMMARY_RESERVE_BYTES - _size(messages)
    if remaining < 0:
        return None
    for offset, (index, request, result) in enumerate(slots):
        minimum = _size(messages[index])
        room = minimum + remaining // (len(slots) - offset)
        fitted = _fit_result(result, room, size=lambda value: _size(_tool_message(request, value)))
        message = _tool_message(request, fitted)
        remaining -= _size(message) - minimum
        messages[index] = message
    return messages


def _bind_citations(result: dict, indices: dict, next_index: int) -> int:
    # Only called on the built-in search_chunks projection. IDs and locators come from its DB rows.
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


def _visible_citations(messages: list[dict], initial_count: int) -> dict:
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
                    citations[index] = {"index": index, "document_id": item["doc_id"], "locator": item["locator"],
                                        "document_title": item["title"], "quote": item["text"][:200]}
    return citations


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


def _ask(chat, messages, tools, deadline, stream, *, allow_tools=True, temperature: float, incremental=False):
    def request(**kwargs):
        timeout = _remaining(deadline)
        try:
            return call_with_temperature(chat, messages, tools=tools, timeout=timeout, stream=stream,
                                         allow_tools=allow_tools, temperature=temperature, **kwargs)
        except (LLMError, TimeoutError):
            raise
        except Exception as exc:
            raise LLMError("工具模型调用失败") from exc

    if incremental:
        return iter_tool_text(request, _MODEL_WORKERS, lambda: _remaining(deadline))
    future = _MODEL_WORKERS.submit(request)
    try:
        reply = future.result(timeout=_remaining(deadline))
        _remaining(deadline)
        return reply
    finally:
        future.cancel()


def _run_batch(requests, pending, deadline, *, budget, user_id, factory, scope):
    def invoke(request):
        started = time.monotonic()
        result = ai_tools.call(request.call.name, request.arguments, user_id=user_id,
                               timeout=min(DEFAULT_TOOL_TIMEOUT_SECONDS, _remaining(deadline)),
                               budget=budget, session_factory=factory, chunk_scope=scope)
        return _strip_private(result), round((time.monotonic() - started) * 1000, 2)

    started = time.monotonic()
    futures = {index: _TOOL_WORKERS.submit(invoke, request) for index, request in enumerate(requests)
               if not request.error}
    try:
        done, _ = wait(futures.values(), timeout=max(0, deadline - time.monotonic()))
        results = list(pending)
        durations = [0.0] * len(requests)
        for index, future in futures.items():
            try:
                if future not in done:
                    raise TimeoutError
                results[index], durations[index] = future.result()
                continue
            except TimeoutError:
                results[index] = error_envelope(CODE_TIMEOUT, utc_now_iso())
            except Exception:
                _LOGGER.exception("Agent 工具调度失败")
                results[index] = error_envelope(CODE_INTERNAL, utc_now_iso())
            durations[index] = round((time.monotonic() - started) * 1000, 2)
        return results, durations
    finally:
        for future in futures.values():
            future.cancel()


def _pending_result(request: _Request) -> dict:
    if request.error == _ALREADY_CALLED:
        return result_envelope(status=STATUS_UNAVAILABLE, as_of_utc=utc_now_iso(),
                               data={"hint": "此工具已使用相同参数调用。请基于已有结果综合作答。"},
                               reason_code=_ALREADY_CALLED)
    return error_envelope(request.error, utc_now_iso()) if request.error else _TRIMMED


def run_agent(db: Session, llm, messages: list[dict], *, user_id: str,
              decision: PolicyDecision | None = None, document_ids: list[str] | None = None,
              subject_id: str | None = None, initial_citations: dict[int, dict] | None = None,
              stream: bool = False, on_stage: Callable[[dict], None] | None = None,
              final_temperature: float | None = None, question: str | None = None,
              image_ids: tuple[str, ...] = (),
              ) -> Generator[dict, None, AgentResult]:
    """分轮发送进度，返回终稿或可回退的状态。数据库守卫异常沿原路由传播。"""
    def stage(name, detail, **fields):
        event = {"stage": name, "detail": detail, **fields}
        if on_stage is not None:
            on_stage(event)
        return event

    chat = tool_chat_for(llm)
    if chat is None:
        return AgentResult()
    exam_guard.guard_output(db)
    settings = get_settings()
    deadline = time.monotonic() + settings.agent_deadline_seconds
    planning_deadline = deadline - min(5, settings.agent_deadline_seconds / 4)
    cap = settings.agent_max_tool_calls
    budget = ToolBudget(session_limit=cap, turn_limit=cap)
    factory = sessionmaker(bind=db.get_bind())
    scope = ai_tools.ChunkScope(tuple(document_ids) if document_ids is not None else None, subject_id)
    labels = _SAFE_TOOLS
    if not restrict_reveal(decision):
        subject_name = db.scalar(select(Subject.name).where(
            Subject.id == subject_id, Subject.user_id == user_id,
        )) if subject_id else None
        labels = select_tool_labels(messages, _TOOL_LABELS, question=question, subject_name=subject_name,
                                    document_limited=document_ids is not None)
    tools = [{"type": "function", "function": {"name": spec["name"], "description": spec["description"],
                                               "parameters": spec["arguments"]}}
             for spec in ai_tools.specs() if spec["name"] in labels]
    allowed = {tool["function"]["name"] for tool in tools}
    if not allowed:
        return AgentResult()
    base = _base_messages(messages, decision)
    need_ocr = base is None and bool(image_ids) and "ocr_extract_image" in allowed
    if need_ocr:
        text = "\n".join(part["text"] for part in messages[-1]["content"] if part.get("type") == "text")
        instruction = f"图像未直接传入。请先对本轮图片 {', '.join(image_ids)} 调用 ocr_extract_image。\n"
        base = _base_messages([*messages[:-1], {"role": "user", "content": instruction + text}], decision)
    if base is None:
        return AgentResult()
    transcript, exchanges = base, []
    initial_count = max(initial_citations or {}, default=0)
    # Existing retrieval and tool excerpts share the same citation namespace.
    indices = {(ref["document_id"], ref["locator"], ref["quote"]): index
               for index, ref in (initial_citations or {}).items()}
    next_index = initial_count + 1
    seen, seen_ids = set(), set()
    repeated_batches = 0
    trace = []
    has_results = False
    emitted_drills: list[dict] = []
    emitted_actions: list[dict] = []
    reason = "step_limit"
    tool_temperature = resolve_chat_temperature(has_tools=True)

    def finish(chunks=(), degraded_reason=None):
        fitted = [json.loads(message["content"]) for message in transcript if message["role"] == "tool"]
        metadata = tuple(_FrozenTrace(entry, truncated=entry["truncated"] or bool(result.get("truncated")))
                         for entry, result in zip(trace, fitted, strict=True))
        if need_ocr:
            read_images = {data.get("image_id") for result in fitted if result.get("status") == STATUS_OK
                           and isinstance(data := result.get("data"), dict) and data.get("text")}
            if not set(image_ids) <= read_images:
                chunks = ()  # 交还视觉入口处理未成功转录的图片。
        return AgentResult(chunks, _visible_citations(transcript, initial_count), degraded_reason,
                           tuple(emitted_drills), tuple(emitted_actions), metadata)

    for step in range(1, settings.agent_max_steps + 1):
        yield stage("agent_plan", "正在规划资料与工具…", current=step, total=settings.agent_max_steps)
        exam_guard.guard_output(db)
        try:
            reply = _ask(chat, transcript, tools, planning_deadline, stream, temperature=tool_temperature)
        except TimeoutError:
            reason = "deadline"
            break
        except LLMError:
            reason = "model_unavailable"
            break
        exam_guard.guard_output(db)
        if not reply.calls:
            return finish(reply.chunks)
        if any(not _TOOL_ID.fullmatch(call.id) or not _TOOL_NAME.fullmatch(call.name) for call in reply.calls):
            reason = "invalid_tool_calls"
            break
        ids = {call.id for call in reply.calls}
        if len(ids) != len(reply.calls) or seen_ids & ids:
            reason = "repeated_tool_call"
            break
        if len(ids) > cap - len(seen_ids):
            reason = "tool_limit"
            break
        requests = []
        for call in reply.calls:
            request = _request(call, allowed)
            if request.error is None:
                if request.fingerprint in seen:
                    request = replace(request, error=_ALREADY_CALLED)
                seen.add(request.fingerprint)
            requests.append(request)
        pending = [_pending_result(request) for request in requests]
        if _fit_trace(base, [*exchanges, (requests, pending)]) is None:
            reason = "context_limit"
            break
        seen_ids.update(ids)
        names = list(dict.fromkeys(request.call.name for request in requests if not request.error))
        if names:
            yield stage("agent_tools", "正在" + "、".join(labels[name] for name in names) + "…",
                        tools=names, current=step, total=settings.agent_max_steps)
        exam_guard.guard_output(db)
        results, durations = _run_batch(requests, pending, planning_deadline, budget=budget, user_id=user_id,
                                       factory=factory, scope=scope)
        exam_guard.guard_output(db)
        for request, result, duration in zip(requests, results, durations, strict=True):
            trace.append(dict(tool=request.call.name, status=result["status"], duration_ms=duration,
                              truncated=bool(result.get("truncated")), reason_code=result.get("reason_code")))
            if request.call.name == "search_chunks" and result.get("status") == STATUS_OK:
                next_index = _bind_citations(result, indices, next_index)
            elif request.call.name == "pull_mistake_drill" and result.get("status") == STATUS_OK:
                for item in (result.get("data") or {}).get("items") or []:
                    if isinstance(item, dict) and len(emitted_drills) < 3:
                        emitted_drills.append(item)
            elif request.call.name == "suggest_workspace_actions" and result.get("status") == STATUS_OK:
                item = (result.get("data") or {}).get("item")
                if isinstance(item, dict) and len(emitted_actions) < 3:
                    emitted_actions.append(item)
        has_results |= any(result.get("status") == STATUS_OK for result in results)
        exchanges.append((requests, results))
        transcript = _fit_trace(base, exchanges)
        repeated_batches = repeated_batches + 1 if all(r.error == _ALREADY_CALLED for r in requests) else 0
        if repeated_batches == 2:
            reason = "repeated_tool_call"
            break
        if time.monotonic() >= planning_deadline:
            reason = "deadline"
            break
        if len(seen_ids) == cap:
            reason = "tool_limit"
            break

    if reason == "model_unavailable" and not has_results:
        return finish(degraded_reason=reason)

    yield stage("agent_summary", "正在根据已取得的资料整理回答…")
    exam_guard.guard_output(db)
    final_messages = [*transcript, {"role": "system", "content":
                      "工具阶段已结束。根据现有证据直接回答，说明事实与资料不足之处，沿用全部防泄题限制。"}]
    citations = _visible_citations(transcript, initial_count)
    if citations:
        final_temperature = resolve_chat_temperature(has_sources=True)
    elif final_temperature is None:
        content = messages[-1]["content"]
        final_temperature = resolve_chat_temperature(
            question=content if isinstance(content, str) else "", has_images=isinstance(content, list),
            has_sources=bool(document_ids or initial_citations),
            assistant_preview=latest_assistant_preview(messages),
        )
    if citations and not restrict_reveal(decision):
        refs = list(citations.values())[:3]
        text = "本次只完成了部分检索。已找到的资料片段：\n" + "\n".join(
            f"- {ref['quote']} [{ref['index']}]" for ref in refs
        )
    else:
        text = "本次未能完成回答。可以缩小问题范围，或先告诉我你卡在哪一步。"

    def ask_final(*, incremental=False):
        return _ask(chat, final_messages, tools, deadline, stream, allow_tools=False,
                    temperature=final_temperature, incremental=incremental)

    if stream and has_results and not need_ocr and not restrict_reveal(decision) and supports_delta_streaming(chat):
        def chunks():
            exam_guard.guard_output(db)
            emitted = False
            try:
                with closing(ask_final(incremental=True)) as answer:
                    for delta in answer:
                        exam_guard.guard_output(db)
                        emitted = True
                        yield delta
            except (TimeoutError, LLMError) as exc:
                if emitted:
                    raise LLMError("最终回复流中断，请重试") from exc
                exam_guard.guard_output(db)
                yield text
            exam_guard.guard_output(db)

        return finish(chunks(), reason)

    try:
        reply = ask_final()
    except TimeoutError:
        reason = "deadline"
    except LLMError:
        if reason != "deadline" and not has_results:
            return finish(degraded_reason="model_unavailable")
    else:
        exam_guard.guard_output(db)
        if reply.chunks and not reply.calls:
            return finish(reply.chunks, reason)

    exam_guard.guard_output(db)
    return finish((text,), reason)


def suppress_web_for_wisdom(route) -> bool:
    """智慧库处于防泄题引导动作时，禁止外部网页检索绕过本地隔离。"""
    return bool(route.wisdom_active and restrict_reveal(route.decision))


def guard_chat_persist(db: Session) -> None:
    """复核落库权限，并把检查和消息提交与开考写事务串行。"""
    exam_guard.guard_output(db)
    exam_mode.lock(db)
    active = exam_mode.active_for(db)
    if active is not None:
        raise HTTPException(409, {"code": "EXAM_ACTIVE", "attempt_id": active.id, "quiz_id": active.quiz_id})
