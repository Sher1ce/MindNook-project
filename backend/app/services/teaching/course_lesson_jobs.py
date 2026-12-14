"""Durable v4 lesson queue, generation projections and fenced publications."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from time import monotonic

from fastapi import HTTPException
from sqlalchemy import and_, case, or_, select, update
from sqlalchemy.orm import aliased

from ... import db as database
from ...config import get_settings
from ...models import Course, CourseLesson, new_id, now
from ...models.auth_models import AuthAccount
from ...schemas.course_generation import (
    ACTIVE_GENERATION, CourseGenerationOut, CourseGenerationRetryOut, GenerationCounts,
    GenerationError,
)
from ..agent.harness_graph import run_course_flow
from ..platform.auth_context import bind_user_context, current_user_id
from ..platform.heavy_work import COURSE_WORK, HeavyWorkBusy, heavy_work_slot
from ..platform.user_llm_secrets import build_user_llm_override
from . import course_evidence, course_lesson_writer, lecture_blocks
from .course_generation import lesson_generation
from .course_lesson_writer import LessonWriteFailure
from .courses import _write_transaction, lesson_for

LOGGER = logging.getLogger(__name__)
LEASE_SECONDS = 120
POLL_SECONDS = 0.5
MAX_AUTO_RECOVERIES = 1
RUNNING = ("researching", "generating")


def generation_snapshot(db, course_id, user_id):
    rows = db.execute(select(
        Course.engine_version, Course.generation_version,
        CourseLesson.id, CourseLesson.order_index, CourseLesson.gen_status, CourseLesson.gen_attempt,
        CourseLesson.gen_error, CourseLesson.gen_notice,
    ).select_from(Course).outerjoin(CourseLesson, and_(
        CourseLesson.course_id == Course.id, CourseLesson.user_id == Course.user_id,
    )).where(Course.id == course_id, Course.user_id == user_id)
        .order_by(CourseLesson.order_index, CourseLesson.created_at, CourseLesson.id)).all()
    if not rows:
        raise HTTPException(404, "未找到指定记录")
    lessons = [lesson_generation(row) for row in rows if row.id is not None]
    counts = GenerationCounts(**{state: sum(lesson.status == state for lesson in lessons)
                                  for state in (*ACTIVE_GENERATION, "ready", "failed")})
    return CourseGenerationOut(
        course_id=course_id, engine_version=rows[0].engine_version, generation_version=rows[0].generation_version,
        counts=counts, has_active=any(lesson.status in ACTIVE_GENERATION for lesson in lessons), lessons=lessons,
    )


def _bump_version(db, course_id, user_id):
    courses = Course.__table__
    return db.scalar(update(courses).where(
        courses.c.id == course_id, courses.c.user_id == user_id, courses.c.engine_version == 4,
    ).values(generation_version=courses.c.generation_version + 1, updated_at=courses.c.updated_at)
        .returning(courses.c.generation_version))


def retry_lesson(db, course_id, lesson_id, expected_attempt):
    user_id = current_user_id()
    _write_transaction(db)
    course = db.scalar(select(Course).where(Course.id == course_id, Course.user_id == user_id))
    if course is None:
        raise HTTPException(404, "未找到指定记录")
    lesson = lesson_for(db, course, lesson_id)
    state = lesson_generation(lesson)
    checkpoint = lesson.gen_checkpoint or {}
    if (course.engine_version == 4 and state.status in ACTIVE_GENERATION
            and checkpoint.get("manual_retry_from") == expected_attempt and state.attempt == expected_attempt + 1):
        result = CourseGenerationRetryOut(generation_version=course.generation_version, lesson=state)
    elif course.engine_version == 4 and state.retryable and state.attempt == expected_attempt:
        changed = db.execute(update(CourseLesson).where(
            CourseLesson.id == lesson.id, CourseLesson.course_id == course_id, CourseLesson.user_id == user_id,
            CourseLesson.gen_status == "failed", CourseLesson.gen_attempt == expected_attempt,
        ).values(
            gen_status="pending", gen_attempt=expected_attempt + 1, gen_error=None, gen_notice=None,
            gen_lease_token=None, gen_lease_expires_at=None,
            gen_checkpoint=checkpoint | {"manual_retry_from": expected_attempt, "recoveries": 0},
        ))
        if not changed.rowcount:
            raise HTTPException(409, {"code": "GENERATION_CONFLICT", "lesson": state.model_dump()})
        version = _bump_version(db, course_id, user_id)
        result = CourseGenerationRetryOut(generation_version=version, lesson=lesson_generation(lesson))
    else:
        raise HTTPException(409, {"code": "GENERATION_CONFLICT", "lesson": state.model_dump()})
    db.commit()
    return result


@dataclass(frozen=True)
class LessonJob:
    lesson_id: str
    course_id: str
    user_id: str
    attempt: int
    token: str
    expires_at: datetime


def _course_join():
    return and_(Course.id == CourseLesson.course_id, Course.user_id == CourseLesson.user_id,
                Course.engine_version == 4)


def _expired(stamp):
    return and_(CourseLesson.gen_status.in_(RUNNING),
                or_(CourseLesson.gen_lease_expires_at <= stamp, CourseLesson.gen_lease_expires_at.is_(None)))


def _job_filter(job):
    return (CourseLesson.id == job.lesson_id, CourseLesson.course_id == job.course_id,
            CourseLesson.user_id == job.user_id, CourseLesson.gen_attempt == job.attempt,
            CourseLesson.gen_lease_token == job.token)


def _recover_expired(db, stamp):
    rows = db.scalars(select(CourseLesson).join(Course, _course_join()).where(_expired(stamp))
                      .order_by(CourseLesson.gen_lease_expires_at).limit(24)).all()
    for lesson in rows:
        checkpoint = lesson.gen_checkpoint or {}
        recoveries = checkpoint.get("recoveries", 0)
        if recoveries < MAX_AUTO_RECOVERIES:
            lesson.gen_status = "pending"
            lesson.gen_attempt += 1
            lesson.gen_checkpoint = checkpoint | {"recoveries": recoveries + 1}
        else:
            lesson.gen_status = "failed"
            lesson.gen_error = GenerationError(
                code="lease_expired", message="课时生成中断，请手动重试", retryable=True,
            ).model_dump()
        lesson.gen_lease_token = lesson.gen_lease_expires_at = None
        _bump_version(db, lesson.course_id, lesson.user_id)
    db.flush()


def claim_next(db):
    present = db.scalar(select(CourseLesson.id).join(Course, _course_join()).where(
        or_(CourseLesson.gen_status == "pending", _expired(now())),
    ).limit(1))
    if present is None:
        return None
    _write_transaction(db)
    stamp = now()
    _recover_expired(db, stamp)
    peer = aliased(CourseLesson)
    peers = select(peer.id).where(peer.course_id == CourseLesson.course_id, peer.user_id == CourseLesson.user_id)
    blocked = peers.where(or_(
        peer.gen_status.in_(RUNNING),
        and_(peer.gen_status == "pending", peer.order_index < CourseLesson.order_index),
    )).exists()
    has_ready = peers.where(peer.gen_status == "ready").exists()
    lesson = db.scalar(select(CourseLesson).join(Course, _course_join())
                       .where(CourseLesson.gen_status == "pending", ~blocked)
                       .order_by(case((has_ready, 1), else_=0), CourseLesson.order_index,
                                 Course.created_at, Course.id, CourseLesson.id).limit(1))
    if lesson is None:
        db.commit()
        return None
    job = LessonJob(lesson.id, lesson.course_id, lesson.user_id, lesson.gen_attempt, new_id(),
                    stamp + timedelta(seconds=LEASE_SECONDS))
    changed = db.execute(update(CourseLesson).where(
        CourseLesson.id == job.lesson_id, CourseLesson.course_id == job.course_id,
        CourseLesson.user_id == job.user_id, CourseLesson.gen_attempt == job.attempt,
        CourseLesson.gen_status == "pending",
    ).values(gen_status="researching", gen_lease_token=job.token, gen_lease_expires_at=job.expires_at))
    if changed.rowcount != 1:
        db.rollback()
        return None
    _bump_version(db, job.course_id, job.user_id)
    db.commit()
    return job


def _live_job(db, job, states):
    return db.execute(select(CourseLesson, Course).join(Course, _course_join()).where(
        *_job_filter(job), CourseLesson.gen_status.in_(states), CourseLesson.gen_lease_expires_at > now(),
    ).execution_options(populate_existing=True)).first()


def _set_state(db, job, states, **values):
    changed = db.execute(update(CourseLesson).where(
        *_job_filter(job), CourseLesson.gen_status.in_(states), CourseLesson.gen_lease_expires_at > now(),
    ).values(**values))
    if changed.rowcount:
        _bump_version(db, job.course_id, job.user_id)
    return changed.rowcount == 1


def _active_role(db, user_id):
    settings = get_settings()
    if not settings.auth_enabled:
        if user_id == settings.default_user_id:
            return "admin"
    else:
        account = db.get(AuthAccount, user_id, populate_existing=True)
        if account is not None and account.is_active:
            return account.role
    raise LessonWriteFailure("owner_unavailable", "课程所有者暂不可用", retryable=False)


def _document_scope(db, course):
    try:
        return course_evidence.v4_documents(
            db, course.user_id, course.source_document_ids, course.course_spec["focus_constraints"]["chapter_ids"],
            course.subject_id,
        )
    except HTTPException as exc:
        raise LessonWriteFailure("sources_changed", "课程资料已变更或不可用，请检查资料后重试") from exc


def _inputs(course, lesson):
    return {"plan": lesson.gen_plan, "spec": course.course_spec, "title": course.title, "goal": course.goal or ""}


def _checkpoint_matches(db, course, lesson, documents, prepared):
    return bool(prepared and prepared["inputs"] == _inputs(course, lesson)
                and prepared["scope"] == course_evidence.v4_scope_version(documents)
                and prepared["versions"] == course_evidence.v4_source_versions(
                    db, course.user_id, documents, prepared["sources"]))


def _verify_checkpoint(db, course, lesson, prepared):
    if not _checkpoint_matches(db, course, lesson, _document_scope(db, course), prepared):
        raise LessonWriteFailure("sources_changed", "备课资料已变更，请重试")


def prepare_job(db, job):
    row = _live_job(db, job, ("researching",))
    if row is None:
        return None
    lesson, course = row
    _active_role(db, job.user_id)
    documents = _document_scope(db, course)
    checkpoint = lesson.gen_checkpoint or {}
    prepared = checkpoint.get("prepared")
    if not _checkpoint_matches(db, course, lesson, documents, prepared):
        sources, versions = course_evidence.v4_lesson_sources(db, job.user_id, documents, lesson.gen_plan)
        if documents and not sources:
            raise LessonWriteFailure("sources_unavailable", "已选资料没有可用于本课的正文")
        prepared = {"inputs": _inputs(course, lesson), "scope": course_evidence.v4_scope_version(documents),
                    "sources": sources, "versions": versions}
    # Re-read after taking the write reservation, before giving the model any material.
    _write_transaction(db)
    row = _live_job(db, job, ("researching",))
    if row is None:
        return None
    lesson, course = row
    _active_role(db, job.user_id)
    _verify_checkpoint(db, course, lesson, prepared)
    if not _set_state(db, job, ("researching",), gen_status="generating",
                      gen_checkpoint=checkpoint | {"prepared": prepared}):
        return None
    db.commit()
    return prepared


def publish_job(db, job, prepared, result):
    _write_transaction(db)
    row = _live_job(db, job, ("generating",))
    if row is None:
        return False
    lesson, course = row
    _active_role(db, job.user_id)
    _verify_checkpoint(db, course, lesson, prepared)
    changed = _set_state(db, job, ("generating",), gen_status="ready", content_md=result.content,
                         gen_notice=result.notice, gen_error=None, gen_checkpoint=None,
                         gen_lease_token=None, gen_lease_expires_at=None)
    if changed:
        lecture_blocks.publish_blocks(db, course, lesson, result.content)
    db.commit()
    return changed


def _fail_job(db, job, error):
    _write_transaction(db)
    if _live_job(db, job, RUNNING) is not None:
        _set_state(db, job, RUNNING, gen_status="failed", gen_error=error.model_dump(),
                   gen_lease_token=None, gen_lease_expires_at=None)
    db.commit()


def _run_job(sessions, job):
    prepared = result = None

    def prepare():
        nonlocal prepared
        with sessions() as db:
            prepared = prepare_job(db, job)
        return prepared is not None

    def write():
        nonlocal result
        with sessions() as db:
            row = _live_job(db, job, ("generating",))
            if row is None:
                return False
            lesson, course = row
            role = _active_role(db, job.user_id)
            _verify_checkpoint(db, course, lesson, prepared)
            override = build_user_llm_override(db, job.user_id)
        deadline = monotonic() + min(LEASE_SECONDS, (job.expires_at - now()).total_seconds())
        with bind_user_context(job.user_id, role, llm_override=lambda: override):
            from .course_feedback import teaching_context

            with sessions() as db:
                row = _live_job(db, job, ("generating",))
                if row is None:
                    return False
                lesson, course = row
                support = teaching_context(db, course, lesson)
            inputs = dict(prepared["inputs"])
            if support:
                inputs["plan"] = {**inputs["plan"], "learner_support": support}
            result = course_lesson_writer.write_lesson(
                **inputs, sources=prepared["sources"], deadline=deadline,
            )
        return True

    def publish():
        with sessions() as db:
            return publish_job(db, job, prepared, result)

    try:
        run_course_flow(prepare, write, publish)
    except LessonWriteFailure as exc:
        with sessions() as db:
            _fail_job(db, job, exc.error)
    except Exception as exc:
        # Model/provider text and credentials may be present in exception details.
        LOGGER.error("Course lesson generation failed (%s)", type(exc).__name__)
        with sessions() as db:
            _fail_job(db, job, GenerationError(code="generation_error", message="课时生成失败，请重试", retryable=True))


def run_one(sessions=None):
    sessions = sessions or database.SessionLocal
    with sessions() as db:
        queued = db.scalar(select(CourseLesson.id).join(Course, _course_join()).where(
            or_(CourseLesson.gen_status == "pending", _expired(now())),
        ).limit(1))
    if queued is None:
        return False
    try:
        with heavy_work_slot(COURSE_WORK, reentrant=False):
            with sessions() as db:
                job = claim_next(db)
            if job is None:
                return False
            _run_job(sessions, job)
            return True
    except HeavyWorkBusy:
        return False


async def worker_loop(stop: asyncio.Event):
    while not stop.is_set():
        try:
            if await asyncio.to_thread(run_one):
                continue
        except Exception as exc:
            LOGGER.error("Course generation queue interrupted (%s)", type(exc).__name__)
        try:
            await asyncio.wait_for(stop.wait(), POLL_SECONDS)
        except TimeoutError:
            pass
