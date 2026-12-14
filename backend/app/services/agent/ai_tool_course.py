"""Server-owned authorization and result projection for the course tool."""

from hashlib import sha256
from time import monotonic
from typing import Annotated

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import ChatMessage
from ...schemas.agent_actions import ConfirmCourseSpecAction
from ...schemas.ai_assistant import StrictArgs
from ...schemas.course_spec import CourseSpecConfirmIn, CourseSpecInput, Identifier
from ..platform.auth_context import current_user_id
from ..platform.heavy_work import HeavyWorkBusy
from ..teaching import course_creation, course_spec_drafts
from ..teaching.course_evidence import V4_SOURCE_LIMIT
from ..teaching.course_generation import CourseGenerationTimeout
from .ai_contract import CODE_FORBIDDEN, CODE_INVALID_ARGS, ToolError, ToolOutput
from .course_intent import CourseTurn, interpret


class CreateStudyCourseArgs(StrictArgs):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    goal: Annotated[str, Field(min_length=1, max_length=500)]
    document_ids: list[Identifier] = Field(default_factory=list, max_length=V4_SOURCE_LIMIT)
    subject_id: Identifier | None = None
    course_spec: CourseSpecInput | None = None


def _previous_draft(db, user_id, session_id):
    artifacts = db.scalar(select(ChatMessage.agent_actions_json).where(
        ChatMessage.session_id == session_id, ChatMessage.user_id == user_id, ChatMessage.role == "assistant",
    ).order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(1))
    for action in (artifacts or {}).get("items", []):
        if action.get("kind") == "confirm_course_spec":
            identifier = action["target_id"]
            draft = course_spec_drafts.get(db, identifier, session_id=session_id)
            if draft.status != "expired":
                return identifier
    return None


def _draft_result(identifier, warning=None):
    data = {"status": "needs_confirmation", "draft_id": identifier,
            "item": ConfirmCourseSpecAction(target_id=identifier).model_dump()}
    if warning:
        data.update(warning=warning, retryable=True)
    return ToolOutput(data)


def _attempt_direct(db, identifier, deadline):
    draft = course_spec_drafts.get(db, identifier)
    budget = monotonic() + course_creation.OUTLINE_SECONDS
    engine = db.get_bind()
    db.commit()
    try:
        detail = course_spec_drafts.confirm(
            engine, identifier, CourseSpecConfirmIn(expected_version=draft.version, mode="defaults"),
            budget if deadline is None else min(budget, deadline),
        )
    except CourseGenerationTimeout as exc:
        return _draft_result(identifier, str(exc))
    except HeavyWorkBusy as exc:
        return _draft_result(identifier, exc.detail)
    except HTTPException as exc:
        if exc.status_code in (502, 503):
            return _draft_result(identifier, str(exc.detail))
        if isinstance(exc.detail, dict) and exc.detail.get("code") == course_spec_drafts.CREATING:
            return _draft_result(identifier, exc.detail["message"])
        raise
    return ToolOutput({
        "course_id": detail.id, "title": detail.title, "url": f"/courses/{detail.id}",
        "lesson_titles": [lesson.title for lesson in detail.lessons],
        "degraded": False, "partial_fallback": False,
    })


def create_study_course(db: Session, user_id: str, args: CreateStudyCourseArgs, *,
                        scope=None, deadline: float | None = None, course_turn: CourseTurn | None = None) -> ToolOutput:
    if user_id != current_user_id():
        raise ToolError(CODE_FORBIDDEN, "只能在自己的工作区创建课程")
    title, goal = args.title.strip(), args.goal.strip()
    if not title or not goal:
        raise ToolError(CODE_INVALID_ARGS, "课程标题和学习目标不能为空")
    document_ids = list(dict.fromkeys(args.document_ids))
    allowed_ids = scope.document_ids if scope else None
    scoped_subject = scope.subject_id if scope else None
    if scoped_subject and args.subject_id not in (None, scoped_subject):
        raise ToolError(CODE_FORBIDDEN, "未找到当前范围可用的学科")
    subject_id = scoped_subject or args.subject_id
    question = course_turn.question if course_turn else ""
    session_id = course_turn.session_id if course_turn else None
    intent = interpret(question)
    if session_id and intent.use_previous_defaults:
        if identifier := _previous_draft(db, user_id, session_id):
            return _attempt_direct(db, identifier, deadline)
    focus = args.course_spec.focus_constraints if args.course_spec else None
    preferences = intent.preferences
    if focus and focus.chapter_ids:
        preferences.focus_constraints.chapter_ids = focus.chapter_ids
    direct_title = intent.direct_title
    direct = bool(direct_title and all(doc in (allowed_ids or ()) or doc in question for doc in document_ids)
                  and all(chapter in question for chapter in preferences.focus_constraints.chapter_ids)
                  and (not args.subject_id or args.subject_id == scoped_subject or args.subject_id in question))
    if direct:
        title = direct_title
        goal = intent.preferences.goal_type or title
    key_inputs = (question, allowed_ids, scoped_subject, direct)
    turn_key = sha256(repr(key_inputs).encode()).hexdigest() if session_id else None
    identifier = course_spec_drafts.prepare(
        db, session_id=session_id, turn_key=turn_key, title=title, goal=goal, subject_id=subject_id,
        document_ids=document_ids, allowed_ids=list(allowed_ids) if allowed_ids is not None else None,
        preferences=preferences,
    )
    return _attempt_direct(db, identifier, deadline) if direct else _draft_result(identifier)
