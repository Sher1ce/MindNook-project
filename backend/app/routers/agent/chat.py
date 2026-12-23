import hashlib
import logging
from contextvars import copy_context

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import delete, func, select, tuple_, update
from sqlalchemy.orm import Session

from ...config import get_settings
from ...db import get_db
from ...llm import FakeLLM, get_llm
from ...models import ChatCardDraft, ChatDrill, ChatMessage, ChatSession, CourseSpecDraft, Subject, now
from ...schemas.content import SessionBatch, ScopePatch
from ...schemas import ChatOut, MessageOut, SessionIn, SessionOut, TitleIn
from ...schemas.agent_actions import (
    ChatMessageCreate, ChatStreamCreate, ChatTurn, StreamTurn, DraftOut, DrillGrade, DrillSubmit, SaveDraft,
)
from ...services.agent import action_store, agent_actions, chat_images, research, websearch
from ...services.platform import prompts
from ...services.wisdom import wisdom_router
from ...services.agent import chat_router_helpers as chat_helpers
from ...services.agent.chat_router_helpers import _DEFAULT_SESSION_TITLES, _clean_title, _fallback_session_title, _sse
from ...services.platform.auth_context import current_user_id
from ...services.platform.auth_service import check_and_reserve_chat_quota
from ...services.platform.user_llm_secrets import resolve_effective_llm_config
from ...services.platform.coverage import coverage
from ...services.agent.chat_context import prepend_context, resolve_context, skill_context
from ...services.materials.documents import owned, validate_documents
from ...services.teaching.exam_guard import guard_output
from ...services.agent.llm import resolve_plan_temperature
from ...services.materials.retrieval_router import route, snapshot, mark_cited
from ...services.knowledge.profile import prompt_context
from ...services.agent.chat_save import (
    ChatSaveIn, ChatSaveOut, ChatSavePreviewIn, ChatSavePreviewOut, preview_save, save_key, save_message,
)
from ...services.wisdom.wisdom_micro_checks import issue_micro_check
from ...services.wisdom.wisdom_observations import record_urgent_diagnostic_memory

router = APIRouter(prefix="/chat", tags=["对话"])
logger = logging.getLogger(__name__)


def _bind_assistant_artifacts(
    db: Session, user_id: str, assistant: ChatMessage, plan: research.Plan,
) -> tuple[list[dict], list[dict]]:
    from ...services.knowledge.memory_self_manage import periodic_fold

    periodic_fold(db, user_id, assistant.created_at)
    if run_id := getattr(plan.agent, "pending_run_id", None):
        action_store.owned(db, run_id).message_id = assistant.id
    drills = list(plan.agent.drills) if plan.agent else []
    actions = list(plan.agent.actions) if plan.agent else []
    confirm_ids = {item["target_id"] for item in actions if item.get("kind") == "confirm_course_spec"}
    if confirm_ids:
        owned_ids = set(db.scalars(select(CourseSpecDraft.id).where(
            CourseSpecDraft.id.in_(confirm_ids), CourseSpecDraft.user_id == user_id,
            CourseSpecDraft.session_id == assistant.session_id,
        )))
        actions = [item for item in actions if item.get("kind") != "confirm_course_spec"
                   or item["target_id"] in owned_ids]
    actions = actions[:3]
    followup = agent_actions.extract_followup_prompt_action(db, assistant.content, actions, plan.wisdom_route)
    if followup is not None:
        actions.append(followup)
    if drills or actions:
        agent_actions.bind_message_artifacts(db, user_id, assistant, drills, actions)
    return drills, actions


def web_sources(results: list[dict]) -> list[dict]:
    return chat_helpers.serialize_web_sources(results, now())


def _session_message_count(db: Session, session: ChatSession) -> int:
    return db.scalar(select(func.count()).select_from(ChatMessage).where(
        ChatMessage.session_id == session.id, ChatMessage.user_id == session.user_id,
    ))


def session_out(db: Session, session: ChatSession, count=None):
    return SessionOut(
        **{key: getattr(session, key) for key in SessionOut.model_fields if key not in {"message_count", "archived"}},
        archived=session.archived_at is not None,
        message_count=_session_message_count(db, session) if count is None else count,
    )


@router.get("/images/{image_id}", response_class=FileResponse, dependencies=[Depends(get_db)])
def get_chat_image(image_id: str):
    try:
        path = chat_images.resolve_image_file(image_id, user_id=current_user_id())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(path, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/sessions", response_model=SessionOut)
def create_session(body: SessionIn, db: Session = Depends(get_db)):
    if body.subject_id is not None:
        owned(db, Subject, body.subject_id)
    validate_documents(db, body.document_ids)
    session = ChatSession(title=body.title or "新对话", document_ids=body.document_ids,
                          subject_id=body.subject_id, scope_mode=body.scope_mode)
    db.add(session)
    db.commit()
    return session_out(db, session)


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(db: Session = Depends(get_db)):
    counts = select(ChatMessage.session_id, func.count().label("total")).where(
        ChatMessage.user_id == current_user_id()
    ).group_by(ChatMessage.session_id).subquery()
    rows = db.execute(select(ChatSession, func.coalesce(counts.c.total, 0)).outerjoin(
        counts, counts.c.session_id == ChatSession.id
    ).where(ChatSession.user_id == current_user_id(), ChatSession.deleted_at.is_(None))
        .order_by(ChatSession.updated_at.desc()))
    return [session_out(db, session, count) for session, count in rows]


@router.get("/sessions/{session_id}", response_model=SessionOut)
def get_session(session_id: str, db: Session = Depends(get_db)):
    return session_out(db, owned(db, ChatSession, session_id))


@router.get("/sessions/{session_id}/messages", response_model=list[MessageOut])
def list_messages(session_id: str, db: Session = Depends(get_db)):
    session = owned(db, ChatSession, session_id)
    messages = db.scalars(select(ChatMessage).where(
        ChatMessage.session_id == session_id, ChatMessage.user_id == session.user_id,
    ).order_by(ChatMessage.created_at, ChatMessage.id)).all()
    states = action_store.message_states(db, session)
    return [item.model_copy(update=states.get(item.id, {}))
            for item in chat_helpers.serialize_messages(db, session, messages, save_key)]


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


def _generate_session_title(question: str, answer: str, llm) -> str:
    return chat_helpers.generate_session_title(
        question, answer, llm, fallback=_fallback_session_title, clean_title=_clean_title,
        fake_llm_type=FakeLLM, logger=logger,
    )


def _update_early_title(db: Session, session: ChatSession, question: str, answer: str, llm) -> None:
    if session.title in _DEFAULT_SESSION_TITLES and _session_message_count(db, session) <= 2:
        session.title = _generate_session_title(question, answer, llm)


@router.post("", response_model=ChatOut)
def chat_turn(body: ChatTurn, db: Session = Depends(get_db)):
    return send_message(body.session_id, body, db)


@router.post("/stream")
def stream_turn(body: StreamTurn, db: Session = Depends(get_db)):
    return stream_message(body.session_id, body, db)


@router.post("/sessions/{session_id}/messages", response_model=ChatOut)
def send_message(session_id: str, body: ChatMessageCreate, db: Session = Depends(get_db)):
    session = owned(db, ChatSession, session_id)
    digest = chat_helpers.turn_digest(body)
    saved = chat_helpers.saved_turn(db, session, body.client_turn_id, digest)
    if saved:
        guard_output(db)
        identifiers, _ = chat_helpers.document_scope(body, session, db)
        response = chat_helpers.chat_out(*saved, research.resolve_mode(body.mode, identifiers), None, {})
        response.confirmation_required = action_store.pending_for_message(db, saved[1])
        return response
    active_ctx = body.context or body.page_context
    context_block, _ = resolve_context(db, active_ctx)
    identifiers, explicit_doc_ids = chat_helpers.document_scope(body, session, db)
    if identifiers:
        validate_documents(db, identifiers)
    context_block = skill_context(body) + context_block
    check_and_reserve_chat_quota(db)
    mode_used = research.resolve_mode(body.mode, identifiers)
    w_route = wisdom_router.route_wisdom(
        db,
        session.user_id,
        body.content,
        session_id=session_id,
        explicit_doc_ids=explicit_doc_ids,
        session_doc_ids=identifiers, retrieval_off=identifiers is None,
        page_context=context_block,
        allow_answer_reveal=True,
    )
    state = snapshot(session.scope_mode)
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
        wisdom_payload = chat_helpers.wisdom_payload(w_route, w_route.decision.action, w_route.decision.reason_code)
        staged_images = chat_images.stage_chat_images(body.images, user_id=session.user_id)
        user = ChatMessage(session_id=session_id, role="user", content=body.content,
                           images_json=chat_images.image_urls(staged_images))
        assistant = ChatMessage(session_id=session_id, role="assistant", content=content,
                                retrieval_snapshot=state, citations=citations, web_citations=web_citations, **web_status)
        _update_early_title(db, session, body.content, content, None)
        user.client_turn_id = assistant.client_turn_id = body.client_turn_id
        user.turn_digest = digest
        db.add_all([user, assistant])
        chat_helpers.attach_proposal(db, session, user, assistant)
        session.updated_at = now()
        db.commit()
        return chat_helpers.chat_out(user, assistant, mode_used, wisdom_payload, web_status)

    llm = get_llm()
    if w_route.wisdom_active:
        hits, state = route(db, session, body.content, identifiers, body.exclude_document_ids, w_route.hits)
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
                reuse_diagnosis=True,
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
            db.commit()
        wisdom_payload = chat_helpers.wisdom_payload(w_route, eff_action, eff_reason, mc_public)
    else:
        hits, state = route(db, session, body.content, identifiers, body.exclude_document_ids)
    settings = get_settings()
    local_coverage = coverage(body.content, [hit.chunk.text for hit in hits])
    local_ok = bool(hits) and local_coverage >= settings.chat_web_coverage_threshold
    sources = []
    web_query = None
    skipped_reason = "off"
    if session.scope_mode != "off" and body.web_search == "fallback" and not research.suppress_web_for_wisdom(w_route):
        tavily_configured = bool(resolve_effective_llm_config(settings).tavily_api_key)
        skipped_reason = "hit_local" if local_ok else "no_config"
        if not local_ok and tavily_configured and not research.reserve_cloud_web_usage(db):
            skipped_reason = "budget_exceeded"
        elif not local_ok and tavily_configured:
            web_query = body.content
            try:
                sources = web_sources(websearch.search_for_chat(body.content, 5, 8.0))
                skipped_reason = None if sources else "no_results"
            except websearch.WebSearchError as exc:
                skipped_reason = "timeout" if exc.timed_out else "error"
    web_citations = [{key: value for key, value in source.items() if key != "snippet"} for source in sources]
    messages = chat_helpers.prepare_prompt_messages(
        db, session, mode_used, hits, w_route, sources, prompt_context, prompts, body.response_style, body.content,
    )
    staged_images = chat_images.stage_chat_images(list(body.images or []), user_id=session.user_id)
    user_text = prepend_context(body.content or "请帮我分析图片里的内容", context_block)
    messages.append({"role": "user", "content": chat_images.build_multimodal_user_content(user_text, staged_images)})
    plan = research.Plan(
        session_id=session_id, question=body.content or "请帮我分析图片里的内容", document_ids=identifiers,
        retrieval_off=identifiers is None, thinking_depth=body.thinking_depth, skill=body.skill,
        mode=mode_used, response_style=body.response_style, web_search=body.web_search,
        retrieval_snapshot=state, hits=hits, sources=sources, llm=llm, messages=messages,
        wisdom_route=w_route, explicit_doc_ids=explicit_doc_ids,
        images=list(body.images or []), staged_images=staged_images,
    )
    confirmation = None
    for event in research.prepare_agent(db, plan, user_id=session.user_id, stream=False, direct_short_questions=True):
        if event["stage"] == "confirmation_required":
            confirmation = event
    agent = plan.agent
    if wisdom_payload is not None and agent and agent.degraded_reason:
        wisdom_payload.update(degraded=True, agent_degraded_reason=agent.degraded_reason)
    guard_output(db)
    chunks = chat_images.resolve_agent_or_fallback_chunks(
        agent, llm, messages, user_text, staged_images, temperature=resolve_plan_temperature(plan), stream=False,
    )
    content = "".join(chunks)
    guard_output(db)
    available = research.local_citation_map(plan)
    content = chat_helpers.strip_invalid_citations(content, available, sources, body.web_search, body.response_style)
    citations = research.cited_local(available, content, body.response_style)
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
                            citations=citations, web_citations=web_citations,
                            retrieval_snapshot=mark_cited(state, citations),
                            tool_trace=list(agent.tool_trace) if agent else [], **web_status)
    title_llm = None if agent and (agent.verify_first or agent.degraded_reason in {"deadline", "model_unavailable"}) else llm
    _update_early_title(db, session, body.content, content, title_llm)
    research.guard_chat_persist(db)
    user.client_turn_id = assistant.client_turn_id = body.client_turn_id
    user.turn_digest = digest
    from ...services.wisdom.wisdom_spine import log_action
    log_action(db, session, w_route)
    db.add_all([user, assistant])
    chat_helpers.attach_proposal(db, session, user, assistant)
    _bind_assistant_artifacts(db, session.user_id, assistant, plan)
    session.updated_at = now()
    db.commit()
    response = chat_helpers.chat_out(user, assistant, mode_used, wisdom_payload, web_status)
    response.confirmation_required = confirmation
    return response


@router.post("/sessions/{session_id}/messages/stream")
def stream_message(session_id: str, body: ChatStreamCreate, db: Session = Depends(get_db)):
    """研究助理流式回答：stage/delta/citations/drills/actions/meta/done/error 事件。"""
    session = owned(db, ChatSession, session_id)
    digest = chat_helpers.turn_digest(body)
    saved = chat_helpers.saved_turn(db, session, body.client_turn_id, digest)
    if saved:
        guard_output(db)
        events = list(chat_helpers.replay_events(*saved, session.title))
        if pending := action_store.pending_for_message(db, saved[1]):
            events.insert(0, _sse("confirmation_required", {**pending, "client_turn_id": body.client_turn_id}))
        replay = chat_helpers.TurnBuffer((session.user_id, saved[1].id), session.id)
        for frame in events:
            replay.publish(frame)
        replay.closed = True
        return StreamingResponse(replay.read(0), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})
    active_ctx = body.context or body.page_context
    context_block, context_used = resolve_context(db, active_ctx)
    identifiers, explicit_doc_ids = chat_helpers.document_scope(body, session, db)
    if identifiers:
        validate_documents(db, identifiers)
    context_block = skill_context(body) + context_block
    check_and_reserve_chat_quota(db)
    plan = research.Plan(
        session_id=session_id, question=body.content or "请帮我分析图片里的内容", document_ids=identifiers,
        retrieval_off=identifiers is None, thinking_depth=body.thinking_depth, skill=body.skill,
        web_search=body.web_search,
        excluded=body.exclude_document_ids, retrieval_snapshot=snapshot(session.scope_mode),
        mode=research.resolve_mode(body.mode, identifiers),
        response_style=body.response_style,
        page_context=context_block, context_used=context_used,
        explicit_doc_ids=explicit_doc_ids,
        session_doc_ids=identifiers,
        images=list(body.images or []),
    )

    from ...models import new_id
    message_id = new_id()
    context = copy_context()
    bind = db.get_bind()
    user_id = session.user_id

    events = chat_helpers.stream_events(
        bind, plan, body.content, active_ctx, user_id, emit=_sse, guard_output=guard_output,
        owned=owned, update_title=_update_early_title, bind_artifacts=_bind_assistant_artifacts,
        clock=now, logger=logger, turn_id=body.client_turn_id, digest=digest, message_id=message_id,
    )
    return StreamingResponse(
        chat_helpers.start_turn(user_id, session_id, message_id, context, events), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/sessions/drills/{drill_id}/submit", response_model=DrillGrade)
def submit_in_chat_drill(drill_id: str, body: DrillSubmit, db: Session = Depends(get_db)):
    return agent_actions.submit_drill_grade(
        db,
        current_user_id(),
        drill_id,
        body.model_dump(),
    )


@router.post("/sessions/drafts/save", response_model=DraftOut)
def save_in_chat_draft(body: SaveDraft, db: Session = Depends(get_db)):
    out = agent_actions.save_note_or_card_draft(
        db,
        current_user_id(),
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


def _including_deleted(db, session_id):
    session = db.scalar(select(ChatSession).where(
        ChatSession.id == session_id, ChatSession.user_id == current_user_id()))
    if session is None:
        raise HTTPException(404, "会话不存在")
    return session


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str, permanent: bool = False, db: Session = Depends(get_db)):
    session = _including_deleted(db, session_id)
    if permanent:
        db.delete(session)
    else:
        session.deleted_at = now()
    db.commit()
    return {"ok": True, "deleted_id": session_id, "can_undo": not permanent}


@router.post("/sessions/{session_id}/restore")
def restore_session(session_id: str, db: Session = Depends(get_db)):
    session = _including_deleted(db, session_id)
    session.deleted_at = None
    db.commit()
    return {"ok": True, "session": session_out(db, session)}


@router.post("/sessions/batch")
def batch_sessions(body: SessionBatch, db: Session = Depends(get_db)):
    ids = chat_helpers.change_sessions(db, current_user_id(), body.action, body.session_ids)
    return {"ok": True, "affected": len(ids), "deleted_ids": ids if body.action == "delete" else []}


@router.post("/sessions/cleanup-empty")
def cleanup_empty(db: Session = Depends(get_db)):
    ids = chat_helpers.change_sessions(db, current_user_id(), "delete", None)
    return {"ok": True, "deleted_count": len(ids)}


@router.patch("/sessions/{session_id}/scope", response_model=SessionOut)
def patch_scope(session_id: str, body: ScopePatch, db: Session = Depends(get_db)):
    session = owned(db, ChatSession, session_id)
    chat_helpers.patch_scope(db, session, body)
    return session_out(db, session)


@router.delete("/sessions/{session_id}/messages/{message_id}")
def delete_chat_message(session_id: str, message_id: str, cascade: bool = False,
                        db: Session = Depends(get_db)):
    session = owned(db, ChatSession, session_id)
    scope = (ChatMessage.session_id == session.id, ChatMessage.user_id == session.user_id)
    target = db.scalar(select(ChatMessage).where(*scope, ChatMessage.id == message_id))
    if target is None:
        raise HTTPException(404, "消息不存在")
    research.guard_chat_persist(db)
    order = (ChatMessage.created_at, ChatMessage.id)
    match = tuple_(*order) >= (target.created_at, target.id) if cascade else ChatMessage.id == target.id
    messages = select(ChatMessage.id).where(*scope, match)
    deleted_ids = list(db.scalars(messages.order_by(*order)))
    for artifact in (ChatDrill, ChatCardDraft):
        db.execute(update(artifact).where(artifact.message_id.in_(messages)).values(message_id=None))
    db.execute(delete(ChatMessage).where(*scope, match))
    session.updated_at = now()
    db.commit()
    return {"ok": True, "deleted_ids": deleted_ids, "deleted_count": len(deleted_ids)}
