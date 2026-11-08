"""S2 课程服务：大纲/讲义生成、练习编排、课时状态与进度计算。

生成阶段只做检索与模型调用，全部数据库写入集中在最后一次事务里：
任何一步失败（模型异常、JSON 不合法、课时数量不一致、内容为空）都不会留下课程记录。
"""
import json

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..llm import get_llm
from ..models import Course, CourseLesson, Question, Quiz, Subject, now
from ..schemas import (
    CourseDetail, CourseGenerateIn, CourseLessonOut, CourseOut, CourseProgress,
    CourseOutline, GeneratedCourseLessons, NextLesson,
)
from . import prompts
from .documents import validate_documents, validate_subject
from .quiz import generate_questions
from .retrieval import retrieve

LESSON_MIN, LESSON_MAX = 4, 8
EXERCISE_COUNT = 4
EXERCISE_TYPES = ("single_choice", "true_false")
COURSE_LIMIT = 200
STATUSES = ("completed", "in_progress", "not_started", "needs_review")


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


def _generate(llm, prompt: str, payload: dict, hits, model, message: str):
    """一次 JSON 生成 + 一次格式重试；最终失败抛中文 502，绝不写库。"""
    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": prompts.generation_message(payload, hits)},
    ]
    for attempt in range(2):
        content = llm.chat(messages, json_mode=True, max_tokens=6000)
        try:
            return model.model_validate(_json_object(content))
        except (ValidationError, ValueError, TypeError):
            if attempt == 1:
                raise HTTPException(502, message)
            messages.extend([{"role": "assistant", "content": content}, prompts.retry_message()])


def generate_course(db: Session, body: CourseGenerateIn) -> Course:
    """资料 + 目标 → 课程与全部课时；失败不落库。"""
    document_ids = list(dict.fromkeys(body.document_ids))
    if not document_ids:
        raise HTTPException(422, "请先选择至少一份资料再生成课程")
    validate_documents(db, document_ids)
    validate_subject(db, body.subject_id)
    user_id = get_settings().default_user_id
    subject_name = None
    if body.subject_id:
        subject_name = db.scalar(select(Subject.name).where(
            Subject.id == body.subject_id, Subject.user_id == user_id,
        ))
    goal = (body.goal or "").strip()
    # 复用检索服务：先按学习目标取相关片段，目标为空或未命中时退回资料前若干片段。
    hits = retrieve(db, goal, document_ids, k=24)
    if not hits:
        hits = retrieve(db, "", document_ids, k=24)
    if not hits:
        raise HTTPException(422, "所选资料没有可用正文，请先导入能解析的文档")
    # 结束只读事务，模型调用期间不持有数据库连接/锁。
    db.commit()

    llm = get_llm()
    count = lesson_count_for(body.duration_hours)
    outline = _generate(
        llm, prompts.COURSE_OUTLINE,
        {"goal": goal, "duration_hours": body.duration_hours, "lesson_count": count,
         "subject": subject_name or ""},
        hits, CourseOutline, "课程大纲生成失败，请重试",
    )
    generated = _generate(
        llm, prompts.COURSE_CONTENT,
        {"course_title": outline.title, "goal": goal,
         "lessons": [{"order_index": index, "title": item.title}
                     for index, item in enumerate(outline.lessons, 1)]},
        hits, GeneratedCourseLessons, "课时内容生成失败，请重试",
    )
    if len(generated.lessons) != len(outline.lessons):
        raise HTTPException(502, "课时内容与大纲不一致，请重试")
    items = generated.lessons
    if sorted(item.order_index for item in items) == list(range(1, len(items) + 1)):
        items = sorted(items, key=lambda item: item.order_index)
    minutes = lesson_minutes(body.duration_hours, len(outline.lessons))
    title = outline.title.strip()
    if not title:
        raise HTTPException(422, "课程内容不足，请重试")
    course = Course(
        user_id=user_id, title=title, description=outline.description.strip(),
        subject_id=body.subject_id, source_document_ids=document_ids,
        goal=goal or None, total_lessons=len(outline.lessons), status="draft",
    )
    try:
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
        db.commit()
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
        course_id=course.id, total=total, percent=round(counts["completed"] / total * 100, 1)
        if total else 0.0, status=course_status(lessons),
        next_lesson=NextLesson(
            id=following.id, order_index=following.order_index,
            title=following.title, status=following.status,
        ) if following else None,
        **counts,
    )


def _course_out(course: Course, lessons: list[CourseLesson], subject_name: str | None) -> CourseOut:
    completed = sum(1 for item in lessons if item.status == "completed")
    return CourseOut(
        id=course.id, title=course.title, description=course.description,
        subject_id=course.subject_id, subject_name=subject_name,
        source_document_ids=list(course.source_document_ids or []), goal=course.goal,
        total_lessons=len(lessons), completed_lessons=completed,
        percent=round(completed / len(lessons) * 100, 1) if lessons else 0.0,
        status=course_status(lessons), created_at=course.created_at,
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
    return CourseDetail(
        **course_out(db, course, lessons).model_dump(),
        lessons=[CourseLessonOut.model_validate(item) for item in lessons],
    )


def course_list(db: Session) -> list[CourseOut]:
    user_id = get_settings().default_user_id
    courses = list(db.scalars(select(Course).where(Course.user_id == user_id).order_by(
        Course.updated_at.desc(), Course.id.desc()).limit(COURSE_LIMIT)))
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
    course.updated_at = now()
    db.commit()
    db.refresh(course)
    return course_out(db, course)


def update_lesson(db: Session, course: Course, lesson: CourseLesson, body) -> CourseLessonOut:
    if body.title is not None:
        title = body.title.strip()
        if not title:
            raise HTTPException(422, "课时标题不能为空")
        lesson.title = title
    if body.objectives is not None:
        lesson.objectives = [value.strip() for value in body.objectives if value.strip()]
    if body.content_md is not None:
        lesson.content_md = body.content_md
    course.updated_at = now()
    db.commit()
    db.refresh(lesson)
    return CourseLessonOut.model_validate(lesson)


def start_lesson(db: Session, course: Course, lesson: CourseLesson) -> tuple[CourseLesson, CourseProgress]:
    lessons = course_lessons(db, course)
    lesson.status = "in_progress"
    course.status = course_status(lessons)
    course.updated_at = now()
    db.commit()
    db.refresh(lesson)
    return lesson, compute_progress(course, lessons)


def complete_lesson(db: Session, course: Course, lesson: CourseLesson,
                    score: float | None) -> tuple[CourseLesson, CourseProgress]:
    """低分（<60）标记需复习；再次完成且达标后转为已完成并计入进度。"""
    lessons = course_lessons(db, course)
    lesson.status = "needs_review" if score is not None and score < 60 else "completed"
    course.status = course_status(lessons)
    course.updated_at = now()
    db.commit()
    db.refresh(lesson)
    return lesson, compute_progress(course, lessons)


def progress(db: Session, course: Course) -> CourseProgress:
    return compute_progress(course, course_lessons(db, course))


def generate_exercise(db: Session, course: Course, lesson: CourseLesson) -> Quiz:
    """复用 quiz 服务出 4 题并保存 quiz_id；失败不留下半套题目。"""
    document_ids = [value for value in (course.source_document_ids or []) if isinstance(value, str)]
    query = " ".join([lesson.title] + [str(item) for item in (lesson.objectives or [])])
    hits = retrieve(db, query, document_ids, k=8) if document_ids else []
    if not hits and document_ids:
        hits = retrieve(db, "", document_ids, k=8)
    if not hits:
        raise HTTPException(422, "课程资料不可用，无法生成练习，请先重新导入资料")
    payload = {"document_ids": document_ids, "count": EXERCISE_COUNT,
               "types": list(EXERCISE_TYPES), "difficulty": "medium"}
    db.commit()
    generated = generate_questions(payload, hits)
    try:
        quiz = Quiz(user_id=course.user_id, title=f"{course.title} · {lesson.title} 练习",
                    document_ids=document_ids)
        db.add(quiz)
        db.flush()
        for ordinal, item in enumerate(generated, 1):
            db.add(Question(user_id=course.user_id, quiz_id=quiz.id, ordinal=ordinal,
                            **item.model_dump()))
        lesson.quiz_id = quiz.id
        course.updated_at = now()
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(quiz)
    return quiz


def delete_course(db: Session, course: Course) -> None:
    """删除课程与课时；quiz、知识点、资料一律保留。"""
    db.execute(delete(CourseLesson).where(
        CourseLesson.course_id == course.id, CourseLesson.user_id == course.user_id,
    ))
    db.delete(course)
    db.commit()
