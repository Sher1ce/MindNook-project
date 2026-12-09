"""S2 课程服务：大纲/讲义生成、练习编排、课时状态与进度计算。

生成阶段只做检索与模型调用，全部数据库写入集中在最后一次事务里：
任何一步失败（模型异常、JSON 不合法、课时数量不一致、内容为空）都不会留下课程记录。
"""
import json

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...models.curation_models import active_chunk
from ..platform.auth_context import current_user_id
from ...llm import LLMError, get_llm
from ...models import Chunk, Course, CourseLesson, Document, Question, Quiz, QuizAttempt, Subject, now
from ...schemas import (
    CourseDetail, CourseGenerateIn, CourseLessonOut, CourseOut, CourseProgress,
    CourseOutline, GeneratedCourseLessons, NextLesson,
)
from ..platform import prompts
from ..materials.documents import validate_documents, validate_subject
from . import exam_mode
from .course_generation import course_generation, time_left
from .quiz import generate_questions
from ..materials.retrieval import Hit, retrieve

LESSON_MIN, LESSON_MAX = 4, 8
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
        db.expunge(chunk)


def _validate_sources(db: Session, document_ids, hits, user_id) -> None:
    documents = set(db.scalars(select(Document.id).where(
        Document.id.in_(document_ids), Document.user_id == user_id,
        Document.status == "ready",
    )))
    expected = {(hit.chunk.id, hit.chunk.document_id, hit.chunk.text,
                 hit.chunk.heading, hit.chunk.locator) for hit in hits}
    actual = set(db.execute(select(
        Chunk.id, Chunk.document_id, Chunk.text, Chunk.heading, Chunk.locator,
    ).where(active_chunk(), Chunk.id.in_([hit.chunk.id for hit in hits]), Chunk.user_id == user_id)))
    if documents != set(document_ids) or actual != expected:
        raise HTTPException(409, "课程资料在生成期间发生变化，请重新生成")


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


def lesson_count_for(duration_hours: int) -> int:
    """4/8/12 学时分别规划 4/6/8 课，其余学时落在 4-8 区间内。"""
    count = LESSON_MIN + 2 * ((int(duration_hours) - 4) // 4)
    return max(LESSON_MIN, min(LESSON_MAX, count))


def lesson_minutes(duration_hours: int, count: int) -> int:
    return max(15, round(int(duration_hours) * 60 / max(1, count)))


def _json_object(content: str) -> dict:
    """课程生成统一返回 JSON 对象；拒绝数组或标量，避免把异常当成功。"""
    data = json.loads(content)
    if isinstance(data, dict):
        return data
    raise ValueError("生成内容不是 JSON 对象")


def _generate(llm, prompt: str, payload: dict, hits, model, message: str, validate, *, deadline, retry_format):
    """一次 JSON 生成 + 一次格式重试；最终失败抛中文 502，绝不写库。"""
    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": prompts.generation_message(payload, hits)},
    ]
    attempts = 2 if retry_format else 1
    for attempt in range(attempts):
        try:
            content = llm.chat_once(messages, json_mode=True, max_tokens=6000, timeout=time_left(deadline))
        except LLMError:
            time_left(deadline)
            raise
        try:
            result = model.model_validate(_json_object(content))
            validate(result)
            return result
        except (ValidationError, ValueError, TypeError):
            if attempt == attempts - 1:
                raise HTTPException(502, message)
            messages.extend([{"role": "assistant", "content": content}, prompts.retry_message()])


def _guard_tool_write(db: Session, deadline: float | None) -> None:
    if deadline is not None:
        exam_mode.lock(db)
        if exam_mode.active_for(db) is not None:
            raise HTTPException(403, "考试进行中，暂不建课")
        time_left(deadline)


def generate_course(db: Session, body: CourseGenerateIn, *, title: str | None = None,
                    deadline: float | None = None) -> Course:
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
            duration_hours=body.duration_hours, request_id=body.request_id,
        ), deadline=deadline, general=True)
        return db.get(Course, detail.id)

    with course_generation(db, deadline) as expires:
        return _generate_grounded_course(db, body, user_id, document_ids, goal, title,
                                         deadline=expires, from_tool=deadline is not None)


def _generate_grounded_course(db: Session, body: CourseGenerateIn, user_id: str,
                             document_ids: list[str], goal: str, title: str, *,
                             deadline: float, from_tool: bool) -> Course:
    validate_documents(db, document_ids)
    validate_subject(db, body.subject_id)
    subject_name = None
    if body.subject_id:
        subject_name = db.scalar(select(Subject.name).where(
            Subject.id == body.subject_id, Subject.user_id == user_id,
        ))
    # 复用检索服务：先按学习目标取相关片段，目标为空或未命中时退回资料前若干片段。
    hits = retrieve(db, goal, document_ids, k=24)
    if not hits:
        hits = retrieve(db, "", document_ids, k=24)
    if not hits:
        raise HTTPException(422, "所选资料没有可用正文，请先导入能解析的文档")
    # 结束只读事务，模型调用期间不持有数据库连接/锁。
    _detach_hits(db, hits)
    db.commit()

    llm = get_llm()
    count = lesson_count_for(body.duration_hours)
    def validate_outline(value):
        if len(value.lessons) != count:
            raise ValueError("大纲课时数与请求不一致")

    outline = _generate(
        llm, prompts.COURSE_OUTLINE,
        {"goal": goal, "duration_hours": body.duration_hours, "lesson_count": count,
         "subject": subject_name or "", **({"title": title} if title else {})},
        hits, CourseOutline, "课程大纲生成失败，请重试", validate_outline,
        deadline=deadline, retry_format=not from_tool,
    )
    def validate_content(value):
        items = sorted(value.lessons, key=lambda item: item.order_index)
        if [item.order_index for item in items] != list(range(1, count + 1)):
            raise ValueError("课时序号必须完整且唯一")
        if any(item.title.strip() != planned.title.strip()
               for item, planned in zip(items, outline.lessons)):
            raise ValueError("课时标题与大纲不一致")

    generated = _generate(
        llm, prompts.COURSE_CONTENT,
        {"course_title": outline.title, "goal": goal,
         "lessons": [{"order_index": index, "title": item.title}
                     for index, item in enumerate(outline.lessons, 1)]},
        hits, GeneratedCourseLessons, "课时内容生成失败，请重试", validate_content,
        deadline=deadline, retry_format=not from_tool,
    )
    if len(generated.lessons) != len(outline.lessons):
        raise HTTPException(502, "课时内容与大纲不一致，请重试")
    items = generated.lessons
    if sorted(item.order_index for item in items) == list(range(1, len(items) + 1)):
        items = sorted(items, key=lambda item: item.order_index)
    minutes = lesson_minutes(body.duration_hours, len(outline.lessons))
    title = title or outline.title.strip()
    if not title:
        raise HTTPException(422, "课程内容不足，请重试")
    course = Course(
        request_id=body.request_id,
        user_id=user_id, title=title, description=outline.description.strip(),
        subject_id=body.subject_id, source_document_ids=document_ids,
        goal=goal or None, total_lessons=len(outline.lessons), status="draft",
    )
    try:
        time_left(deadline)
        _write_transaction(db)
        _guard_tool_write(db, deadline if from_tool else None)
        existing = _existing_course(db, user_id, body.request_id)
        if existing is not None:
            db.commit()
            return existing
        _validate_sources(db, document_ids, hits, user_id)
        validate_subject(db, body.subject_id)
        db.add(course)
        db.flush()
        for index, (planned, item) in enumerate(zip(outline.lessons, items), 1):
            objectives = [str(value).strip() for value in item.objectives if str(value).strip()]
            content = item.content_md.strip()
            lesson_title = item.title.strip() or planned.title.strip()
            if not objectives or not content or not lesson_title:
                # 内容不足时回滚整个事务，前面已 flush 的课程也不会留下。
                raise HTTPException(422, "课时内容不足，请重试")
            db.add(CourseLesson(
                user_id=user_id, course_id=course.id, order_index=index,
                title=lesson_title, objectives=objectives,
                content_md=content, status="not_started", quiz_id=None,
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
            if lesson.status == status:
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
    return CourseOut(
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


def course_out(db: Session, course: Course, lessons: list[CourseLesson] | None = None) -> CourseOut:
    lessons = course_lessons(db, course) if lessons is None else lessons
    subject_name = db.scalar(select(Subject.name).where(
        Subject.id == course.subject_id, Subject.user_id == course.user_id,
    )) if course.subject_id else None
    return _course_out(course, lessons, subject_name)


def course_detail(db: Session, course: Course) -> CourseDetail:
    lessons = course_lessons(db, course)
    current = compute_progress(course, lessons)
    return CourseDetail(
        **course_out(db, course, lessons).model_dump(),
        lessons=[lesson_out(item, current) for item in lessons],
    )


def lesson_out(lesson: CourseLesson, current: CourseProgress) -> CourseLessonOut:
    g_mode = getattr(lesson, "grounding_mode", None) or "grounded"
    return CourseLessonOut.model_validate(lesson).model_copy(update={
        "stable_version": current.stable_version, "progress": current,
        "grounding_mode": g_mode, "grounding_notice": grounding_notice_for(g_mode),
        "question_types": list(getattr(lesson, "question_types", None) or []),
        "attached_document_ids": list(getattr(lesson, "attached_document_ids", None) or []),
    })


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


def update_lesson(db: Session, course: Course, lesson: CourseLesson, body) -> CourseLessonOut:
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
    return compute_progress(course, course_lessons(db, course))


def _exercise_sources(lesson: CourseLesson, hits: list[Hit]) -> list[Hit]:
    """讲义作为本次生成的额外来源，不写入或冒充资料库中的原文片段。"""
    sources = list(hits)
    if lesson.content_md and lesson.content_md.strip():
        # 题目出处外键仍关联课程资料；标题/定位明确标注这是课时讲义。
        # 此临时 Chunk 不加入 Session，资料变更复核只使用真实检索 hits。
        sources.append(Hit(
            chunk=Chunk(document_id=hits[0].chunk.document_id, text=lesson.content_md,
                        locator=f"第 {lesson.order_index} 课时讲义：{lesson.title}"),
            document_title=f"课时讲义 · {lesson.title}",
        ))
    return sources


def generate_exercise(db: Session, course: Course, lesson: CourseLesson,
                      regenerate: bool = False, expected_quiz_id: str | None = None) -> Quiz:
    """复用 quiz 服务出 4 题并保存 quiz_id；失败不留下半套题目。"""
    if lesson.quiz_id and not regenerate:
        return _lesson_quiz(db, course, lesson)
    if regenerate and (expected_quiz_id is None or expected_quiz_id != lesson.quiz_id):
        raise HTTPException(409, "练习已替换，请读取当前练习确认上次结果")
    course_id, lesson_id, user_id = course.id, lesson.id, course.user_id
    version = course.stable_version
    title = f"{course.title} · {lesson.title} 练习"
    document_ids = [value for value in (course.source_document_ids or []) if isinstance(value, str)]
    query = " ".join([lesson.title] + [str(item) for item in (lesson.objectives or [])])
    hits = retrieve(db, query, document_ids, k=8) if document_ids else []
    retrieval_fallback = not hits
    if not hits and document_ids:
        hits = retrieve(db, "", document_ids, k=8)
    if not hits:
        raise HTTPException(422, "课程资料不可用，无法生成练习，请先重新导入资料")
    payload = {"document_ids": document_ids, "count": EXERCISE_COUNT,
               "types": list(EXERCISE_TYPES), "difficulty": "medium",
               "course_goal": course.goal or "", "lesson_title": lesson.title,
               "lesson_objectives": list(lesson.objectives or []),
               "lesson_content_md": lesson.content_md,
               "retrieval_fallback": retrieval_fallback,
               "scope_instruction": "仅考查本课教学内容与目标，允许引用 sources 中的检索片段或本课讲义"}
    generation_sources = _exercise_sources(lesson, hits)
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
        _validate_sources(db, document_ids, hits, user_id)
        quiz = Quiz(user_id=user_id, title=title,
                    document_ids=document_ids)
        db.add(quiz)
        db.flush()
        for ordinal, item in enumerate(generated, 1):
            db.add(Question(user_id=course.user_id, quiz_id=quiz.id, ordinal=ordinal,
                            **item.model_dump()))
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
    db.execute(delete(CourseLesson).where(
        CourseLesson.course_id == course.id, CourseLesson.user_id == course.user_id,
    ))
    db.delete(course)
    db.commit()
