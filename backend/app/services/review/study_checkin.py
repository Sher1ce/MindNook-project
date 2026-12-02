"""Read-only study activity and poster statistics for the signed-in learner."""

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import and_, func, literal, null, select, union_all
from sqlalchemy.orm import Session

from ...models import (
    BlockAttempt, Chapter, ChatMessage, Course, CourseLesson, Document,
    KnowledgeEvidence, KnowledgePoint, LearningEvent, LectureBlock, Question,
    QuizAttempt, Subject,
)
from ..knowledge import insights
from ..platform.auth_context import current_user_id
from ..knowledge.knowledge_evidence import STATUSES, calculate_understanding

_DAY = timedelta(days=1)
_QUESTION_EVENTS = ("practice", "retention", "check", "block_attempt")


def _owner(user_id: str | None) -> str:
    owner = current_user_id()
    if user_id is not None and user_id != owner:
        raise HTTPException(403, "仅可查看自己的学习打卡")
    return owner


def _submitted_quizzes(user_id):
    return (
        QuizAttempt.user_id == user_id,
        QuizAttempt.status == "submitted",
    )


def _activity(user_id: str, end: datetime):
    event_type = LearningEvent.detail["event_type"].as_string()
    events = select(
        LearningEvent.created_at.label("occurred_at"), LearningEvent.subject_id,
        LearningEvent.kind, LearningEvent.correct,
    ).where(
        LearningEvent.user_id == user_id,
        LearningEvent.created_at < end,
        LearningEvent.kind != "mastery",
        func.coalesce(event_type, "").not_in(("mistake_transition", "answer_revealed")),
        (LearningEvent.kind != "check") | LearningEvent.correct.is_not(None),
    )
    messages = select(
        ChatMessage.created_at, ChatMessage.page_context_json["subject_id"].as_string(),
        literal("user_message"), null(),
    ).where(ChatMessage.user_id == user_id, ChatMessage.role == "user", ChatMessage.created_at < end)

    # A linked event is canonical, including pending grades and midnight crossings.
    attempt_id = LearningEvent.detail["attempt_id"].as_string()
    recorded_attempts = select(attempt_id).where(
        LearningEvent.user_id == user_id,
        LearningEvent.kind == "practice",
        LearningEvent.created_at < end,
        attempt_id.is_not(None),
    )
    block_attempts = select(
        BlockAttempt.created_at, Course.subject_id, literal("block_attempt"), BlockAttempt.correct,
    ).select_from(BlockAttempt).outerjoin(
        LectureBlock, LectureBlock.id == BlockAttempt.block_id,
    ).outerjoin(
        Course, and_(Course.id == LectureBlock.course_id, Course.user_id == user_id),
    ).where(
        BlockAttempt.user_id == user_id,
        BlockAttempt.created_at < end,
        BlockAttempt.id.not_in(recorded_attempts),
    )
    quizzes = select(QuizAttempt.submitted_at, null(), literal("quiz_attempt"), null()).where(
        *_submitted_quizzes(user_id), QuizAttempt.submitted_at < end,
    )
    return union_all(events, messages, block_attempts, quizzes).subquery()


def _streaks(active_days: Counter, today: date) -> tuple[int, int]:
    streak = longest = 0
    previous = None
    for day in sorted(active_days):
        streak = streak + 1 if previous is not None and day - previous == _DAY else 1
        longest = max(longest, streak)
        previous = day
    # Yesterday's streak is still open until the current learning day ends.
    current = streak if previous in (today, today - _DAY) else 0
    return current, longest


def _period_quizzes(user_id, start, end):
    return (
        *_submitted_quizzes(user_id),
        QuizAttempt.submitted_at >= start,
        QuizAttempt.submitted_at < end,
    )


def _answered_results(answers, results):
    answers = answers if isinstance(answers, dict) else {}
    for result in results if isinstance(results, list) else ():
        if not isinstance(result, dict) or result.get("grading_status") == "unanswered":
            continue
        question_id = result.get("question_id")
        answer = result.get("your_answer", result.get("my_answer"))
        if isinstance(question_id, str):
            answer = answers.get(question_id, answer)
        if not isinstance(answer, str) or answer.strip():
            yield result


def _quiz_subjects(db, user_id, period_quizzes, quizzes, owned_subjects):
    quiz_ids = select(QuizAttempt.quiz_id).where(*period_quizzes)
    question_subjects = {
        (quiz_id, question_id): subject_id
        for quiz_id, question_id, subject_id in db.execute(select(
            Question.quiz_id, Question.id, func.coalesce(Chapter.subject_id, Document.subject_id),
        ).select_from(Question).outerjoin(
            Chapter,
            and_(Chapter.id == Question.chapter_id, Chapter.user_id == user_id,
                 Chapter.subject_id.in_(owned_subjects)),
        ).outerjoin(
            Document,
            and_(Document.id == Question.source_document_id, Document.user_id == user_id,
                 Document.subject_id.in_(owned_subjects)),
        ).where(Question.user_id == user_id, Question.quiz_id.in_(quiz_ids)))
    }
    lesson_subjects = defaultdict(set)
    for quiz_id, subject_id in db.execute(select(CourseLesson.quiz_id, Course.subject_id).join(
        Course, Course.id == CourseLesson.course_id,
    ).where(
        CourseLesson.user_id == user_id, Course.user_id == user_id,
        CourseLesson.quiz_id.in_(quiz_ids), Course.subject_id.in_(owned_subjects),
    ).distinct()):
        lesson_subjects[quiz_id].add(subject_id)

    for quiz_id, submitted_at, answers, results in quizzes:
        subjects = {
            question_subjects.get((quiz_id, result["question_id"]))
            for result in _answered_results(answers, results)
            if isinstance(result.get("question_id"), str)
        } - {None}
        day = date.fromisoformat(insights.beijing_date(submitted_at))
        for subject_id in subjects or lesson_subjects.get(quiz_id, ()):
            yield subject_id, day


def _summary(db, user_id, days, today):
    connection = db.connection()
    # sqlite3 legacy mode leaves SELECT outside the database transaction.
    # Hold the snapshot through the caller's remaining poster queries.
    if connection.dialect.name == "sqlite" and not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql("BEGIN")
    today = today or date.fromisoformat(insights.today())
    since = today - (days - 1) * _DAY
    start, _ = insights.day_bounds(since.isoformat())
    _, end = insights.day_bounds(today.isoformat())
    activity = _activity(user_id, end)
    # The stored UTC timestamp starts with whole seconds. SQLite's date() can
    # round fractional seconds at midnight, so drop them before adding UTC+8.
    offset_hours = insights.BEIJING_OFFSET // timedelta(hours=1)
    day_column = func.date(func.substr(activity.c.occurred_at, 1, 19), f"+{offset_hours} hours")
    query = select(day_column, activity.c.subject_id, func.count()).group_by(day_column, activity.c.subject_id)
    subject_names = dict(db.execute(select(Subject.id, Subject.name).where(Subject.user_id == user_id)).all())
    active_days = Counter()
    subject_counts = Counter()
    subject_days = defaultdict(set)
    for day_text, subject_id, count in db.execute(query):
        day = date.fromisoformat(day_text)
        active_days[day] += count
        if subject_id in subject_names and day >= since:
            subject_counts[subject_id] += count
            subject_days[subject_id].add(day)

    period_quizzes = _period_quizzes(user_id, start, end)
    quizzes = db.execute(select(
        QuizAttempt.quiz_id, QuizAttempt.submitted_at, QuizAttempt.answers, QuizAttempt.results,
    ).where(*period_quizzes)).all()
    if quizzes:
        owned_subjects = select(Subject.id).where(Subject.user_id == user_id)
        for subject_id, day in _quiz_subjects(db, user_id, period_quizzes, quizzes, owned_subjects):
            if subject_id in subject_names:
                subject_counts[subject_id] += 1
                subject_days[subject_id].add(day)

    current, longest = _streaks(active_days, today)
    calendar = []
    for offset in range(days):
        day = since + offset * _DAY
        count = active_days[day]
        calendar.append({"date": day.isoformat(), "checked_in": count > 0, "activity_count": count})
    result = {
        "since": since.isoformat(),
        "until": today.isoformat(),
        "today_checked_in": active_days[today] > 0,
        "current_streak": current,
        "longest_streak": longest,
        "total_active_days": sum(entry["checked_in"] for entry in calendar),
        "calendar": calendar,
        "subject_breakdown": [
            {"subject_id": subject_id, "name": subject_names[subject_id],
             "activity_count": count, "active_days": len(subject_days[subject_id])}
            for subject_id, count in sorted(subject_counts.items(), key=lambda entry: (-entry[1], entry[0]))
        ],
    }
    return result, activity, quizzes, start, end


def _mastery_gains(db, user_id, start, end):
    recent_points = select(KnowledgeEvidence.knowledge_point_id).where(
        KnowledgeEvidence.user_id == user_id,
        KnowledgeEvidence.created_at >= start, KnowledgeEvidence.created_at < end,
    )
    histories = defaultdict(list)
    for row in db.scalars(select(KnowledgeEvidence).join(
        KnowledgePoint, KnowledgePoint.id == KnowledgeEvidence.knowledge_point_id,
    ).where(
        KnowledgeEvidence.user_id == user_id, KnowledgePoint.user_id == user_id,
        KnowledgeEvidence.knowledge_point_id.in_(recent_points),
        KnowledgeEvidence.created_at < end,
    )):
        histories[row.knowledge_point_id].append(row)

    independent = proficient = 0
    for history in histories.values():
        before = calculate_understanding([row for row in history if row.created_at < start])
        after = calculate_understanding(history)
        previous = STATUSES.index(before["understanding_status"])
        current = STATUSES.index(after["understanding_status"])
        independent += previous < 3 <= current
        proficient += previous < 4 <= current
    return independent, proficient


def get_checkin_summary(db: Session, *, days: int = 30, user_id: str | None = None,
                        today: date | None = None) -> dict:
    """Calendar and totals cover the window. Both streaks use the full history."""
    summary, _, _, _, _ = _summary(db, _owner(user_id), days, today)
    return summary


def get_checkin_poster(db: Session, *, days: int = 7, user_id: str | None = None,
                       today: date | None = None) -> dict:
    owner = _owner(user_id)
    summary, activity, quizzes, start, end = _summary(db, owner, days, today)
    grades = Counter(dict(db.execute(select(activity.c.correct, func.count()).where(
        activity.c.occurred_at >= start,
        activity.c.kind.in_(_QUESTION_EVENTS),
    ).group_by(activity.c.correct)).all()))
    for _, _, answers, results in quizzes:
        for result in _answered_results(answers, results):
            correct = result.get("correct")
            graded = result.get("grading_status") in ("graded", None) and isinstance(correct, bool)
            grades[correct if graded else None] += 1
    graded_count = grades[True] + grades[False]
    independent, proficient = _mastery_gains(db, owner, start, end)
    return {
        **summary,
        "question_count": sum(grades.values()),
        "graded_count": graded_count,
        "correct_count": grades[True],
        "accuracy_rate": round(grades[True] / graded_count * 100, 1) if graded_count else None,
        "new_independent_points": independent,
        "new_proficient_points": proficient,
        "highlight_quote": (
            "把今天学会的一点，留给明天复习。" if summary["total_active_days"]
            else "从一道题开始，给今天留下一条学习记录。"
        ),
    }
