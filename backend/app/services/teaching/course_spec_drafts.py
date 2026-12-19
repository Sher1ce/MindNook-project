"""Owned course proposals and short, recoverable confirmation reservations."""

from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ...models import ChatSession, CourseSpecDraft, new_id, now
from ...schemas.course_generation import CourseGenerateRequest
from ...schemas.course_spec import CourseSpecConfirmIn, CourseSpecDraftOut, CourseSpecInput, normalize_spec
from ..materials.documents import is_answer_document, validate_subject
from ..platform.auth_context import current_user_id
from . import course_creation, courses, exam_guard, exam_mode
from .course_evidence import V4_SOURCE_LIMIT, v4_documents
from .course_generation import time_left

DRAFT_LIFETIME = timedelta(days=1)
CLAIM_LIFETIME = timedelta(seconds=30)
VERSION_CONFLICT = "COURSE_SPEC_VERSION_CONFLICT"
CREATING = "COURSE_SPEC_CREATING"
EXPIRED = "COURSE_SPEC_EXPIRED"


def _owned_session(db, user_id, session_id):
    if session_id is not None and not db.scalar(select(ChatSession.id).where(
        ChatSession.id == session_id, ChatSession.user_id == user_id,
    )):
        raise HTTPException(404, "未找到对话")


def _owned_draft(db, user_id, draft_id):
    draft = db.scalar(select(CourseSpecDraft).where(
        CourseSpecDraft.id == draft_id, CourseSpecDraft.user_id == user_id,
    ))
    if draft is None:
        raise HTTPException(404, "未找到建课草稿")
    _owned_session(db, user_id, draft.session_id)
    return draft


def _checked_documents(db, user_id, subject_id, document_ids, allowed_ids, chapter_ids):
    validate_subject(db, subject_id)
    if len(document_ids) > V4_SOURCE_LIMIT:
        raise HTTPException(422, f"最多可选择 {V4_SOURCE_LIMIT} 份教学资料")
    documents = v4_documents(db, user_id, document_ids, chapter_ids, subject_id, expand_chapters=True)
    for document in documents:
        restricted_roles = {"exam", "answer_key_locked"}
        tags = {tag.strip().casefold() for tag in document.tags or ()}
        if ((allowed_ids is not None and document.id not in allowed_ids)
                or (subject_id is not None and document.subject_id != subject_id)
                or (document.doc_role or "").strip().casefold() in restricted_roles
                or tags.intersection(restricted_roles) or is_answer_document(document)):
            raise HTTPException(404, "未找到当前范围可用的教学资料")
    return [document.id for document in documents]


def prepare(db, *, session_id, turn_key, title, goal, subject_id, document_ids, allowed_ids, preferences):
    user_id = current_user_id()
    exam_guard.guard(db)
    stamp = exam_mode.lock(db)
    exam_guard.guard_active(db)
    _owned_session(db, user_id, session_id)
    document_ids = _checked_documents(db, user_id, subject_id, document_ids, allowed_ids,
                                      preferences.focus_constraints.chapter_ids)
    if turn_key is not None:
        existing = db.scalar(select(CourseSpecDraft).where(
            CourseSpecDraft.user_id == user_id, CourseSpecDraft.session_id == session_id,
            CourseSpecDraft.turn_key == turn_key, CourseSpecDraft.expires_at > stamp,
        ).order_by(CourseSpecDraft.created_at.desc()).limit(1))
        if existing is not None:
            identifier = existing.id
            db.commit()
            return identifier
    identifier = new_id()
    db.add(CourseSpecDraft(
        id=identifier, user_id=user_id, session_id=session_id, turn_key=turn_key, title=title, goal=goal,
        subject_id=subject_id, document_ids=document_ids, allowed_document_ids=allowed_ids,
        duration_minutes=preferences.duration_minutes, preferences=preferences.model_dump(exclude_none=True), expires_at=stamp + DRAFT_LIFETIME,
    ))
    db.commit()
    return identifier


def _spec(draft, overrides=None):
    preferences = CourseSpecInput.model_validate(draft.preferences)
    if overrides is not None:
        values = preferences.model_dump(exclude_none=True)
        changes = overrides.model_dump(exclude_unset=True, exclude_none=True)
        if "pace" in changes:
            values.pop("target_lessons", None)
        if "target_lessons" in changes:
            values.pop("pace", None)
        preferences = CourseSpecInput.model_validate(values | changes)
    return normalize_spec(preferences, learner_level=None, duration_hours=8)


def _course(db, draft):
    course = courses._existing_course(db, draft.user_id, draft.request_id)
    return course if course is not None and course.engine_version == 4 else None


def _status(draft, stamp):
    if draft.claim_expires_at is not None and draft.claim_expires_at > stamp:
        return "creating"
    if draft.course_id is not None or draft.expires_at <= stamp:
        return "expired"
    return "pending"


def get(db, draft_id, *, session_id=None):
    draft = _owned_draft(db, current_user_id(), draft_id)
    if session_id is not None and draft.session_id != session_id:
        raise HTTPException(404, "未找到建课草稿")
    exam_guard.guard(db)
    existing = _course(db, draft)
    status = "created" if existing is not None else _status(draft, now())
    return CourseSpecDraftOut(
        id=draft.id, version=draft.version, status=status, title=draft.title, goal=draft.goal,
        subject_id=draft.subject_id, document_ids=(existing.source_document_ids if existing else
                                                  draft.confirmed_document_ids or draft.document_ids),
        course_spec=existing.course_spec if existing else (draft.confirmed_spec or _spec(draft)),
        course_id=existing.id if existing else None,
    )


def _conflict(code, message):
    raise HTTPException(409, {"code": code, "message": message})


def _reserve(db, user_id, draft_id, confirmation, deadline):
    _owned_draft(db, user_id, draft_id)
    exam_guard.guard(db)
    stamp = exam_mode.lock(db)
    draft = _owned_draft(db, user_id, draft_id)
    exam_guard.guard_active(db)
    time_left(deadline)
    overrides = confirmation.course_spec if confirmation.mode == "custom" else None
    spec = _spec(draft, overrides)
    existing = _course(db, draft)
    if existing is not None:
        # Adaptive targets are resolved after the claim. Compare the confirmed preferences, not the resolved size.
        confirmed = draft.confirmed_spec or existing.course_spec
        if confirmation.expected_version in (draft.version, draft.version - 1) and confirmed == spec.model_dump():
            return courses.course_detail(db, existing), None, None
        _conflict(VERSION_CONFLICT, "建课草稿已更新，请刷新后重试")
    if confirmation.expected_version != draft.version:
        _conflict(VERSION_CONFLICT, "建课草稿已更新，请刷新后重试")
    status = _status(draft, stamp)
    if status == "expired":
        _conflict(EXPIRED, "建课草稿已过期，请在对话中重新准备")
    if status == "creating":
        _conflict(CREATING, "课程正在创建，请稍后刷新")
    selected = _checked_documents(db, user_id, draft.subject_id, draft.document_ids,
                                  draft.allowed_document_ids, spec.focus_constraints.chapter_ids)
    claim_id = new_id()
    draft.claim_id = claim_id
    draft.claim_expires_at = stamp + CLAIM_LIFETIME
    draft.confirmed_spec = spec.model_dump()
    draft.confirmed_document_ids = selected
    request = CourseGenerateRequest(
        title=draft.title, goal=draft.goal, subject_id=draft.subject_id, document_ids=selected,
        engine_version=4, course_spec=CourseSpecInput.model_validate(draft.confirmed_spec),
        request_id=draft.request_id,
    )
    db.commit()
    return None, request, claim_id


def _finalize(db, user_id, draft_id, claim_id, course):
    draft = _owned_draft(db, user_id, draft_id)
    if draft.claim_id != claim_id:
        _conflict(CREATING, "建课请求已被接管，请刷新草稿")
    _checked_documents(db, user_id, draft.subject_id, draft.confirmed_document_ids,
                       draft.allowed_document_ids, draft.confirmed_spec["focus_constraints"]["chapter_ids"])
    draft.course_id = course.id
    draft.version += 1
    draft.claim_id = draft.claim_expires_at = None


def _release(db, user_id, draft_id, claim_id):
    db.execute(update(CourseSpecDraft).where(
        CourseSpecDraft.id == draft_id, CourseSpecDraft.user_id == user_id, CourseSpecDraft.claim_id == claim_id,
    ).values(claim_id=None, claim_expires_at=None))
    db.commit()


def confirm(engine, draft_id: str, confirmation: CourseSpecConfirmIn, deadline: float):
    """The worker owns the claim through the M1 commit, including after HTTP cancellation."""
    user_id = current_user_id()
    with Session(engine) as db:
        detail, request, claim_id = _reserve(db, user_id, draft_id, confirmation, deadline)
    if detail is not None:
        return detail
    try:
        return course_creation.create_v4_detail(
            engine, request, deadline,
            on_write=lambda db, course: _finalize(db, user_id, draft_id, claim_id, course),
        )
    except Exception:
        with Session(engine) as db:
            _release(db, user_id, draft_id, claim_id)
        raise
