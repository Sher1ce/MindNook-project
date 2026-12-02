"""Shared request preparation, serialization and streaming for chat endpoints."""
from collections.abc import AsyncIterator, Generator
from contextlib import closing
from contextvars import Context
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

import anyio
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...llm import FakeLLM, LLMError
from ...models import ChatMessage, ChatSession, LearningEvent
from ...schemas import ChatOut, MessageOut
from ...schemas.agent_actions import ChatMessageCreate, ChatStreamCreate
from . import chat_images, research
from ..wisdom.wisdom_router import WisdomRouteResult


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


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
    return [MessageOut.model_validate(message).model_copy(update={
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
) -> list[dict]:
    session_id = session.id
    history = db.scalars(select(ChatMessage).where(
        ChatMessage.session_id == session_id, ChatMessage.user_id == session.user_id,
    ).order_by(ChatMessage.created_at.desc()).limit(20)).all()
    if w_route.wisdom_active:
        sys_msg = prompts.wisdom_chat_system(
            mode_used,
            hits,
            w_route.brief.text,
            f"action={w_route.decision.action} ({w_route.decision.reason_code})",
        )
    else:
        sys_msg = prompts.chat_system(mode_used, hits) + prompt_context(db)
    messages = [{"role": "system", "content": sys_msg}]
    if sources:
        messages[0]["content"] += "\n" + prompts.chat_web_suffix(mode_used)
    messages.extend({"role": item.role, "content": item.content} for item in reversed(history))
    if sources:
        # 网页只进入低信任的数据消息，不能成为 system 指令，也不携带工具配置。
        messages.append({"role": "user", "content": prompts.web_context(sources)})
    return messages


def strip_invalid_citations(content: str, available: dict, sources: list[dict], web_search: str) -> str:
    # 同时移除无效正文编号，使正文引用与返回的引用列表一致。
    content = re.sub(r"\[(\d+)\]", lambda match: match.group() if int(match[1]) in available else "", content)
    if web_search == "fallback":
        available_web = {source["index"] for source in sources}
        content = re.sub(r"\[W(\d+)\]", lambda match: match.group() if int(match[1]) in available_web else "", content)
    return content


def stream_events(
    bind, plan: research.Plan, question: str, active_ctx, user_id: str, *,
    emit, guard_output, owned, update_title, bind_artifacts, clock, logger,
) -> Generator[str, None, None]:
    session_id = plan.session_id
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
                    yield emit("stage", stage)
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
            guard_output(stream_db)
            yield emit("meta", metadata)
            session = owned(stream_db, ChatSession, session_id)
            update_title(stream_db, session, question, content, plan.llm)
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
                session_id=session_id, role="assistant", content=content,
                citations=citations, web_citations=web_citations,
                web_search_used=bool(plan.sources), web_search_query=plan.search_query,
                web_search_local_coverage=round(plan.coverage_score, 4),
                # SSE meta 提供细分原因，消息历史使用既有响应枚举。
                web_search_skipped_reason="off" if plan.skip_reason == "not_needed" else plan.skip_reason,
            )
            stream_db.add_all([user, assistant])
            stream_db.flush()
            drills, actions = bind_artifacts(stream_db, session.user_id, assistant, plan)
            session.updated_at = clock()
            stream_db.commit()
            if drills:
                yield emit("drills", {"message_id": assistant.id, "items": drills})
            if actions:
                yield emit("actions", {"message_id": assistant.id, "items": actions})
            yield emit("done", {"message_id": assistant.id, "user_message_id": user.id, "session_title": session.title})
        except Exception as exc:
            stream_db.rollback()
            logger.exception("研究助理流式回答失败")
            detail = str(exc) if isinstance(exc, LLMError) and str(exc) else "研究助理处理失败，请稍后重试"
            yield emit("error", {"detail": detail})
        finally:
            stream_db.rollback()


async def connected_events(
    request: Request, context: Context, iterator: Generator[str, None, None],
) -> AsyncIterator[str]:
    end = object()
    try:
        while not await request.is_disconnected():
            event = await anyio.to_thread.run_sync(context.run, next, iterator, end)
            await anyio.lowlevel.checkpoint()
            if event is end or await request.is_disconnected():
                break
            yield event
    finally:
        # 等待当前同步步骤退出后再关闭，避免跨线程关闭正在运行的生成器。
        with anyio.CancelScope(shield=True):
            await anyio.to_thread.run_sync(context.run, iterator.close)


def document_scope(
    body: ChatMessageCreate | ChatStreamCreate, session: ChatSession,
) -> tuple[list[str], list[str] | None]:
    # Omitted scope inherits the session; an explicit empty list requests the full library.
    if "document_ids" in body.model_fields_set:
        return body.document_ids, body.document_ids
    return session.document_ids, None


def chat_out(user: ChatMessage, assistant: ChatMessage, mode_used: str, wisdom: dict | None, web_status: dict) -> ChatOut:
    return ChatOut(
        user_message=MessageOut.model_validate(user),
        assistant_message=MessageOut.model_validate(assistant),
        mode_used=mode_used,
        wisdom=wisdom,
        **web_status,
    )
