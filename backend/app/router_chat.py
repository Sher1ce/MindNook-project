import hashlib
import json
import logging
import re
from contextlib import closing
from datetime import timezone
from urllib.parse import urlparse

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .llm import LLMError, get_llm
from .models import ChatMessage, ChatSession, LearningEvent, now
from .schemas import ChatOut, MessageOut, OK, SessionIn, SessionOut, TitleIn
from .schemas.agent_actions import (
    ChatMessageCreate, ChatStreamCreate, DraftOut, DrillGrade, DrillSubmit, SaveDraft,
)
from .services import agent_actions, chat_images, prompts, research, websearch, wisdom_router
from .services.coverage import coverage
from .services.chat_context import prepend_context, resolve_context
from .services.documents import owned, validate_documents
from .services.exam_guard import guard_output
from .services.llm import resolve_plan_temperature
from .services.retrieval import retrieve
from .services.profile import prompt_context
from .services.chat_save import (
    ChatSaveIn, ChatSaveOut, ChatSavePreviewIn, ChatSavePreviewOut, preview_save, save_key, save_message,
)
from .services.wisdom_micro_checks import issue_micro_check
from .services.wisdom_observations import record_urgent_diagnostic_memory

router = APIRouter(prefix="/chat", tags=["对话"])
logger = logging.getLogger(__name__)


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def web_sources(results: list[dict]) -> list[dict]:
    sources = []
    fetched_at = now().replace(tzinfo=timezone.utc).isoformat()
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


def session_out(db: Session, session: ChatSession):
    count = db.scalar(select(func.count()).select_from(ChatMessage).where(
        ChatMessage.session_id == session.id
    ))
    return SessionOut(
        **{key: getattr(session, key) for key in SessionOut.model_fields if key != "message_count"},
        message_count=count,
    )


@router.get("/images/{image_id}", response_class=FileResponse, dependencies=[Depends(get_db)])
def get_chat_image(image_id: str):
    try:
        path = chat_images.resolve_image_file(image_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(path, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/sessions", response_model=SessionOut)
def create_session(body: SessionIn, db: Session = Depends(get_db)):
    validate_documents(db, body.document_ids)
    session = ChatSession(title=body.title or "新对话", document_ids=body.document_ids)
    db.add(session)
    db.commit()
    return session_out(db, session)


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(db: Session = Depends(get_db)):
    sessions = db.scalars(select(ChatSession).where(
        ChatSession.user_id == get_settings().default_user_id
    ).order_by(ChatSession.updated_at.desc()))
    return [session_out(db, session) for session in sessions]


@router.get("/sessions/{session_id}", response_model=SessionOut)
def get_session(session_id: str, db: Session = Depends(get_db)):
    return session_out(db, owned(db, ChatSession, session_id))


@router.get("/sessions/{session_id}/messages", response_model=list[MessageOut])
def list_messages(session_id: str, db: Session = Depends(get_db)):
    session = owned(db, ChatSession, session_id)
    messages = db.scalars(select(ChatMessage).where(
        ChatMessage.session_id == session_id, ChatMessage.user_id == session.user_id,
    ).order_by(ChatMessage.created_at)).all()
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


@router.post("/sessions/{session_id}/messages/{message_id}/save", response_model=ChatSaveOut)
def save_chat_message(session_id: str, message_id: str, body: ChatSaveIn,
                      db: Session = Depends(get_db)):
    return save_message(db, session_id, message_id, body)


@router.post("/sessions/{session_id}/messages/{message_id}/save/preview", response_model=ChatSavePreviewOut)
def preview_chat_save(session_id: str, message_id: str, body: ChatSavePreviewIn,
                      db: Session = Depends(get_db)):
    preview = preview_save(db, session_id, message_id, body)
    guard_output(db)
    return preview


def _auto_session_title(text: str) -> str:
    """根据首轮提问生成简洁会话标题，零额外模型延迟。"""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    cleaned = re.sub(
        r"^(?:你好[呀啊吗嘛]?|您好|请问|我现在(?:在|学习到了|学到了|正在学)?|请?帮我(?:讲解|分析|看看|解答)?)[，,：:\s]*",
        "",
        cleaned,
    ).strip()
    if not cleaned:
        return "图片提问"
    if len(cleaned) <= 20:
        return cleaned.rstrip("，,。？?！!：:") or cleaned
    return cleaned[:20].rstrip("，,。？?！!：:") + "…"


@router.post("/sessions/{session_id}/messages", response_model=ChatOut)
def send_message(session_id: str, body: ChatMessageCreate, db: Session = Depends(get_db)):
    session = owned(db, ChatSession, session_id)
    active_ctx = body.context or body.page_context
    context_block, _ = resolve_context(db, active_ctx)
    # 显式传入空数组表示全库；省略该字段时继承会话范围。
    identifiers = body.document_ids if "document_ids" in body.model_fields_set else session.document_ids
    validate_documents(db, identifiers)
    mode_used = research.resolve_mode(body.mode, identifiers)
    w_route = wisdom_router.route_wisdom(
        db,
        session.user_id,
        body.content,
        session_id=session_id,
        explicit_doc_ids=body.document_ids if "document_ids" in body.model_fields_set else None,
        session_doc_ids=session.document_ids,
        page_context=context_block,
    )
    wisdom_payload = None
    if w_route.wisdom_active and w_route.scope_kind == "empty":
        research.guard_chat_persist(db)
        content = w_route.degraded_reply
        citations = []
        web_citations = []
        skipped_reason = "scope_empty" if body.web_search == "fallback" else "off"
        web_status = dict(
            web_search_used=False, web_search_query=None,
            web_search_skipped_reason=skipped_reason,
            web_search_local_coverage=0.0,
        )
        wisdom_payload = {
            "action": w_route.decision.action,
            "reason_code": w_route.decision.reason_code,
            "stage": w_route.stage,
            "subject_id": w_route.subject_id,
            "matched_document_ids": w_route.matched_document_ids,
            "degraded": w_route.degraded,
            "degraded_reason": w_route.degraded_reason,
            "micro_check": None,
            "diagnosis": w_route.diagnosis,
        }
        staged_images = chat_images.stage_chat_images(body.images)
        user = ChatMessage(session_id=session_id, role="user", content=body.content,
                           images_json=chat_images.image_urls(staged_images))
        assistant = ChatMessage(session_id=session_id, role="assistant", content=content,
                                citations=citations, web_citations=web_citations, **web_status)
        db.add_all([user, assistant])
        session.updated_at = now()
        db.commit()
        return ChatOut(
            user_message=MessageOut.model_validate(user),
            assistant_message=MessageOut.model_validate(assistant),
            mode_used=mode_used,
            wisdom=wisdom_payload,
            **web_status,
        )

    llm = get_llm()
    if w_route.wisdom_active:
        hits = w_route.hits
        mc_public = None
        eff_action = w_route.decision.action
        eff_reason = w_route.decision.reason_code
        if w_route.decision.action == "DIAGNOSE_STEP":
            mc_public = issue_micro_check(
                db,
                session.user_id,
                session_id=session_id,
                subject_id=w_route.subject_id,
                wisdom_node_id=w_route.target_node_id,
                sub_skill_id=w_route.target_subskill_id,
                knowledge_point_id=w_route.target_point_id,
                prompt_hint=body.content,
                allow_none=True,
            )
            if mc_public is not None:
                q_hash = hashlib.sha256(body.content.encode("utf-8")).hexdigest()[:16]
                record_urgent_diagnostic_memory(
                    db,
                    session.user_id,
                    subject_id=w_route.subject_id,
                    wisdom_node_id=w_route.target_node_id,
                    sub_skill_id=w_route.target_subskill_id,
                    knowledge_point_id=w_route.target_point_id,
                    title=f"诊断急诊：{w_route.target_topic}"[:200],
                    summary=f"diag_session:{session_id}",
                    origin_key=f"diag:{session_id}:{q_hash}",
                )
            else:
                eff_action = "DIRECT_EXPLAIN"
                eff_reason = "no_valid_probe_degraded"
        wisdom_payload = {
            "action": eff_action,
            "reason_code": eff_reason,
            "stage": w_route.stage,
            "subject_id": w_route.subject_id,
            "matched_document_ids": w_route.matched_document_ids,
            "degraded": w_route.degraded,
            "degraded_reason": w_route.degraded_reason,
            "micro_check": mc_public.model_dump(mode="json") if mc_public is not None else None,
            "diagnosis": w_route.diagnosis,
        }
    else:
        hits = retrieve(db, body.content, identifiers)
    settings = get_settings()
    local_coverage = coverage(body.content, [hit.chunk.text for hit in hits])
    local_ok = bool(hits) and local_coverage >= settings.chat_web_coverage_threshold
    sources = []
    web_query = None
    skipped_reason = "off"
    if body.web_search == "fallback" and not research.suppress_web_for_wisdom(w_route):
        skipped_reason = "hit_local" if local_ok else "no_config"
        if not local_ok and settings.tavily_api_key.strip():
            web_query = body.content
            try:
                sources = web_sources(websearch.search_for_chat(body.content, 5, 8.0))
                skipped_reason = None if sources else "no_results"
            except websearch.WebSearchError as exc:
                skipped_reason = "timeout" if exc.timed_out else "error"
    web_citations = [{key: value for key, value in source.items() if key != "snippet"} for source in sources]
    history = db.scalars(select(ChatMessage).where(
        ChatMessage.session_id == session_id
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
    staged_images = chat_images.stage_chat_images(list(body.images or []))
    user_text = prepend_context(body.content or "请帮我分析图片里的内容", context_block)
    messages.append({"role": "user", "content": chat_images.build_multimodal_user_content(user_text, staged_images)})
    plan = research.Plan(
        session_id=session_id, question=body.content or "请帮我分析图片里的内容", document_ids=identifiers,
        mode=mode_used, web_search=body.web_search, hits=hits, sources=sources, llm=llm, messages=messages,
        wisdom_route=w_route, explicit_doc_ids=body.document_ids if "document_ids" in body.model_fields_set else None,
        images=list(body.images or []), staged_images=staged_images,
    )
    for _ in research.prepare_agent(db, plan, user_id=session.user_id, stream=False, direct_short_questions=True):
        pass
    agent = plan.agent
    if wisdom_payload is not None and agent and agent.degraded_reason:
        wisdom_payload.update(degraded=True, agent_degraded_reason=agent.degraded_reason)
    guard_output(db)
    chunks = agent.chunks if agent and agent.chunks else chat_images.stream_or_ocr_fallback(
        llm, messages, user_text, staged_images, temperature=resolve_plan_temperature(plan), stream=False,
    )
    content = "".join(chunks)
    guard_output(db)
    available = research.local_citation_map(plan)
    # 同时移除无效正文编号，使正文引用与返回的引用列表一致。
    content = re.sub(r"\[(\d+)\]", lambda match: match.group() if int(match[1]) in available else "", content)
    if body.web_search == "fallback":
        available_web = {source["index"] for source in sources}
        content = re.sub(r"\[W(\d+)\]", lambda match: match.group() if int(match[1]) in available_web else "", content)
    citations = research.cited_local(available, content)
    user = ChatMessage(
        session_id=session_id,
        role="user",
        content=body.content,
        images_json=chat_images.image_urls(staged_images),
        page_context_json=active_ctx.model_dump(mode="json") if active_ctx else None,
    )
    web_status = dict(
        web_search_used=bool(sources), web_search_query=web_query,
        web_search_skipped_reason=skipped_reason,
        web_search_local_coverage=round(local_coverage, 4),
    )
    assistant = ChatMessage(session_id=session_id, role="assistant", content=content,
                            citations=citations, web_citations=web_citations, **web_status)
    research.guard_chat_persist(db)
    db.add_all([user, assistant])
    db.flush()
    if agent and (agent.drills or agent.actions):
        agent_actions.bind_message_artifacts(
            db, session.user_id, assistant, list(agent.drills), list(agent.actions),
        )
    if session.title == "新对话" and body.content.strip():
        session.title = _auto_session_title(body.content)
    session.updated_at = now()
    db.commit()
    return ChatOut(
        user_message=MessageOut.model_validate(user),
        assistant_message=MessageOut.model_validate(assistant),
        mode_used=mode_used,
        wisdom=wisdom_payload,
        **web_status,
    )


@router.post("/sessions/{session_id}/messages/stream")
def stream_message(session_id: str, body: ChatStreamCreate, request: Request, db: Session = Depends(get_db)):
    """研究助理流式回答：stage/delta/citations/drills/actions/meta/done/error 事件。"""
    session = owned(db, ChatSession, session_id)
    active_ctx = body.context or body.page_context
    context_block, context_used = resolve_context(db, active_ctx)
    # 显式传入空数组表示全库；省略该字段时继承会话范围（与非流式接口一致）。
    identifiers = body.document_ids if "document_ids" in body.model_fields_set else session.document_ids
    validate_documents(db, identifiers)
    plan = research.Plan(
        session_id=session_id, question=body.content or "请帮我分析图片里的内容", document_ids=identifiers,
        web_search=body.web_search,
        mode=research.resolve_mode(body.mode, identifiers),
        page_context=context_block, context_used=context_used,
        explicit_doc_ids=body.document_ids if "document_ids" in body.model_fields_set else None,
        session_doc_ids=session.document_ids,
        images=list(body.images or []),
    )

    bind = db.get_bind()
    user_id = session.user_id

    def generate(stream_db):
        try:
            with closing(research.run(stream_db, plan)) as stages:
                for stage in stages:
                    guard_output(stream_db)
                    yield _sse("stage", stage)
            if plan.wisdom_event is not None:
                guard_output(stream_db)
                yield _sse("wisdom", plan.wisdom_event)
            with closing(research.prepare_agent(stream_db, plan, user_id=user_id, stream=True)) as stages:
                for stage in stages:
                    guard_output(stream_db)
                    yield _sse("stage", stage)
            parts = []
            guard_output(stream_db)
            with closing(research.stream_answer(plan)) as answer:
                for delta in answer:
                    guard_output(stream_db)
                    parts.append(delta)
                    yield _sse("delta", {"text": delta})
            content = "".join(parts)
            if not content.strip():
                raise LLMError("模型返回了空内容，请重试")
            citations, web_citations = research.citations(plan, content)
            guard_output(stream_db)
            yield _sse("citations", {"citations": citations, "web_citations": web_citations})
            plan.usage_today = research.usage_today(stream_db)
            metadata = research.meta(plan)
            guard_output(stream_db)
            yield _sse("meta", metadata)
            session = owned(stream_db, ChatSession, session_id)
            research.guard_chat_persist(stream_db)
            if plan.images and plan.wisdom_route and plan.wisdom_route.scope_kind == "empty":
                plan.staged_images = chat_images.stage_chat_images(plan.images)
            user = ChatMessage(
                session_id=session_id,
                role="user",
                content=body.content,
                images_json=chat_images.image_urls(plan.staged_images),
                page_context_json=active_ctx.model_dump(mode="json") if active_ctx else None,
            )
            assistant = ChatMessage(
                session_id=session_id, role="assistant", content=content,
                citations=citations, web_citations=web_citations,
                web_search_used=bool(plan.sources), web_search_query=plan.search_query,
                web_search_local_coverage=round(plan.coverage_score, 4),
                web_search_skipped_reason=plan.skip_reason,
            )
            stream_db.add_all([user, assistant])
            stream_db.flush()
            if plan.agent and (plan.agent.drills or plan.agent.actions):
                agent_actions.bind_message_artifacts(
                    stream_db, session.user_id, assistant,
                    list(plan.agent.drills), list(plan.agent.actions),
                )
            if session.title == "新对话" and body.content.strip():
                session.title = _auto_session_title(body.content)
            session.updated_at = now()
            stream_db.commit()
            if plan.agent and plan.agent.drills:
                yield _sse("drills", {"message_id": assistant.id, "items": list(plan.agent.drills)})
            if plan.agent and plan.agent.actions:
                yield _sse("actions", {"message_id": assistant.id, "items": list(plan.agent.actions)})
            yield _sse("done", {"message_id": assistant.id})
        except Exception as exc:
            stream_db.rollback()
            logger.exception("研究助理流式回答失败")
            detail = str(exc) if isinstance(exc, LLMError) and str(exc) else "研究助理处理失败，请稍后重试"
            yield _sse("error", {"detail": detail})
        finally:
            stream_db.rollback()

    def events():
        # FastAPI 依赖会在开始发送流之前退出，流必须持有自己的数据库会话。
        with Session(bind, expire_on_commit=False) as stream_db:
            yield from generate(stream_db)

    async def connected_events():
        iterator = events()
        end = object()
        try:
            while not await request.is_disconnected():
                event = await anyio.to_thread.run_sync(next, iterator, end)
                await anyio.lowlevel.checkpoint()
                if event is end or await request.is_disconnected():
                    break
                yield event
        finally:
            # 等待当前同步步骤退出后再关闭，避免跨线程关闭正在运行的生成器。
            with anyio.CancelScope(shield=True):
                await anyio.to_thread.run_sync(iterator.close)

    return StreamingResponse(
        connected_events(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/sessions/drills/{drill_id}/submit", response_model=DrillGrade)
def submit_in_chat_drill(drill_id: str, body: DrillSubmit, db: Session = Depends(get_db)):
    return agent_actions.submit_drill_grade(
        db,
        get_settings().default_user_id,
        drill_id,
        body.model_dump(),
    )


@router.post("/sessions/drafts/save", response_model=DraftOut)
def save_in_chat_draft(body: SaveDraft, db: Session = Depends(get_db)):
    out = agent_actions.save_note_or_card_draft(
        db,
        get_settings().default_user_id,
        body,
        message_id=body.message_id,
    )
    return DraftOut.model_validate(out.data)


@router.patch("/sessions/{session_id}", response_model=SessionOut)
def patch_session(session_id: str, body: TitleIn, db: Session = Depends(get_db)):
    session = owned(db, ChatSession, session_id)
    session.title = body.title
    session.updated_at = now()
    db.commit()
    return session_out(db, session)


@router.delete("/sessions/{session_id}", response_model=OK)
def delete_session(session_id: str, db: Session = Depends(get_db)):
    db.delete(owned(db, ChatSession, session_id))
    db.commit()
    return OK()
