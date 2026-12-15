"""Use verified lesson practice to adapt later teaching within the same subject."""

import json
import re
import unicodedata

from fastapi import HTTPException
from sqlalchemy import func, select

from ...models import Course, CourseLesson, KnowledgeEvidence, KnowledgePoint, LessonPoint, QuizAttempt, Subject
from ...models.memory_models import LearnerMemory
from ...models.wisdom_models import WisdomObservation
from ..knowledge.knowledge import link_question, points_for_question
from ..knowledge.knowledge_evidence import add_evidence, recompute_understanding
from ..knowledge.mastery_policy import weak_condition
from ..knowledge.memory_lifecycle import direct_question_skills
from ..platform.auth_context import current_user_id
from ..wisdom.wisdom_observations import record_observation, record_urgent_diagnostic_memory
from . import exam_mode
from .quiz import objective_key

_SUGGESTION = "先回顾适用条件，再用一道不同的例题练习，最后安排独立检查。"


def quiz_scope(db, quiz):
    return db.execute(select(Course, CourseLesson).join(CourseLesson).where(
        CourseLesson.quiz_id == quiz.id, CourseLesson.user_id == quiz.user_id,
        Course.user_id == quiz.user_id, Course.engine_version == 4,
    ).order_by(CourseLesson.id).limit(1)).one_or_none()


def has_revealed_practice(db, attempt) -> bool:
    return db.scalar(select(QuizAttempt.id).where(
        QuizAttempt.quiz_id == attempt.quiz_id, QuizAttempt.user_id == attempt.user_id,
        QuizAttempt.id != attempt.id, QuizAttempt.revealed_at.is_not(None),
    ).limit(1)) is not None


def qualifies(question, result, flags) -> bool:
    if (result.grading_status != "graded" or result.answer_source != "builtin"
            or flags.get("used_hint") or flags.get("used_answer")
            or flags.get("confidence_level") in {"guessed", "eliminated"}
            or str(flags.get("self_note") or "").strip()):
        return False
    if question.type not in {"single_choice", "true_false"}:
        return False
    options = {objective_key(question.type, option["key"]) for option in (question.options or [])
               if isinstance(option, dict) and isinstance(option.get("key"), str) and option["key"].strip()}
    if question.type == "true_false" and not options:
        options = {"true", "false"}
    keys = {objective_key(question.type, answer) for answer in (result.your_answer, result.reference_answer)}
    return len(options) >= 2 and keys <= options


def _topic_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _matches(topic: str, text: str) -> bool:
    label = _topic_text(topic)
    if len(label) < 2:
        return False
    start = r"(?<![a-z0-9_])" if label[0].isascii() else ""
    end = r"(?![a-z0-9_])" if label[-1].isascii() else ""
    return re.search(start + re.escape(label) + end, _topic_text(text)) is not None


def _planned_topics(lesson) -> list[str]:
    plan = lesson.gen_plan if isinstance(lesson.gen_plan, dict) else {}
    topics = plan.get("knowledge_points")
    return ([item.strip() for item in topics[:16]
             if isinstance(item, str) and 2 <= len(item.strip()) <= 64]
            if isinstance(topics, list) else [])


def _lesson_point_ids(lesson):
    return select(LessonPoint.point_id).where(LessonPoint.lesson_id == lesson.id)


def _subject_owned(db, course) -> bool:
    return bool(course.subject_id and db.scalar(select(Subject.id).where(
        Subject.id == course.subject_id, Subject.user_id == course.user_id,
    )))


def practice_points(db, course, lesson, question) -> list[KnowledgePoint]:
    if not _subject_owned(db, course):
        return []
    linked = points_for_question(db, question)
    if linked:
        return [point for point in linked if point.subject_id == course.subject_id]
    scoped_points = select(KnowledgePoint).where(
        KnowledgePoint.user_id == course.user_id, KnowledgePoint.subject_id == course.subject_id,
    ).order_by(KnowledgePoint.id)
    lesson_points = db.scalars(scoped_points.where(KnowledgePoint.id.in_(_lesson_point_ids(lesson))))
    candidates = [point for point in lesson_points if _matches(point.name, question.stem)]
    if not candidates:
        by_name = {_topic_text(topic): topic for topic in _planned_topics(lesson) if _matches(topic, question.stem)}
        if len(by_name) != 1:
            return []
        name, topic = next(iter(by_name.items()))
        candidates = [point for point in db.scalars(scoped_points) if _topic_text(point.name) == name]
        if not candidates:
            point = KnowledgePoint(user_id=course.user_id, subject_id=course.subject_id, name=topic)
            db.add(point)
            db.flush()
            candidates = [point]
    if len(candidates) != 1:
        return []
    link_question(candidates[0], question.id)
    return candidates


def record_practice_feedback(db, course, attempt, question, result, points, flags) -> None:
    if not points:
        return
    origin = f"quiz:{attempt.id}:{question.id}"
    focus = f"q:{question.id}"
    evidence = []
    for point in points:
        evidence.append(add_evidence(
            db, point, source="quiz", dedupe_key=origin, question_id=question.id,
            correct=result.correct, independent=True, created_at=attempt.submitted_at,
            duration_ms=flags.get("duration_ms"), difficulty=question.difficulty or flags.get("difficulty"),
            detail={"origin_table": "quiz_attempts", "origin_id": attempt.id, "subtype": "course_practice"},
        ))
        recompute_understanding(db, point, backfill=False)
    memory_id = None
    if not result.correct:
        skills = [link for link, subject_id in direct_question_skills(db, course.user_id, question.id)
                  if subject_id == course.subject_id]
        skill = skills[0] if len(skills) == 1 else None
        memory = record_urgent_diagnostic_memory(
            db, course.user_id, subject_id=course.subject_id, knowledge_point_id=points[0].id,
            wisdom_node_id=skill.node_id if skill else None, sub_skill_id=skill.sub_skill_id if skill else None,
            title=f"随堂独立练习错答：{points[0].name[:80]}", summary="可安排相关主题的独立复测。",
            origin_key=origin, focus_key=focus, origin_kind="quiz", error_tag="unknown",
            occurred_at=attempt.submitted_at,
        )
        memory_id = memory.id
    record_observation(
        db, course.user_id, origin_key=origin, focus_key=focus, origin_kind="quiz",
        evidence_id=evidence[0].id, verification="verified", memory_id=memory_id,
        detail_json={"correct": result.correct, "subject_id": course.subject_id},
    )


def teaching_context(db, course: Course, lesson: CourseLesson) -> dict:
    """Return a small, read-only projection of relevant active, verified weaknesses."""
    try:
        owner = current_user_id()
    except HTTPException:
        return {}
    with db.no_autoflush:
        if (owner != course.user_id or owner != lesson.user_id or lesson.course_id != course.id
                or not _subject_owned(db, course) or exam_mode.active_for(db) is not None):
            return {}
        return _teaching_context(db, course, lesson)


def _teaching_context(db, course, lesson) -> dict:
    lesson_points = set(db.scalars(_lesson_point_ids(lesson).limit(32)))
    fields = [lesson.title, *_planned_topics(lesson)]
    if isinstance(lesson.objectives, list):
        fields.extend(value[:250] for value in lesson.objectives[:12] if isinstance(value, str))
    uid, subject_id = course.user_id, course.subject_id
    rows = db.execute(select(KnowledgePoint.id, KnowledgePoint.name).join(
        KnowledgeEvidence, KnowledgeEvidence.knowledge_point_id == KnowledgePoint.id,
    ).join(WisdomObservation, WisdomObservation.evidence_id == KnowledgeEvidence.id).join(
        LearnerMemory, LearnerMemory.id == WisdomObservation.memory_id,
    ).where(
        KnowledgePoint.user_id == uid, KnowledgePoint.subject_id == subject_id, weak_condition(),
        WisdomObservation.user_id == uid, WisdomObservation.verification == "verified",
        KnowledgeEvidence.user_id == uid,
        KnowledgeEvidence.correct.is_(False), KnowledgeEvidence.independent.is_(True),
        KnowledgeEvidence.used_hint.is_(False), KnowledgeEvidence.used_answer.is_(False),
        LearnerMemory.user_id == uid, LearnerMemory.subject_id == subject_id,
        LearnerMemory.status == "active", LearnerMemory.memory_kind == "failure_mode",
    ).group_by(KnowledgePoint.id, KnowledgePoint.name).order_by(
        func.max(LearnerMemory.updated_at).desc(), KnowledgePoint.id,
    ).limit(96))
    items, seen = [], set()
    for point_id, name in rows:
        topic_in_lesson = any(_matches(name, text) for text in fields)
        if point_id in seen or (point_id not in lesson_points and not topic_in_lesson):
            continue
        seen.add(point_id)
        topic = " ".join((name if topic_in_lesson else lesson.title).split())[:48]
        if not topic:
            continue
        candidate = [*items, {"topic": topic, "suggestion": _SUGGESTION}]
        if len(json.dumps({"weak_points": candidate}, ensure_ascii=False).encode("utf-8")) <= 1000:
            items = candidate
        if len(items) == 3:
            break
    return {"weak_points": items} if items else {}
