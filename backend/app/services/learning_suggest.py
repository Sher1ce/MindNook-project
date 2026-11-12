"""Beta 1.14 的确定性学习建议，所有关联都限制在当前用户内。"""
from datetime import timedelta

from sqlalchemy import case, func, select, union_all
from sqlalchemy.orm import Session

from ..models import (
    BlockAttempt, Course, CourseLesson, KnowledgePoint, LearningEvent, LectureBlock,
    Subject, now,
)


def suggest_learning(db: Session, user_id: str) -> dict | None:
    lessons = select(Subject, Course, CourseLesson).join(
        Course, Course.subject_id == Subject.id,
    ).join(CourseLesson, CourseLesson.course_id == Course.id).where(
        Subject.user_id == user_id, Course.user_id == user_id,
        CourseLesson.user_id == user_id,
    )
    lesson_order = (Course.created_at.desc(), Course.id, CourseLesson.order_index,
                    CourseLesson.created_at, CourseLesson.id)
    current = now()
    cutoff = current - timedelta(days=7)
    # 兼容学习事件引入之前的块作答。块完成采用成功作答，待批改和答错可继续。
    activity = union_all(
        select(func.coalesce(LearningEvent.subject_id, Course.subject_id).label("subject_id"),
               LectureBlock.lesson_id,
               LearningEvent.created_at.label("at")).outerjoin(
            LectureBlock, LearningEvent.block_id == LectureBlock.id,
        ).outerjoin(
            Course, Course.id == LectureBlock.course_id,
        ).where(LearningEvent.user_id == user_id, LearningEvent.created_at >= cutoff,
                LearningEvent.created_at <= current),
        select(Course.subject_id, LectureBlock.lesson_id,
               BlockAttempt.created_at.label("at")).join(
            BlockAttempt, BlockAttempt.block_id == LectureBlock.id,
        ).join(Course, Course.id == LectureBlock.course_id).where(
            Course.user_id == user_id, BlockAttempt.user_id == user_id,
            BlockAttempt.created_at >= cutoff, BlockAttempt.created_at <= current,
        ),
    ).subquery()
    recent = select(activity.c.subject_id, func.max(activity.c.at).label("at")).group_by(
        activity.c.subject_id,
    ).subquery()
    recent_lesson = select(activity.c.lesson_id, func.max(activity.c.at).label("at")).group_by(
        activity.c.lesson_id,
    ).subquery()
    passed = select(BlockAttempt.id).where(
        BlockAttempt.user_id == user_id, BlockAttempt.block_id == LectureBlock.id,
        BlockAttempt.correct.is_(True),
    ).exists()
    passed_event = select(LearningEvent.id).where(
        LearningEvent.user_id == user_id, LearningEvent.block_id == LectureBlock.id,
        LearningEvent.kind == "practice", LearningEvent.correct.is_(True),
    ).exists()
    continuation = db.execute(lessons.add_columns(LectureBlock.id).join(
        LectureBlock, (LectureBlock.lesson_id == CourseLesson.id)
        & (LectureBlock.course_id == Course.id),
    ).join(recent, recent.c.subject_id == Subject.id).outerjoin(
        recent_lesson, recent_lesson.c.lesson_id == CourseLesson.id,
    ).where(
        CourseLesson.status != "completed", LectureBlock.status != "completed",
        ~passed, ~passed_event,
    ).order_by(recent.c.at.desc(), recent_lesson.c.at.desc(), *lesson_order, LectureBlock.order_index,
               LectureBlock.id).limit(1)).first()
    if continuation:
        subject, course, lesson, block_id = continuation
        return suggestion(subject, course, lesson, block_id, "continue",
                          f"继续上次的《{lesson.title}》")

    weak = db.execute(lessons.add_columns(KnowledgePoint).join(
        KnowledgePoint, KnowledgePoint.subject_id == Subject.id,
    ).where(
        KnowledgePoint.user_id == user_id,
        KnowledgePoint.understanding_status.in_(("没接触过", "见过", "能跟做", "未接触", "初步理解")),
    ).order_by(
        case((KnowledgePoint.understanding_status.in_(("没接触过", "未接触")), 0), else_=1),
        KnowledgePoint.mastery, KnowledgePoint.id,
        case((CourseLesson.status.in_(("in_progress", "needs_review")), 0),
             (CourseLesson.status == "not_started", 1), else_=2),
        *lesson_order,
    ).limit(1)).first()
    if weak:
        subject, course, lesson, point = weak
        return suggestion(subject, course, lesson, None, "weak_point",
                          f"你在《{point.name}》上还薄弱")

    started_lesson = select(CourseLesson.id).where(
        CourseLesson.course_id == Course.id, CourseLesson.user_id == user_id,
        CourseLesson.status != "not_started",
    ).correlate(Course).exists()
    started_event = select(LearningEvent.id).join(
        LectureBlock, LectureBlock.id == LearningEvent.block_id,
    ).where(LectureBlock.course_id == Course.id,
            LearningEvent.user_id == user_id).correlate(Course).exists()
    started_attempt = select(BlockAttempt.id).join(
        LectureBlock, LectureBlock.id == BlockAttempt.block_id,
    ).where(LectureBlock.course_id == Course.id,
            BlockAttempt.user_id == user_id).correlate(Course).exists()
    fresh = db.execute(lessons.where(
        Course.status != "completed", ~started_lesson, ~started_event, ~started_attempt,
    ).order_by(*lesson_order).limit(1)).first()
    if fresh:
        subject, course, lesson = fresh
        return suggestion(subject, course, lesson, None, "new",
                          f"还没开始《{course.title}》")
    return None


def suggestion(subject: Subject, course: Course, lesson: CourseLesson,
               block_id: str | None, kind: str, reason: str) -> dict:
    return {
        "subject_id": subject.id, "subject_name": subject.name,
        "course_id": course.id, "lesson_id": lesson.id, "lesson_title": lesson.title,
        "block_id": block_id, "reason": reason, "kind": kind,
    }
