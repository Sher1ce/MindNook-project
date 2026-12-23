"""Shared request preparation, serialization and streaming for chat endpoints."""
from __future__ import annotations

from collections import deque
from threading import Condition, Lock, Thread, Timer
from collections.abc import Generator
from contextlib import closing
import hashlib
import json
import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from urllib.parse import urlparse

import anyio
from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from ...llm import FakeLLM, LLMError
from ...models import Document, Subject, now, ChatMessage, ChatSession, LearningEvent
from ...schemas import ChatOut, MessageOut
from ...schemas.agent_actions import ChatMessageCreate, ChatStreamCreate
from ...schemas.content import ResponseStyle
from . import agent_engine, chat_images
from .harness_graph import compact_history
from ..knowledge.memory_self_manage import consolidate_turn_memory
from ..teaching.teaching_visualization import INTERACTIVE_ANIMATION_RULE
from ..wisdom.wisdom_router import WisdomRouteResult

if TYPE_CHECKING:
    from . import research

_STYLE_RULES = {
    "concise": (
        "使用简洁数学风。采用标准数学分析行文（如由于、故、不妨设、从而、证毕），省去打断推导的闲聊。"
        "所有数学表达式用 LaTeX，行内用 $...$，独立公式用 $$...$$。"
    ),
    "detailed": (
        "使用贴心详解风。先直接回应用户的判断题或核对请求，再把本轮用到的核心原理、定理和前提集中讲清并标为 [1]、[2] 等。"
        "逐步推导时只用 [1]、[2] 等回指这些原理，不在步骤中重讲定理。"
        "本风格的行文与编号规则优先于后文的默认格式。本地资料引用统一用 [L1]、[L2] 等，"
        "L 后的数字沿用本轮提供的资料编号。网页引用仍用 [W1] 等。"
    ),
    "visual": (
        "【已开启画图模式】本轮必须优先生成直观的交互画板：先用 2–3 句讲清核心模型，"
        "随后必须输出一个完整的 ```interactive-html ... ``` 交互演示代码围栏（Canvas/SVG + 滑块或按钮交互，"
        "复用宿主预设的 .card/.controls/.btn/.stage 样式与 MindNookViz 接口，代码精炼 <= 120 行），"
        "禁止只写纯文字推导而不画图。"
    ),
}


def has_explicit_draw_request(question: str) -> bool:
    return bool(re.search(r"画图|重新画图|画[一个张幅]?图|画出来|可视化|交互演示", question or ""))


def chat_rules(response_style: ResponseStyle, question: str = "") -> str:
    layers = [agent_engine.SESSION_RULES, _STYLE_RULES.get(response_style, "")]
    if response_style == "visual" or has_explicit_draw_request(question):
        from ..platform.prompts import VISUAL_GUIDANCE
        layers.append(INTERACTIVE_ANIMATION_RULE)
        layers.append(VISUAL_GUIDANCE)
        if response_style != "visual":
            layers.append(_STYLE_RULES["visual"])
    return "\n".join(filter(None, layers)) + "\n\n"


def recent_history(db: Session, session_id: str | None, user_id: str) -> list[dict]:
    if session_id is None:
        return []
    history = db.execute(select(ChatMessage.role, ChatMessage.content).where(
        ChatMessage.session_id == session_id, ChatMessage.user_id == user_id,
    ).order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).execution_options(yield_per=128))
    recent = []
    for batch in history.partitions(128):
        older = [{"role": item.role, "content": item.content} for item in reversed(batch)]
        recent = compact_history(older + recent, agent_engine.MAX_HISTORY_BYTES)
    return recent


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _sse_stage(event: dict) -> dict:
    if event["stage"] != "agent_subagent":
        return event
    status = event["status"]
    visible_status = "done" if status in {"ok", "empty"} else "error"
    return {**event, "subagent": event["subagent_id"], "status": visible_status, "graph_status": status}


def serialize_web_sources(results: list[dict], stamp: datetime) -> list[dict]:
    sources = []
    fetched_at = stamp.replace(tzinfo=timezone.utc).isoformat()
    for result in results[:5]:
        url = result.get("url")
        if not isinstance(url, str) or any(char.isspace() or ord(char) < 32 for char in url):
            continue
        try:
            parsed = urlparse(url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
                continue
            parsed.port  # 拒绝格式错误的端口。
        except ValueError:
            continue
        title, snippet = result.get("title", ""), result.get("snippet", "")
        sources.append({
            "index": len(sources) + 1,
            "title": title[:200] if isinstance(title, str) else "",
            "url": url, "domain": parsed.netloc, "fetched_at": fetched_at,
            "snippet": snippet[:500] if isinstance(snippet, str) else "",
        })
    return sources


def serialize_messages(db: Session, session: ChatSession, messages, save_key) -> list[MessageOut]:
    keys = {save_key(session.user_id, message.id, target): (message.id, target)
            for message in messages for target in ("note", "knowledge_point")}
    saved = db.scalars(select(LearningEvent.idempotency_key).where(
        LearningEvent.user_id == session.user_id, LearningEvent.idempotency_key.in_(keys),
    )).all() if keys else []
    targets = {}
    for key in saved:
        message_id, target = keys[key]
        targets.setdefault(message_id, []).append(target)
    from ..automation import message_proposal
    proposal = message_proposal(db, session)
    return [MessageOut.model_validate(message).model_copy(update={
        "micro_lesson_proposal": proposal.get(message.id),
        "saved_targets": targets.get(message.id, []),
    }) for message in messages]


_DEFAULT_SESSION_TITLES = {"新对话", "图片提问", "学习对话", "日常交流", "日常问候"}
_GENERIC_HEADING = r"考查要点|考点|题意分析|题设条件|核心思路|解题思路|关键第一步|解题步骤|完整推导|答案|最终答案|总结|小结"


def _clean_title(text: str) -> str:
    return re.sub(r"^[\W_]+|[\W_]+$", "", " ".join(text.split()))


def _fallback_session_title(question: str, answer: str) -> str:
    cleaned = _clean_title(question)
    if re.fullmatch(r"你好[呀啊哇嘛]?|您好|哈[喽啰]|嗨|在吗|早上好|晚上好|hi|hello|hey", cleaned, re.I):
        return "日常交流"
    fenced = False
    for line in answer.splitlines():
        line = line.strip()
        if line.startswith(("```", "~~~")):
            fenced = not fenced
        heading = re.fullmatch(r"#{1,6}\s+(.+?)\s*#*|\*\*(.+?)\*\*", line)
        if not fenced and heading:
            title = _clean_title(heading.group(1) or heading.group(2))
            title = re.sub(rf"^(?:{_GENERIC_HEADING})\s*[:：]\s*", "", title)
            if title and not re.fullmatch(_GENERIC_HEADING, title) and title not in _DEFAULT_SESSION_TITLES:
                return title[:24]
    return cleaned[:20] if cleaned else "学习对话"


def generate_session_title(
    question: str, answer: str, llm, *, fallback, clean_title, fake_llm_type: type[FakeLLM], logger,
) -> str:
    titular = getattr(llm, "chat_once", None)
    if callable(titular) and not isinstance(llm, fake_llm_type):
        try:
            raw = titular([
                {"role": "system", "content": "根据首轮问题和回答概括主题，仅输出 6–14 字中文标题，不要引号或标点。"},
                {"role": "user", "content": json.dumps({"question": question, "answer": answer[:450]}, ensure_ascii=False)},
            ], temperature=0.2, max_tokens=32, timeout=8)
            title = clean_title(raw) if isinstance(raw, str) and len(raw.strip().splitlines()) == 1 else ""
            if (4 <= len(title) <= 18 and re.search(r"[\u4e00-\u9fff]", title)
                    and re.fullmatch(r"[\w +＋·、-]+", title)):
                return title
        except Exception:
            logger.debug("会话标题生成失败，使用本地标题", exc_info=True)
    return fallback(question, answer)


def wisdom_payload(route: WisdomRouteResult, action: str, reason_code: str, micro_check=None) -> dict:
    return {
        "action": action,
        "reason_code": reason_code,
        "stage": route.stage,
        "subject_id": route.subject_id,
        "matched_document_ids": route.matched_document_ids,
        "degraded": route.degraded,
        "degraded_reason": route.degraded_reason,
        "micro_check": micro_check.model_dump(mode="json") if micro_check is not None else None,
        "diagnosis": route.diagnosis,
    }


def prepare_prompt_messages(
    db: Session, session: ChatSession, mode_used: str, hits, w_route: WisdomRouteResult, sources, prompt_context, prompts,
    response_style: ResponseStyle = "auto", question: str = "",
) -> list[dict]:
    from .chat_context import assemble_system
    system = assemble_system(prompts, mode_used, hits, w_route, response_style, question,
                             lambda: prompt_context(db), bool(sources))
    messages = [{"role": "system", "content": system}]
    messages.extend(recent_history(db, session.id, session.user_id))
    if sources:
        # 网页只进入低信任的数据消息，不能成为 system 指令，也不携带工具配置。
        messages.append({"role": "user", "content": prompts.web_context(sources)})
    return messages


class CitationFilter:
    """校验引用，保留详解风格中的定理编号，并处理跨增量编号。"""

    PATTERN = re.compile(r"\[([LW]?)(\d+)\]")
    MAX_TAIL = 24

    def __init__(self, local: set[int], web: set[int] | None, response_style: ResponseStyle = "auto"):
        self.local = local
        self.web = web
        self.detailed = response_style == "detailed"
        self.buffer = ""

    def filter(self, text: str) -> str:
        def replace(match):
            prefix, index = match.groups()
            if prefix == "W":
                return match.group() if self.web is None or int(index) in self.web else ""
            if not prefix and self.detailed:
                return match.group()
            return match.group() if int(index) in self.local else ""

        return self.PATTERN.sub(replace, text)

    def feed(self, chunk: str) -> str:
        self.buffer += chunk
        safe = len(self.buffer)
        position = self.buffer.rfind("[")
        if position >= 0 and "]" not in self.buffer[position:] and len(self.buffer) - position <= self.MAX_TAIL:
            safe = position
        out = self.filter(self.buffer[:safe])
        self.buffer = self.buffer[safe:]
        return out

    def flush(self) -> str:
        out = self.filter(self.buffer)
        self.buffer = ""
        return out


def strip_invalid_citations(content: str, available: dict, sources: list[dict], web_search: str,
                            response_style: ResponseStyle = "auto") -> str:
    web = {source["index"] for source in sources} if web_search != "off" else set()
    return CitationFilter(set(available), web, response_style).filter(content)


def turn_digest(body: ChatMessageCreate | ChatStreamCreate) -> str | None:
    if not body.client_turn_id:
        return None
    # Both transports can submit the same turn. Hash each attachment separately to bound allocations.
    data = body.model_dump(mode="json", exclude={"images", "web_search", "session_id"})
    data["images"] = [hashlib.sha256(image.encode()).hexdigest() for image in body.images]
    data["web_enabled"] = body.web_search != "off"
    for key, default in (("skill", None), ("skill_args", None), ("thinking_depth", "auto")):
        if data.get(key) == default:
            data.pop(key, None)
    if not data.get("exclude_document_ids"):
        data.pop("exclude_document_ids", None)
    data["explicit_scope"] = "document_ids" in body.model_fields_set
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def saved_turn(db: Session, session: ChatSession, turn_id: str | None, digest: str | None):
    if not turn_id:
        return None
    rows = db.scalars(select(ChatMessage).where(
        ChatMessage.session_id == session.id, ChatMessage.user_id == session.user_id,
        ChatMessage.client_turn_id == turn_id,
    )).all()
    if not rows:
        return None
    pair = {row.role: row for row in rows}
    if set(pair) != {"user", "assistant"} or pair["user"].turn_digest != digest:
        raise HTTPException(409, "本轮消息与已保存的记录不一致，请刷新对话。")
    return pair["user"], pair["assistant"]


def replay_events(user: ChatMessage, assistant: ChatMessage, title: str):
    turn = {"client_turn_id": user.client_turn_id}
    yield _sse("delta", {**turn, "text": assistant.content})
    yield _sse("citations", {**turn, "citations": assistant.citations, "web_citations": assistant.web_citations})
    for name, items in (("drills", assistant.agent_drills_json), ("actions", assistant.agent_actions_json)):
        if items:
            yield _sse(name, {**turn, "message_id": assistant.id,
                              "items": items.get("items", []) if isinstance(items, dict) else items})
    yield _sse("done", {**turn, "message_id": assistant.id, "user_message_id": user.id, "session_title": title, "retrieval_snapshot": assistant.retrieval_snapshot})


def stream_events(
    bind, plan: research.Plan, question: str, active_ctx, user_id: str, *,
    emit, guard_output, owned, update_title, bind_artifacts, clock, logger, turn_id=None, digest=None, message_id=None,
) -> Generator[str, None, None]:
    from . import research
    from ..materials.retrieval_router import mark_cited

    session_id = plan.session_id
    if turn_id:
        output = emit

        def emit(event, data):
            return output(event, {**data, "client_turn_id": turn_id})

    # FastAPI releases the request's session before streaming begins.
    with Session(bind, expire_on_commit=False) as stream_db:
        try:
            with closing(research.run(stream_db, plan)) as stages:
                for stage in stages:
                    guard_output(stream_db)
                    yield emit("stage", stage)
            if plan.wisdom_event is not None:
                guard_output(stream_db)
                yield emit("wisdom", plan.wisdom_event)
            with closing(research.prepare_agent(stream_db, plan, user_id=user_id, stream=True)) as stages:
                for stage in stages:
                    guard_output(stream_db)
                    if stage["stage"] == "confirmation_required":
                        yield emit("confirmation_required", stage)
                    else:
                        yield emit("stage", _sse_stage(stage))
            parts = []
            guard_output(stream_db)
            with closing(research.stream_answer(plan)) as answer:
                for delta in answer:
                    guard_output(stream_db)
                    parts.append(delta)
                    yield emit("delta", {"text": delta})
            content = "".join(parts)
            if not content.strip():
                raise LLMError("模型返回了空内容，请重试")
            citations, web_citations = research.citations(plan, content)
            guard_output(stream_db)
            yield emit("citations", {"citations": citations, "web_citations": web_citations})
            plan.usage_today = research.usage_today(stream_db)
            metadata = research.meta(plan)
            tool_trace = list(plan.agent.tool_trace) if plan.agent else []
            metadata["retrieval_snapshot"] = mark_cited(plan.retrieval_snapshot, citations)
            metadata["tool_trace"] = tool_trace
            guard_output(stream_db)
            yield emit("meta", metadata)
            session = owned(stream_db, ChatSession, session_id)
            update_title(stream_db, session, question, content,
                         None if plan.agent and (plan.agent.verify_first or plan.agent.degraded_reason in {"deadline", "model_unavailable"}) else plan.llm)
            research.guard_chat_persist(stream_db)
            if plan.images and plan.wisdom_route and plan.wisdom_route.scope_kind == "empty":
                plan.staged_images = chat_images.stage_chat_images(plan.images, user_id=user_id)
            user = ChatMessage(
                session_id=session_id,
                role="user",
                content=question,
                images_json=chat_images.image_urls(plan.staged_images),
                page_context_json=active_ctx.model_dump(mode="json") if active_ctx else None,
            )
            assistant = ChatMessage(
                id=message_id, session_id=session_id, role="assistant", content=content,
                citations=citations, web_citations=web_citations,
                retrieval_snapshot=mark_cited(plan.retrieval_snapshot, citations), tool_trace=tool_trace,
                web_search_used=bool(plan.sources), web_search_query=plan.search_query,
                web_search_local_coverage=round(plan.coverage_score, 4),
                # SSE meta 提供细分原因，消息历史使用既有响应枚举。
                web_search_skipped_reason="off" if plan.skip_reason == "not_needed" else plan.skip_reason,
            )
            user.client_turn_id = assistant.client_turn_id = turn_id
            user.turn_digest = digest
            if plan.wisdom_route:
                from ..wisdom.wisdom_spine import log_action
                log_action(stream_db,session,plan.wisdom_route)
            stream_db.add_all([user, assistant])
            attach_proposal(stream_db, session, user, assistant)
            drills, actions = bind_artifacts(stream_db, session.user_id, assistant, plan)
            session.updated_at = clock()
            stream_db.commit()
            if plan.agent is None:
                route = plan.wisdom_route
                decision = route.decision if route and route.wisdom_active else None
                if not agent_engine.restrict_reveal(decision):
                    consolidate_turn_memory(sessionmaker(bind=bind), user_id, question, route.subject_id if route else None)
            if drills:
                yield emit("drills", {"message_id": assistant.id, "items": drills})
            if actions:
                yield emit("actions", {"message_id": assistant.id, "items": actions})
            yield emit("done", {"micro_lesson_proposal": getattr(assistant, "micro_lesson_proposal", None), "message_id": assistant.id, "user_message_id": user.id, "session_title": session.title, "retrieval_snapshot": assistant.retrieval_snapshot})
        except Exception as exc:
            stream_db.rollback()
            logger.exception("研究助理流式回答失败")
            detail = str(exc) if isinstance(exc, LLMError) and str(exc) else "研究助理处理失败，请稍后重试"
            if isinstance(exc, HTTPException) and exc.status_code == 413:
                detail = exc.detail
            yield emit("error", {"detail": detail})
        finally:
            stream_db.rollback()


def document_scope(
    body: ChatMessageCreate | ChatStreamCreate, session: ChatSession, db: Session,
) -> tuple[list[str] | None, list[str] | None]:
    if session.scope_mode == "off":
        return None, []
    explicit = "document_ids" in body.model_fields_set
    ids = body.document_ids if explicit else session.document_ids
    if session.scope_mode == "library" and not explicit:
        ids = []
    if not ids and session.scope_mode in {"pinned", "selected"}:
        return None, []
    if session.scope_mode in {"pinned", "selected"}:
        ids = [i for i in ids if i in session.document_ids]
        if not ids:
            return None, []
    excluded = set(session.excluded_ids or []) | set(map(str, body.exclude_document_ids))
    if session.subject_id or excluded:
        query = select(Document.id).where(Document.user_id == session.user_id,
            Document.status == "ready", Document.superseded_by.is_(None),
            Document.id.not_in(excluded))
        if session.subject_id:
            query = query.where(Document.subject_id == session.subject_id)
        ids = list(db.scalars(query.where(Document.id.in_(ids)) if ids else query))
        return ids or None, ids
    return ids, ids if explicit else None


def change_sessions(db, uid, action, ids):
    stmt = update(ChatSession).where(ChatSession.user_id == uid)
    if ids is None:
        stmt = stmt.where(~select(ChatMessage.id).where(ChatMessage.session_id == ChatSession.id).exists())
    else:
        stmt = stmt.where(ChatSession.id.in_(list(map(str, ids))))
    if action == "restore":
        stmt = stmt.where(ChatSession.deleted_at.is_not(None) | ChatSession.archived_at.is_not(None))
        stmt = stmt.values(deleted_at=None, archived_at=None)
    else:
        stmt = stmt.where(ChatSession.deleted_at.is_(None))
        if action == "archive":
            stmt = stmt.where(ChatSession.archived_at.is_(None)).values(archived_at=now())
        else:
            stmt = stmt.values(deleted_at=now())
    changed = list(db.scalars(stmt.returning(ChatSession.id)))
    db.commit()
    return changed


def patch_scope(db, session, body):
    from ..materials.documents import owned, validate_documents

    fields = body.model_fields_set
    for name in ("document_ids", "excluded_ids"):
        if name in fields:
            ids = list(dict.fromkeys(map(str, getattr(body, name))))
            validate_documents(db, ids)
            setattr(session, name, ids)
    if "subject_id" in fields:
        session.subject_id = None if body.subject_id is None else owned(db, Subject, str(body.subject_id)).id
    if "scope_mode" in fields:
        session.scope_mode = body.scope_mode
    elif "document_ids" in fields:
        session.scope_mode = "pinned" if session.document_ids else "off"
    if session.scope_mode in {"off", "library"}:
        session.document_ids = []
    session.updated_at = now()
    db.commit()


def attach_proposal(db, session, user, assistant):
    from ..automation import observe
    db.flush()
    proposal = observe(db, session, user)
    if proposal:
        assistant.micro_lesson_proposal = dict(id=proposal.id, title=proposal.title, kind=proposal.kind, total_minutes=15)


def chat_out(user: ChatMessage, assistant: ChatMessage, mode_used: str, wisdom: dict | None, web_status: dict) -> ChatOut:
    return ChatOut(
        micro_lesson_proposal=getattr(assistant, "micro_lesson_proposal", None),
        retrieval_snapshot=assistant.retrieval_snapshot,
        user_message=MessageOut.model_validate(user),
        assistant_message=MessageOut.model_validate(assistant),
        mode_used=mode_used,
        wisdom=wisdom,
        **web_status,
    )


# The server turn ID is the eventual assistant message ID. Client IDs are
# session-scoped idempotency keys and cannot uniquely identify a stream.
_turns = {}
_turn_lock = Lock()


class TurnBuffer:
    def __init__(self, key, session_id):
        self.key = key
        self.session_id = session_id
        self.events = deque(maxlen=256)
        self.text = []
        self.last_delta = 0
        self.seq = 0
        self.persisted = False
        self.closed = False
        self.condition = Condition()

    def publish(self, frame):
        name, data = frame.strip().split("\ndata: ", 1)
        event = name.removeprefix("event: ")
        payload = json.loads(data)
        with self.condition:
            self.seq += 1
            if event == "done":
                self.persisted = True
            if event == "delta":
                self.last_delta = self.seq
                self.text.append(payload["text"])
            payload.update(turn_id=self.key[1], seq=self.seq)
            self.events.append((self.seq, _sse(event, payload)))
            self.condition.notify_all()

    def produce(self, frames):
        try:
            for frame in frames:
                self.publish(frame)
        except Exception:
            self.publish(_sse("error", {"detail": "Stream interrupted"}))
        finally:
            with self.condition:
                self.closed = True
                self.condition.notify_all()
            timer = Timer(180, self.expire)
            timer.daemon = True
            timer.start()

    def expire(self):
        with _turn_lock:
            if _turns.get(self.key) is self:
                del _turns[self.key]

    def batch(self, after):
        with self.condition:
            self.condition.wait_for(lambda: self.seq > after or self.closed, timeout=10)
            if self.events and after < self.events[0][0] - 1:
                cursor = max(self.last_delta, self.events[0][0] - 1)
                snapshot = _sse("snapshot", dict(turn_id=self.key[1], seq=cursor,
                                                 text="".join(self.text), done=False))
                return [(cursor, snapshot), *((n, e) for n, e in self.events if n > cursor)], self.closed
            return [(n, e) for n, e in self.events if n > after], self.closed

    async def read(self, after):
        while True:
            batch, closed = await anyio.to_thread.run_sync(self.batch, after, abandon_on_cancel=True)
            for after, frame in batch:
                yield frame
            if closed:
                return
            if not batch:
                yield ": keep-alive\n\n"


def start_turn(user, session_id, message_id, context, frames):
    key = user, message_id
    with _turn_lock:
        if len(_turns) >= 128:
            victim = next((k for k, v in _turns.items() if v.closed), None)
            if victim is None:
                raise HTTPException(503, "Too many active turns")
            del _turns[victim]
        turn = TurnBuffer(key, session_id)
        _turns[key] = turn
    Thread(target=context.run, args=(turn.produce, frames), daemon=True).start()
    return turn.read(0)


def resume_turn(db, user, turn_id, after):
    with _turn_lock:
        turn = _turns.get((user, turn_id))
    message = db.scalar(select(ChatMessage).where(
        ChatMessage.id == turn_id, ChatMessage.user_id == user, ChatMessage.role == "assistant"))
    session_id = turn.session_id if turn else message.session_id if message else None
    if not db.scalar(select(ChatSession.id).where(ChatSession.id == session_id, ChatSession.user_id == user,
                                              ChatSession.deleted_at.is_(None))):
        raise HTTPException(404, "Turn unavailable")
    if turn and (not turn.persisted or message):
        return turn.read(after)
    if not message:
        raise HTTPException(404, "Turn unavailable")
    return iter([_sse("snapshot", dict(turn_id=turn_id, seq=after + 1, message_id=message.id,
                                        text=message.content, done=True))])
