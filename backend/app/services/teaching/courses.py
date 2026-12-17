"""S2 课程服务：大纲/讲义生成、练习编排、课时状态与进度计算。

生成阶段只做检索与模型调用，全部数据库写入集中在最后一次事务里：
任何一步失败（模型异常、JSON 不合法、课时数量不一致、内容为空）都不会留下课程记录。
"""

from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, load_only

from ..platform.auth_context import current_user_id
from ...llm import get_course_writer, get_llm
from ...models import Chunk, Course, CourseLesson, LectureBlock, Question, Quiz, QuizAttempt, Subject, now
from ...schemas import (
    CourseDetail, CourseGenerateIn, CourseLessonOut, CourseOut, CourseProgress,
    NextLesson,
)
from ...schemas.course_generation import CourseLessonGenerationOut, CourseV4Detail, CourseV4Out
from ..materials.documents import validate_documents, validate_subject
from . import exam_mode
from .course_evidence import (
    course_topics, grounded_reading_draft, lesson_sources, outline_sources, validate_sources,
)
from .course_generation import CourseGenerationTimeout, course_generation, lesson_generation, time_left
from .course_planning import GROUNDED_BOUNDARY, grounded_outline, lesson_count_for, write_lessons
from .quiz import generate_questions
from ..materials.retrieval import Hit, retrieve

EXERCISE_COUNT = 4
EXERCISE_TYPES = ("single_choice", "true_false")
COURSE_LIMIT = 200
STATUSES = ("completed", "in_progress", "not_started", "needs_review")


def _write_transaction(db: Session) -> None:
    """SQLite 在复核之前占用写锁，复核与落库之间不允许归档/删除插入。"""
    db.commit()
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))


def _detach_hits(db: Session, hits) -> None:
    # Session 默认 commit 会使 ORM 过期，提示词读取过期片段会重新开启事务。
    for chunk in {hit.chunk for hit in hits}:
        if chunk in db:
            db.expunge(chunk)


def _existing_course(db: Session, user_id: str, request_id: str | None) -> Course | None:
    if request_id is None:
        return None
    return db.scalar(select(Course).where(
        Course.user_id == user_id, Course.request_id == request_id,
    ).execution_options(populate_existing=True))


def _touch(course: Course) -> None:
    # 连续请求可能落在同一个系统时钟刻度，显式修订号保证课时写入也参与乐观锁。
    course.updated_at = now()
    course.stable_version += 1


def lesson_minutes(duration_hours: int, count: int) -> int:
    return max(15, round(int(duration_hours) * 60 / max(1, count)))


def _guard_tool_write(db: Session, deadline: float | None) -> None:
    if deadline is not None:
        exam_mode.lock(db)
        if exam_mode.active_for(db) is not None:
            raise HTTPException(403, "考试进行中，暂不建课")
        time_left(deadline)


def generate_course(db: Session, body: CourseGenerateIn, *, title: str | None = None,
                    deadline: float | None = None, allow_reading_draft: bool = False) -> Course:
    """资料 + 目标 → 课程与全部课时；失败不落库。"""
    user_id = current_user_id()
    existing = _existing_course(db, user_id, body.request_id)
    if existing is not None:
        return existing
    document_ids = list(dict.fromkeys(body.document_ids))
    goal = (body.goal or "").strip()
    title = (title or "").strip()
    if not document_ids:
        if not (title or goal):
            raise HTTPException(422, "请提供课程标题、学习目标或至少一份资料")
        from .course_bootstrap import CourseBootstrapIn, bootstrap_course

        detail = bootstrap_course(db, CourseBootstrapIn(
            title=title or goal[:200], goal=goal, subject_id=body.subject_id,
            duration_hours=body.duration_hours, learner_level=body.learner_level, request_id=body.request_id,
        ), deadline=deadline, general=True)
        return db.get(Course, detail.id)

    with course_generation(db, deadline) as expires:
        return _generate_grounded_course(db, body, user_id, document_ids, goal, title,
                                         deadline=expires, from_tool=deadline is not None,
                                         allow_draft=allow_reading_draft or deadline is not None)


def _generate_grounded_course(db: Session, body: CourseGenerateIn, user_id: str,
                             document_ids: list[str], goal: str, title: str, *,
                             deadline: float, from_tool: bool, allow_draft: bool) -> Course:
    validate_documents(db, document_ids)
    validate_subject(db, body.subject_id)
    subject_name = db.scalar(select(Subject.name).where(
        Subject.id == body.subject_id, Subject.user_id == user_id,
    )) if body.subject_id else None
    topics, introductions = course_topics(db, user_id, document_ids, goal or title)
    sources, hits = outline_sources(topics)
    _detach_hits(db, [excerpt.hit for topic in topics for excerpt in topic.excerpts])
    db.commit()

    draft = False
    coverage_gaps = []
    requested_count = lesson_count_for(body.duration_hours)
    generating_deadline = deadline - (5 if allow_draft else 0)
    try:
        outline = grounded_outline(
            title=title, goal=goal, learner_level=body.learner_level, duration_hours=body.duration_hours,
            subject=subject_name, sources=sources, introductions=introductions, primary=get_llm,
            recovery=get_course_writer, deadline=generating_deadline,
        )
        per_lesson, retrieved_hits = lesson_sources(db, user_id, document_ids, outline.lessons, topics)
        _detach_hits(db, retrieved_hits)
        db.commit()
        hits.extend(retrieved_hits)
        items = write_lessons(
            outline, per_lesson, goal, body.learner_level, primary=get_course_writer,
            recovery=get_course_writer, deadline=generating_deadline, allow_snap=allow_draft,
        )
        evidence = [item.evidence for item in items]
        coverage_gaps.extend(outline.coverage_gaps)
    except (HTTPException, CourseGenerationTimeout) as exc:
        if not allow_draft or (isinstance(exc, HTTPException) and exc.status_code not in {502, 503}):
            raise
        originals = list({source["topic_id"]: source for source in reversed(sources)}.values())[::-1]
        outline, items, evidence = grounded_reading_draft(
            hits, originals, goal, title, subject_name, requested_count,
        )
        draft = True
        coverage_gaps.append("完整讲义未通过生成与质量检查，目前提供资料阅读草稿。")
    if len(items) < requested_count:
        coverage_gaps.append(f"所选资料与学习目标可支持 {len(items)} 节，学时原可安排最多 {requested_count} 节。")
    minutes = lesson_minutes(body.duration_hours, len(items))
    title = title or outline.title.strip()
    if not title:
        raise HTTPException(422, "课程内容不足，请重试")
    course = Course(
        request_id=body.request_id,
        user_id=user_id, title=title[:200], description=outline.description.strip(),
        subject_id=body.subject_id, source_document_ids=document_ids,
        goal=goal or None, total_lessons=len(items), status="draft",
        bootstrap_meta={"lesson_evidence": evidence, "scope_boundary": GROUNDED_BOUNDARY,
                        "coverage_gaps": coverage_gaps, "duration_hours": body.duration_hours,
                        **({"learner_level": body.learner_level} if body.learner_level else {}),
                        **({"degraded": True, "partial_fallback": True} if draft else {})},
    )
    try:
        time_left(deadline)
        _write_transaction(db)
        _guard_tool_write(db, deadline if from_tool else None)
        existing = _existing_course(db, user_id, body.request_id)
        if existing is not None:
            db.commit()
            return existing
        validate_sources(db, document_ids, hits, user_id)
        validate_subject(db, body.subject_id)
        db.add(course)
        db.flush()
        for item in items:
            db.add(CourseLesson(
                user_id=user_id, course_id=course.id, order_index=item.order_index,
                title=item.title, objectives=item.objectives,
                content_md=item.content_md, status="not_started", quiz_id=None,
                estimated_minutes=minutes,
            ))
        db.flush()
        time_left(deadline)
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = _existing_course(db, user_id, body.request_id)
        if existing is not None:
            return existing
        raise
    except Exception:
        db.rollback()
        raise
    db.refresh(course)
    return course


def course_lessons(db: Session, course: Course) -> list[CourseLesson]:
    return list(db.scalars(select(CourseLesson).where(
        CourseLesson.course_id == course.id, CourseLesson.user_id == course.user_id,
    ).order_by(CourseLesson.order_index, CourseLesson.created_at, CourseLesson.id)))


def lesson_for(db: Session, course: Course, lesson_id: str) -> CourseLesson:
    """课时必须同时属于该课程与当前用户，避免跨课程/跨用户 ID 越权。"""
    lesson = db.scalar(select(CourseLesson).where(
        CourseLesson.id == lesson_id, CourseLesson.course_id == course.id,
        CourseLesson.user_id == course.user_id,
    ))
    if lesson is None:
        raise HTTPException(404, "未找到指定记录")
    return lesson


def scoped_lesson_blocks(db: Session, course: Course, lesson: CourseLesson) -> list[LectureBlock]:
    return list(db.scalars(select(LectureBlock).where(
        LectureBlock.lesson_id == lesson.id, LectureBlock.course_id == course.id,
    ).order_by(LectureBlock.order_index, LectureBlock.created_at, LectureBlock.id)))


def require_ready(lesson: CourseLesson) -> None:
    if lesson.gen_status != "ready":
        raise HTTPException(409, {"code": "LESSON_NOT_READY", "lesson": lesson_generation(lesson).model_dump()})


def require_legacy_authoring(course: Course) -> None:
    if course.engine_version == 4:
        raise HTTPException(409, {"code": "V4_AUTHORING_UNAVAILABLE", "message": "此操作适用于旧版课程"})


def course_status(lessons: list[CourseLesson]) -> str:
    if lessons and all(item.status == "completed" for item in lessons):
        return "completed"
    if any(item.status != "not_started" for item in lessons):
        return "active"
    return "draft"


def next_lesson(lessons: list[CourseLesson]) -> CourseLesson | None:
    """优先回到进行中/需复习的课时，否则按顺序取第一课未开始的。"""
    for status in ("in_progress", "needs_review", "not_started"):
        for lesson in lessons:
            if lesson.status == status and lesson.gen_status == "ready":
                return lesson
    return None


def compute_progress(course: Course, lessons: list[CourseLesson]) -> CourseProgress:
    total = len(lessons)
    counts = {status: sum(1 for item in lessons if item.status == status) for status in STATUSES}
    following = next_lesson(lessons)
    return CourseProgress(
        stable_version=course.stable_version,
        course_id=course.id, total=total, percent=round(counts["completed"] / total * 100, 1)
        if total else 0.0, status=course_status(lessons),
        next_lesson=NextLesson(
            id=following.id, order_index=following.order_index,
            title=following.title, status=following.status,
        ) if following else None,
        **counts,
    )


GROUNDING_NOTICES = {
    "outline_only": "基于目录大纲/教材书名与通用学科知识讲授，未核对教材原文，禁止编造教材页码，可随时补拍本节书页升级为精讲。",
    "exam_reverse": "基于历年真题反推考纲与通用学科知识讲授，未核对教材原文，禁止编造教材页码，可随时补拍本节书页升级为精讲。",
    "hybrid": "基于教材目录体系与历年真题考频权重叠加讲授，未挂载的正文小节使用通用学科知识，禁止编造教材页码，可随时补拍本节书页。",
}


def grounding_notice_for(mode: str | None) -> str | None:
    return GROUNDING_NOTICES.get(mode or "grounded")


def _course_out(course: Course, lessons: list[CourseLesson], subject_name: str | None) -> CourseOut:
    completed = sum(1 for item in lessons if item.status == "completed")
    g_mode = getattr(course, "grounding_mode", None) or "grounded"
    result = CourseOut(
        stable_version=course.stable_version, progress=compute_progress(course, lessons),
        id=course.id, title=course.title, description=course.description,
        subject_id=course.subject_id, subject_name=subject_name,
        source_document_ids=list(course.source_document_ids or []), goal=course.goal,
        total_lessons=len(lessons), completed_lessons=completed,
        percent=round(completed / len(lessons) * 100, 1) if lessons else 0.0,
        status=course_status(lessons),
        grounding_mode=g_mode,
        grounding_notice=grounding_notice_for(g_mode),
        bootstrap_meta=dict(getattr(course, "bootstrap_meta", None) or {}),
        created_at=course.created_at,
        updated_at=course.updated_at,
    )
    if course.engine_version == 4:
        return CourseV4Out(**result.model_dump(), engine_version=4, course_spec=course.course_spec,
                           generation_version=course.generation_version)
    return result


def course_out(db: Session, course: Course, lessons: list[CourseLesson] | None = None) -> CourseOut:
    lessons = course_lessons(db, course) if lessons is None else lessons
    subject_name = db.scalar(select(Subject.name).where(
        Subject.id == course.subject_id, Subject.user_id == course.user_id,
    )) if course.subject_id else None
    return _course_out(course, lessons, subject_name)


def course_detail(db: Session, course: Course) -> CourseDetail:
    lessons = course_lessons(db, course)
    current = compute_progress(course, lessons)
    model = CourseV4Detail if course.engine_version == 4 else CourseDetail
    from ..knowledge.mastery_map import LearningDecisionService
    return model(
        active_weaknesses=LearningDecisionService(db, course.subject_id, course.id).active_weaknesses if course.subject_id else [],
        **course_out(db, course, lessons).model_dump(),
        lessons=[lesson_out(item, current, include_generation=course.engine_version == 4) for item in lessons],
    )


def lesson_out(lesson: CourseLesson, current: CourseProgress, *, include_generation=False) -> CourseLessonOut:
    g_mode = getattr(lesson, "grounding_mode", None) or "grounded"
    result = CourseLessonOut.model_validate(lesson).model_copy(update={
        "stable_version": current.stable_version, "progress": current,
        "grounding_mode": g_mode, "grounding_notice": grounding_notice_for(g_mode),
        "question_types": list(getattr(lesson, "question_types", None) or []),
        "attached_document_ids": list(getattr(lesson, "attached_document_ids", None) or []),
    })
    if include_generation:
        from ...schemas.course_generation import lesson_plan_chapter

        return CourseLessonGenerationOut(**result.model_dump(), generation=lesson_generation(lesson),
                                         chapter=lesson_plan_chapter(lesson.gen_plan))
    return result


def lesson_detail(db, course, lesson_id):
    lesson = lesson_for(db, course, lesson_id)
    result = lesson_out(lesson, progress(db, course), include_generation=True)
    if course.engine_version == 4 and lesson.gen_status == "ready":
        from .lecture_blocks import read_blocks

        result.lecture_blocks = read_blocks(db, course, lesson) or None
    return result


def course_list(db: Session, limit: int = COURSE_LIMIT, after: str | None = None) -> list[CourseOut]:
    user_id = current_user_id()
    query = select(Course).where(Course.user_id == user_id)
    if after:
        anchor = db.scalar(select(Course).where(Course.id == after, Course.user_id == user_id))
        if anchor is None:
            raise HTTPException(409, "分页位置已失效，请刷新课程列表")
        query = query.where(or_(Course.created_at < anchor.created_at,
                               (Course.created_at == anchor.created_at) & (Course.id < anchor.id)))
    courses = list(db.scalars(query.order_by(
        Course.created_at.desc(), Course.id.desc()).limit(limit)))
    if not courses:
        return []
    grouped: dict[str, list[CourseLesson]] = {}
    for lesson in db.scalars(select(CourseLesson).where(
        CourseLesson.course_id.in_([course.id for course in courses]),
        CourseLesson.user_id == user_id,
    ).order_by(CourseLesson.order_index, CourseLesson.created_at, CourseLesson.id)):
        grouped.setdefault(lesson.course_id, []).append(lesson)
    subject_ids = {course.subject_id for course in courses if course.subject_id}
    subjects = dict(db.execute(select(Subject.id, Subject.name).where(
        Subject.id.in_(subject_ids), Subject.user_id == user_id,
    )).all()) if subject_ids else {}
    return [_course_out(course, grouped.get(course.id, []), subjects.get(course.subject_id))
            for course in courses]


def course_page(db: Session, limit: int, after: str | None):
    items = course_list(db, limit + 1, after)
    has_more = len(items) > limit
    items = items[:limit]
    total = db.scalar(select(func.count()).select_from(Course).where(
        Course.user_id == current_user_id()))
    return {"items": items, "total": total, "has_more": has_more,
            "next_cursor": items[-1].id if has_more else None}


def update_course(db: Session, course: Course, body) -> CourseOut:
    if body.title is not None:
        title = body.title.strip()
        if not title:
            raise HTTPException(422, "课程标题不能为空")
        course.title = title
    if body.description is not None:
        course.description = body.description.strip()
    if body.goal is not None:
        course.goal = body.goal.strip() or None
    _touch(course)
    db.commit()
    db.refresh(course)
    return course_out(db, course)


def mark_course_quizzes(db, course, lesson=None):
    """Keep pre-v4.1 practice scoped when the last lesson link is removed."""
    if course.engine_version != 4 or (lesson is not None and not lesson.quiz_id):
        return
    linked = select(CourseLesson.quiz_id).where(
        CourseLesson.user_id == course.user_id, CourseLesson.course_id == course.id,
    )
    if lesson is not None:
        linked = linked.where(CourseLesson.id == lesson.id)
    db.execute(update(Quiz).where(
        Quiz.user_id == course.user_id, Quiz.id.in_(linked), Quiz.activity_kind.is_(None),
    ).values(activity_kind="formative"))


def update_lesson(db: Session, course: Course, lesson: CourseLesson, body) -> CourseLessonOut:
    require_ready(lesson)
    changed = any(getattr(body, field) is not None and getattr(body, field) != getattr(lesson, field)
                  for field in ("title", "objectives", "content_md"))
    if body.title is not None:
        title = body.title.strip()
        if not title:
            raise HTTPException(422, "课时标题不能为空")
        lesson.title = title
    if body.objectives is not None:
        lesson.objectives = [value.strip() for value in body.objectives if value.strip()]
    if body.content_md is not None:
        lesson.content_md = body.content_md
    if changed:
        # 修改教学范围后需按新内容出题，旧卷与作答记录仍可单独访问。
        mark_course_quizzes(db, course, lesson)
        lesson.quiz_id = None
    _touch(course)
    db.commit()
    db.refresh(lesson)
    return lesson_out(lesson, progress(db, course))


def _check_version(course: Course, expected_version: int | None) -> None:
    if expected_version is not None and course.stable_version != expected_version:
        raise HTTPException(409, "课程版本已更新，请刷新后重试")


def start_lesson(db: Session, course: Course, lesson: CourseLesson,
                 expected_version: int | None = None) -> tuple[CourseLesson, CourseProgress]:
    require_ready(lesson)
    _check_version(course, expected_version)
    lessons = course_lessons(db, course)
    if lesson.status != "not_started":
        return lesson, compute_progress(course, lessons)
    lesson.status = "in_progress"
    course.status = course_status(lessons)
    _touch(course)
    db.commit()
    db.refresh(lesson)
    return lesson, compute_progress(course, lessons)


def complete_lesson(db: Session, course: Course, lesson: CourseLesson,
                    score: float | None, *, mastered: bool = False,
                    self_completed: bool = False,
                    expected_version: int | None = None) -> tuple[CourseLesson, CourseProgress]:
    """低分（<60）标记需复习；再次完成且达标后转为已完成并计入进度。"""
    require_ready(lesson)
    _check_version(course, expected_version)
    lessons = course_lessons(db, course)
    attempt = db.scalar(select(QuizAttempt).join(Quiz).where(
        QuizAttempt.quiz_id == lesson.quiz_id, QuizAttempt.user_id == course.user_id,
        QuizAttempt.status == "submitted",
        Quiz.user_id == course.user_id,
    ).order_by(QuizAttempt.submitted_at.desc(), QuizAttempt.id.desc()).limit(1))
    if attempt is None and not mastered and not self_completed:
        raise HTTPException(409, "请先提交当前练习，或显式确认自主完成（自评）")
    # 客户端分数不参与完成判断；有本人的当前卷成绩时始终优先使用。
    score = attempt.score if attempt is not None else None
    if mastered:
        lesson.status = "completed"
    else:
        lesson.status = "needs_review" if score is not None and score < 60 else "completed"
    course.status = course_status(lessons)
    _touch(course)
    db.commit()
    db.refresh(lesson)
    return lesson, compute_progress(course, lessons)


def progress(db: Session, course: Course) -> CourseProgress:
    lessons = list(db.scalars(select(CourseLesson).where(
        CourseLesson.course_id == course.id, CourseLesson.user_id == course.user_id,
    ).options(load_only(
        CourseLesson.id, CourseLesson.order_index, CourseLesson.title, CourseLesson.status, CourseLesson.gen_status,
    )).order_by(CourseLesson.order_index, CourseLesson.created_at, CourseLesson.id)))
    return compute_progress(course, lessons)


def _exercise_sources(lesson: CourseLesson, hits: list[Hit]) -> list[Hit]:
    """讲义作为本次生成的额外来源，不写入或冒充资料库中的原文片段。"""
    sources = list(hits)
    if lesson.content_md and lesson.content_md.strip():
        # 题目出处外键仍关联课程资料；标题/定位明确标注这是课时讲义。
        # 此临时 Chunk 不加入 Session，资料变更复核只使用真实检索 hits。
        sources.append(Hit(
            chunk=Chunk(document_id=hits[0].chunk.document_id if hits else lesson.id, text=lesson.content_md,
                        locator=f"第 {lesson.order_index} 课时讲义：{lesson.title}"),
            document_title=f"课时讲义 · {lesson.title}",
        ))
    return sources


def generate_exercise(db: Session, course: Course, lesson: CourseLesson,
                      regenerate: bool = False, expected_quiz_id: str | None = None) -> Quiz:
    """复用 quiz 服务出 4 题并保存 quiz_id；失败不留下半套题目。"""
    require_ready(lesson)
    if lesson.quiz_id and not regenerate:
        return _lesson_quiz(db, course, lesson)
    if regenerate and (expected_quiz_id is None or expected_quiz_id != lesson.quiz_id):
        raise HTTPException(409, "练习已替换，请读取当前练习确认上次结果")
    course_id, lesson_id, user_id = course.id, lesson.id, course.user_id
    version = course.stable_version
    title = f"{course.title} · {lesson.title} 练习"
    document_ids = [value for value in (course.source_document_ids or []) if isinstance(value, str)]
    query = " ".join([lesson.title] + [str(item) for item in (lesson.objectives or [])])
    scope = ({"strict_document_scope": True, "safe_chunks_only": True, "include_answer_keys": False,
              "user_id": user_id, "cloud_allowed": False} if course.engine_version == 4 else {})
    hits = retrieve(db, query, document_ids, k=8, **scope) if document_ids else []
    retrieval_fallback = not hits
    if not hits and document_ids:
        hits = retrieve(db, "", document_ids, k=8, **scope)
    generation_sources = _exercise_sources(lesson, hits)
    if not generation_sources or (document_ids and not hits):
        raise HTTPException(422, "课程资料不可用，无法生成练习，请先重新导入资料")
    payload = {"document_ids": document_ids or [lesson.id], "count": EXERCISE_COUNT,
               "types": list(EXERCISE_TYPES), "difficulty": "medium",
               "course_goal": course.goal or "", "lesson_title": lesson.title,
               "lesson_objectives": list(lesson.objectives or []),
               "lesson_content_md": lesson.content_md,
               "retrieval_fallback": retrieval_fallback,
               "scope_instruction": "仅考查本课教学内容与目标，允许引用 sources 中的检索片段或本课讲义"}
    if course.engine_version == 4 and lesson.gen_plan:
        payload["lesson_topics"] = lesson.gen_plan.get("knowledge_points", [])[:8]
        payload["scope_instruction"] += "。客观题题干自然点明所考的一个 lesson_topics 主题，避免直接给出答案。"
    _detach_hits(db, hits)
    db.commit()
    generated = generate_questions(payload, generation_sources)
    if not 3 <= len(generated) <= 5:
        raise HTTPException(502, "练习题目数量不足，请重新生成")
    try:
        _write_transaction(db)
        course = db.scalar(select(Course).where(
            Course.id == course_id, Course.user_id == user_id,
        ).execution_options(populate_existing=True).with_for_update())
        if course is None:
            raise HTTPException(404, "未找到指定记录")
        lesson = db.scalar(select(CourseLesson).where(
            CourseLesson.id == lesson_id, CourseLesson.course_id == course_id,
            CourseLesson.user_id == user_id,
        ).execution_options(populate_existing=True))
        if lesson is None:
            raise HTTPException(404, "未找到指定记录")
        if lesson.quiz_id and not regenerate:
            quiz = _lesson_quiz(db, course, lesson)
            db.commit()
            return quiz
        if regenerate and lesson.quiz_id != expected_quiz_id:
            raise HTTPException(409, "练习已替换，请读取当前练习确认上次结果")
        if course.stable_version != version:
            raise HTTPException(409, "课程在生成期间发生变化，请重试")
        validate_sources(db, document_ids, hits, user_id)
        quiz = Quiz(user_id=user_id, title=title, document_ids=document_ids)
        if course.engine_version == 4:
            quiz.activity_kind = "formative"
        db.add(quiz)
        db.flush()
        for ordinal, item in enumerate(generated, 1):
            values = item.model_dump()
            if values["source_document_id"] == lesson.id and not document_ids:
                values["source_document_id"] = None  # 课时讲义的临时标识不是资料库外键。
            db.add(Question(user_id=course.user_id, quiz_id=quiz.id, ordinal=ordinal, **values))
        mark_course_quizzes(db, course, lesson)
        lesson.quiz_id = quiz.id
        _touch(course)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(quiz)
    return quiz


def _lesson_quiz(db: Session, course: Course, lesson: CourseLesson) -> Quiz:
    quiz = db.scalar(select(Quiz).where(Quiz.id == lesson.quiz_id, Quiz.user_id == course.user_id))
    if quiz is None:
        raise HTTPException(404, "未找到课时练习")
    return quiz


def delete_course(db: Session, course: Course) -> None:
    """删除课程与课时；quiz、知识点、资料一律保留。"""
    mark_course_quizzes(db, course)
    db.execute(delete(CourseLesson).where(
        CourseLesson.course_id == course.id, CourseLesson.user_id == course.user_id,
    ))
    db.delete(course)
    db.commit()
