import json

import pytest
from sqlalchemy import func, select

from app.models import (
    Course, CourseLesson, KnowledgeEvidence, KnowledgePoint, KnowledgePointQuestion, MistakeState,
    Question, Quiz, QuizAttempt, ReviewItem, Subject,
)
from app.models.memory_models import LearnerMemory
from app.models.wisdom_models import WisdomObservation
from app.routers.teaching import quizzes
from app.schemas import GeneratedQuestion
from app.services.knowledge.knowledge_evidence import backfill_point
from app.services.platform.auth_context import bind_user_context
from app.services.review.mistake_redo import resolve_attempt
from app.services.teaching import courses
from app.services.teaching.course_feedback import teaching_context
from app.services.teaching.quiz import Grade

TOPIC = "向量检索"
PRIVATE = ("私有参考答案", "内部判分笔记", "私有学生笔记", "私有引用")


def _lesson(db, course, title, topics, *, practice=False, question_type="single_choice"):
    lesson = CourseLesson(user_id=course.user_id, course_id=course.id, title=title,
                          gen_plan={"knowledge_points": topics})
    db.add(lesson)
    if not practice:
        db.flush()
        return lesson
    quiz = Quiz(user_id=course.user_id, title=title)
    db.add(quiz)
    db.flush()
    lesson.quiz_id = quiz.id
    question = Question(
        user_id=course.user_id, quiz_id=quiz.id, ordinal=1, type=question_type,
        stem=f"{TOPIC}中如何处理查询？", answer="A" if question_type == "single_choice" else PRIVATE[0],
        options=[{"key": "A", "text": PRIVATE[0]}, {"key": "B", "text": "选项二"}],
        explanation=PRIVATE[0], kp_analysis=PRIVATE[1], source_quote=PRIVATE[3],
    )
    db.add(question)
    db.flush()
    return lesson, question


def _course(db, user_id, name):
    subject = Subject(user_id=user_id, name=name)
    db.add(subject)
    db.flush()
    course = Course(user_id=user_id, title=name, subject_id=subject.id, engine_version=4)
    db.add(course)
    db.flush()
    return course


def _submit(client, question, answer, key=None, *, allow_ai=True, **flags):
    headers = {"Idempotency-Key": key} if key else {}
    response = client.post(f"/api/quizzes/{question.quiz_id}/submit", headers=headers, json={
        "answers": [{"question_id": question.id, "answer": answer, **flags}], "allow_ai": allow_ai,
    })
    assert response.status_code == 200, response.text
    return response.json()


def _count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_course_quiz_wrong_attempt_adapts_relevant_lesson_and_replays_once(client, db_session):
    course = _course(db_session, "local", "检索系统")
    _, question = _lesson(db_session, course, TOPIC, [TOPIC], practice=True)
    related = _lesson(db_session, course, "检索系统实训", [TOPIC])
    unrelated = _lesson(db_session, course, "排序算法", ["归并排序"])
    other_course = _course(db_session, "local", "另一学科")
    other_subject = _lesson(db_session, other_course, TOPIC, [TOPIC])
    foreign = _course(db_session, "other", "检索系统")
    foreign_lesson = _lesson(db_session, foreign, TOPIC, [TOPIC])
    db_session.commit()
    assert teaching_context(db_session, course, related) == {}

    first = _submit(client, question, "B", "course-wrong")
    assert _submit(client, question, "B", "course-wrong") == first
    assert _submit(client, question, "B")["attempt_id"] != first["attempt_id"]
    db_session.expire_all()
    observation = db_session.scalars(select(WisdomObservation)).one()
    evidence = db_session.scalars(select(KnowledgeEvidence)).one()
    memory = db_session.get(LearnerMemory, observation.memory_id)
    assert (observation.evidence_id, observation.verification, observation.origin_kind) == (evidence.id, "verified", "quiz")
    assert evidence.correct is False and evidence.independent is True
    assert memory.occurrence_count == 1 and memory.memory_kind == "failure_mode"
    assert _count(db_session, MistakeState) == _count(db_session, ReviewItem) == 1
    assert db_session.scalars(select(ReviewItem)).one().wrong_count == 1
    backfill_point(db_session, db_session.get(KnowledgePoint, evidence.knowledge_point_id))
    db_session.flush()
    assert _count(db_session, KnowledgeEvidence) == 1
    context = teaching_context(db_session, course, related)
    assert [item["topic"] for item in context["weak_points"]] == [TOPIC]
    encoded = json.dumps(context, ensure_ascii=False)
    assert len(encoded.encode("utf-8")) <= 1000 and all(value not in encoded for value in PRIVATE)
    assert teaching_context(db_session, course, unrelated) == {}
    assert teaching_context(db_session, other_course, other_subject) == {}
    assert teaching_context(db_session, foreign, foreign_lesson) == {}
    with bind_user_context("other"):
        assert teaching_context(db_session, course, related) == {}
        assert teaching_context(db_session, foreign, foreign_lesson) == {}

    db_session.add(QuizAttempt(quiz_id=question.quiz_id, activity_kind="summative", contract_version=1,
                               status="in_progress", user_id="local"))
    db_session.commit()
    assert teaching_context(db_session, course, related) == {}
    assert db_session.scalar(select(QuizAttempt.status).where(QuizAttempt.contract_version == 1)) == "in_progress"
    db_session.delete(db_session.scalar(select(QuizAttempt).where(QuizAttempt.contract_version == 1)))
    memory.status = "resolved"
    db_session.commit()
    assert teaching_context(db_session, course, related) == {}


@pytest.mark.parametrize(("answer", "flags", "kind"), [
    ("A", {"confidence_level": "guessed"}, "single_choice"),
    ("A", {"confidence_level": "eliminated"}, "single_choice"),
    ("A", {"used_hint": True}, "single_choice"),
    ("A", {"used_answer": True}, "single_choice"),
    ("A", {"self_note": PRIVATE[2]}, "single_choice"),
    ("", {}, "single_choice"),
    ("∅", {}, "single_choice"),
    (PRIVATE[0], {}, "short_answer"),
])
def test_ineligible_receipts_cannot_backfill_or_pass_redo(client, db_session, monkeypatch, answer, flags, kind):
    course = _course(db_session, "local", "检索系统")
    _, question = _lesson(db_session, course, TOPIC, [TOPIC], practice=True, question_type=kind)
    point = KnowledgePoint(subject_id=course.subject_id, name=TOPIC)
    db_session.add(point)
    db_session.flush()
    db_session.add(KnowledgePointQuestion(knowledge_point_id=point.id, question_id=question.id))
    db_session.commit()
    if kind == "short_answer":
        monkeypatch.setattr(quizzes, "resolve_answer", lambda *_: {
            "answer": PRIVATE[0], "source": "ai", "citations": [], "steps": [], "confidence": "high", "warnings": [],
        })
        monkeypatch.setattr(quizzes, "grade_question", lambda *_: Grade(True, 1, "参考反馈"))
    outcome = _submit(client, question, answer, **flags)
    db_session.expire_all()
    backfill_point(db_session, point)
    db_session.flush()
    assert _count(db_session, KnowledgeEvidence) == _count(db_session, WisdomObservation) == 0
    assert _count(db_session, MistakeState) == _count(db_session, ReviewItem) == 0
    assert point.understanding_status == "没接触过"
    receipt = resolve_attempt(db_session, "local", {
        "kind": "quiz_attempt", "id": outcome["attempt_id"], "question_key": question.id,
    })
    assert receipt.independent is False


def test_first_independent_correct_answer_can_advance_mastery(client, db_session, monkeypatch):
    course = _course(db_session, "local", "检索系统")
    lesson = _lesson(db_session, course, TOPIC, [TOPIC])
    lesson.content_md = "向量检索用向量表达查询，并按相似度返回候选项。"
    db_session.commit()

    def generated(_payload, hits):
        return [GeneratedQuestion(
            type="single_choice", stem=f"{TOPIC}练习{index}如何表达查询？",
            options=[{"key": "A", "text": "用向量"}, {"key": "B", "text": "用时钟"}],
            answer="A", explanation="解释", source_document_id=hits[0].chunk.document_id,
            source_quote=hits[0].chunk.text,
        ) for index in range(3)]

    monkeypatch.setattr(courses, "generate_questions", generated)
    exercise = client.post(f"/api/courses/{course.id}/lessons/{lesson.id}/exercise")
    assert exercise.status_code == 200, exercise.text
    question = db_session.get(Question, exercise.json()["quiz"]["questions"][0]["id"])
    result = _submit(client, question, "A")
    assert result["correct_count"] == 1
    point = db_session.scalars(select(KnowledgePoint)).one()
    assert point.understanding_status == "能独立做"
    receipt = resolve_attempt(db_session, "local", {
        "kind": "quiz_attempt", "id": result["attempt_id"], "question_key": question.id,
    })
    assert receipt.points == [point.id] and receipt.independent is True
