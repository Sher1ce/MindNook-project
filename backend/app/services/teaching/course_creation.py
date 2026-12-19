"""Fast v4 outline creation. The only persisted output here is the pending course."""

from fastapi import HTTPException
from httpx import TimeoutException
from openai import APITimeoutError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from ...llm import LLMError, LLMNotConfigured, get_course_writer
from ...models import Course, CourseLesson, Subject
from ...schemas.course_spec import normalize_spec
from ..materials.documents import validate_subject
from ..platform.auth_context import current_user_id
from ..platform.heavy_work import COURSE_WORK, HeavyWorkBusy, heavy_work_slot
from . import courses, exam_guard
from .course_evidence import (
    V4_SOURCE_LIMIT, course_topics, outline_sources, v4_documents, v4_scope_version, validate_sources,
)
from .course_generation import CourseGenerationTimeout, time_left
from .course_planning import GENERAL_BOUNDARY, GROUNDED_BOUNDARY, outline_v4, topic_draft
from .course_selection import GLOBAL_TOPIC_LIMIT, LIGHTWEIGHT_LESSONS, resolve_adaptive_spec

# Ten seconds is the normal latency target. Leave room for a corrective pass
# while staying strictly below the confirmation claim lifetime (30s).
OUTLINE_SECONDS = 25.0


def _write_outline(db, body, spec, user_id, title, goal, document_ids, original_scope, outline, hits, deadline, on_write,
                   *, candidate_count, degraded):
    db.commit()
    connection = db.connection()
    if connection.dialect.name == "sqlite":
        busy_timeout = connection.exec_driver_sql("PRAGMA busy_timeout").scalar_one()
        connection.exec_driver_sql(f"PRAGMA busy_timeout={int(time_left(deadline) * 1000)}")
    try:
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        time_left(deadline)
        existing = courses._existing_course(db, user_id, body.request_id)
        if existing is not None:
            return courses.course_detail(db, existing)
        exam_guard.guard_active(db)
        validate_subject(db, body.subject_id)
        documents = v4_documents(db, user_id, document_ids, spec.focus_constraints.chapter_ids, body.subject_id)
        if v4_scope_version(documents) != original_scope:
            raise HTTPException(409, "课程资料在生成期间发生变化，请重试")
        validate_sources(db, document_ids, hits, user_id)
        gaps = list(outline.coverage_gaps)
        count = len(outline.lessons)
        anchored = {item["document_id"] for lesson in outline.lessons for item in lesson.evidence}
        if document_ids and len(anchored) < len(document_ids):
            gaps.insert(0, f"大纲直接选用 {len(anchored)}/{len(document_ids)} 份资料，其他资料仅参与后续检索。")
        if candidate_count > count and (spec.pace == "adaptive" or spec.target_lessons > LIGHTWEIGHT_LESSONS):
            gaps.append(f"{candidate_count} 个候选资料主题中，{count} 个已安排独立课时。")
        if count < spec.target_lessons:
            reason = "资料覆盖支持" if document_ids else "按目标实际安排"
            gaps.insert(0, f"{reason} {count} 课，原目标为 {spec.target_lessons} 课。")
        mode = "grounded" if document_ids else "general"
        course = Course(
            user_id=user_id, request_id=body.request_id, engine_version=4, generation_version=1,
            course_spec=spec.model_dump(), duration_minutes=spec.duration_minutes, title=title or outline.title, description=outline.description,
            subject_id=body.subject_id, source_document_ids=document_ids, goal=goal or None,
            total_lessons=count, status="draft", grounding_mode=mode,
            bootstrap_meta={**({"degraded": True, "partial_fallback": True} if degraded else {}),
                            "scope_boundary": GROUNDED_BOUNDARY if document_ids else GENERAL_BOUNDARY,
                            "coverage_gaps": gaps[:8], "duration_hours": spec.duration_hours,
                            "learner_level": spec.learner_level},
        )
        db.add(course)
        db.flush()
        minutes = spec.duration_minutes or courses.lesson_minutes(spec.duration_hours, count)
        db.add_all([
            CourseLesson(
                user_id=user_id, course_id=course.id, order_index=index, title=lesson.title,
                objectives=lesson.objectives, content_md="", gen_status="pending", grounding_mode=mode,
                estimated_minutes=minutes, gen_plan=lesson.model_dump(),
            )
            for index, lesson in enumerate(outline.lessons, 1)
        ])
        db.flush()
        if on_write is not None:
            on_write(db, course)
        detail = courses.course_detail(db, course)
        time_left(deadline)
        db.commit()
        return detail
    finally:
        db.rollback()
        # The outer Connection stays checked out while the session commits or rolls back.
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql(f"PRAGMA busy_timeout={busy_timeout}")
            connection.rollback()


def _plan_and_save(db, body, user_id, deadline, on_write):
    exam_guard.guard_active(db)
    spec = normalize_spec(body.course_spec, learner_level=body.learner_level, duration_hours=body.duration_hours)
    requested = list(dict.fromkeys(body.document_ids))
    if len(requested) > V4_SOURCE_LIMIT:
        raise HTTPException(422, f"最多可选择 {V4_SOURCE_LIMIT} 份教学资料")
    title, goal = (body.title or "").strip(), (body.goal or "").strip()
    validate_subject(db, body.subject_id)
    subject = db.scalar(select(Subject.name).where(
        Subject.id == body.subject_id, Subject.user_id == user_id,
    )) if body.subject_id else None
    documents = v4_documents(db, user_id, requested, spec.focus_constraints.chapter_ids, body.subject_id,
                             expand_chapters=True)
    document_ids = [row.id for row in documents]
    original_scope = v4_scope_version(documents)
    if not (title or goal or document_ids):
        raise HTTPException(422, "请提供课程标题、学习目标或至少一份资料")
    candidate_count = 0
    if document_ids:
        search_wide = spec.pace == "adaptive" or spec.target_lessons > LIGHTWEIGHT_LESSONS
        query = " ".join((goal or title, *spec.focus_constraints.tags, spec.focus_constraints.notes))
        topics, introductions = course_topics(db, user_id, document_ids, query, rank=False, diversify=True,
                                              topic_limit=GLOBAL_TOPIC_LIMIT if search_wide else 12)
        candidate_count = len(topics)
        spec = resolve_adaptive_spec(spec, candidate_count, goal or title)
        wide = spec.target_lessons > LIGHTWEIGHT_LESSONS
        sources, hits = outline_sources(topics if wide else topics[:12], compact=True, wide=wide)
        if not sources:
            raise HTTPException(422, "所选资料缺少可用于规划的正文")
        courses._detach_hits(db, hits)
    else:
        sources, hits, introductions = [], [], []
    db.commit()
    # Leave time to save a local plan if the topic planner times out.
    planning_deadline = deadline if document_ids else deadline - min(4.0, time_left(deadline) / 4)
    degraded = False
    try:
        outline = outline_v4(
            title=title, goal=goal, spec=spec, subject=subject, sources=sources,
            introductions=introductions, model=get_course_writer, deadline=planning_deadline,
        )
    except (TimeoutError, TimeoutException, APITimeoutError):
        if document_ids:
            raise
        time_left(deadline)
        outline = topic_draft(title or goal, spec.target_lessons)
        degraded = True
    return _write_outline(db, body, spec, user_id, title, goal, document_ids, original_scope, outline, hits, deadline,
                          on_write, candidate_count=candidate_count, degraded=degraded)


def create_v4_detail(engine, body, deadline, *, on_write=None):
    """Own this session even if the HTTP handler reaches its wall-clock timeout."""
    user_id = current_user_id()
    with engine.connect() as connection, Session(connection, expire_on_commit=False) as db:
        try:
            time_left(deadline)
            existing = courses._existing_course(db, user_id, body.request_id)
            if existing is not None:
                return courses.course_detail(db, existing)
            with heavy_work_slot(COURSE_WORK):
                return _plan_and_save(db, body, user_id, deadline, on_write)
        except (IntegrityError, HeavyWorkBusy):
            db.rollback()
            existing = courses._existing_course(db, user_id, body.request_id)
            if existing is None:
                raise
            return courses.course_detail(db, existing)
        except (TimeoutError, TimeoutException, APITimeoutError) as exc:
            raise CourseGenerationTimeout("课程大纲生成超时，请使用原请求重试") from exc
        except OperationalError as exc:
            if "locked" in str(exc.orig).lower() or "busy" in str(exc.orig).lower():
                raise CourseGenerationTimeout("课程大纲写入超时，请使用原请求重试") from exc
            raise
        except LLMNotConfigured as exc:
            raise HTTPException(503, "课程大纲模型尚未配置") from exc
        except (LLMError, ValueError) as exc:
            time_left(deadline)
            raise HTTPException(502, "课程大纲未通过校验，请重试") from exc
