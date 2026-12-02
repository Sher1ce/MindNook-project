"""T41 / B2 迁移：旧错答安全回填为 pending、dry-run、幂等与跨用户隔离。"""
from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app import db
from app.models import (
    Base, Course, CourseLesson, KnowledgePoint, KnowledgePointQuestion, LearningEvent,
    LectureBlock, LessonPoint, MistakeState, Question, Quiz, QuizAttempt, ReviewHistory,
    ReviewItem, Subject, now,
)
from app.services.review import mistake_migration


@pytest.fixture
def legacy_engine(tmp_path):
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def legacy(legacy_engine):
    """一份含多种历史错答流水的旧库：quiz 错答、复习错题、讲义块错答、未批改与跨用户。"""
    factory = sessionmaker(bind=legacy_engine, expire_on_commit=False)
    with factory() as session:
        subject = Subject(user_id="local", name="数学")
        point = KnowledgePoint(user_id="local", name="极限定义")
        quiz = Quiz(user_id="local", title="旧测验", document_ids=[])
        session.add_all([subject, point, quiz])
        session.flush()
        wrong_question = Question(user_id="local", quiz_id=quiz.id, ordinal=1, type="true_false",
                                  stem="错的题", answer="true")
        pending_question = Question(user_id="local", quiz_id=quiz.id, ordinal=2, type="short_answer",
                                    stem="待批改", answer="参考")
        correct_question = Question(user_id="local", quiz_id=quiz.id, ordinal=3, type="true_false",
                                    stem="对的题", answer="true")
        session.add_all([wrong_question, pending_question, correct_question])
        session.flush()
        attempt = QuizAttempt(
            user_id="local", quiz_id=quiz.id, score=33.0,
            answers={wrong_question.id: "false", pending_question.id: "不知道",
                     correct_question.id: "true"},
            results=[
                {"question_id": wrong_question.id, "correct": False, "your_answer": "false",
                 "grading_status": "graded", "used_hint": False, "used_answer": False},
                {"question_id": pending_question.id, "correct": False, "your_answer": "不知道",
                 "grading_status": "pending"},
                {"question_id": correct_question.id, "correct": True, "your_answer": "true",
                 "grading_status": "graded", "used_hint": False, "used_answer": False},
            ],
            submitted_at=now() - timedelta(days=5),
        )
        session.add(attempt)
        session.flush()
        item = ReviewItem(user_id="local", question_id=wrong_question.id, wrong_count=3,
                          interval_days=14, due_at=now() + timedelta(days=3), status="mastered")
        session.add(item)
        session.flush()
        history = ReviewHistory(user_id="local", review_item_id=item.id, answer="false",
                                correct=False, quality=None, interval_days=1,
                                due_at=now(), status="learning",
                                created_at=now() - timedelta(days=4))
        session.add(history)
        course = Course(user_id="local", subject_id=subject.id, title="旧课程")
        session.add(course)
        session.flush()
        lesson = CourseLesson(user_id="local", course_id=course.id, title="旧课时")
        session.add(lesson)
        session.flush()
        block = LectureBlock(course_id=course.id, lesson_id=lesson.id, order_index=0, title="块",
                             content_md="x", questions=[], source_doc_ids=[])
        session.add(block)
        session.flush()
        session.add_all([
            LearningEvent(user_id="local", subject_id=subject.id, kind="practice",
                          block_id=block.id, question_id="bq-1", correct=False,
                          detail={"graded": True, "attempt_id": "attempt-1", "answer": "错",
                                  "knowledge_point_id": point.id},
                          created_at=now() - timedelta(days=3)),
            LearningEvent(user_id="local", subject_id=subject.id, kind="practice",
                          block_id=block.id, question_id="bq-2", correct=False,
                          detail={"graded": False, "attempt_id": "attempt-2"},
                          created_at=now() - timedelta(days=3)),
            # 跨用户：不可见、也不与 local 合并
            Question(user_id="other", quiz_id=quiz.id, ordinal=9, type="true_false",
                     stem="别人的题", answer="true"),
        ])
        session.commit()
        yield {
            "wrong_question": wrong_question.id, "pending_question": pending_question.id,
            "correct_question": correct_question.id, "attempt": attempt.id,
            "item": item.id, "history": history.id, "block": block.id,
        }


def states(engine):
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        return list(session.scalars(select(MistakeState).order_by(MistakeState.item_key)))


def test_dry_run_reports_without_writing(legacy_engine, legacy):
    report = mistake_migration.migrate(legacy_engine, dry_run=True)
    # quiz 错答 1 条 + 讲义块错答 1 条；复习队列里的同题按 item_key 去重
    assert report["created"] == 2
    assert report["dry_run"] is True
    assert report["by_source"] == {"quiz_attempt": 1, "learning_event": 1}
    assert states(legacy_engine) == []


def test_backfill_creates_pending_only(legacy_engine, legacy):
    report = mistake_migration.migrate(legacy_engine)
    assert report["created"] == 2
    rows = states(legacy_engine)
    assert {row.status for row in rows} == {"pending"}
    assert {row.cycle for row in rows} == {1}
    assert all(row.cause is None and row.fix is None for row in rows)
    assert all(row.redo_at is None and row.redone_at is None for row in rows)
    quiz_state = next(row for row in rows if row.item_key == f"question:{legacy['wrong_question']}")
    assert quiz_state.origin_ref["kind"] == "quiz_attempt"
    assert quiz_state.origin_ref["id"] == legacy["attempt"]
    assert quiz_state.origin_snapshot["correct"] is False
    assert quiz_state.origin_snapshot["graded"] is True
    assert quiz_state.origin_snapshot["answer"] == "false"
    block_state = next(row for row in rows if row.block_id == legacy["block"])
    assert block_state.item_key.startswith("block:")
    assert block_state.calibration_reason


def test_second_run_adds_nothing(legacy_engine, legacy):
    first = mistake_migration.migrate(legacy_engine)
    second = mistake_migration.migrate(legacy_engine)
    assert first["created"] == 2
    assert second["created"] == 0
    assert second["existing"] == 2
    assert len(states(legacy_engine)) == 2


def test_ungraded_and_correct_answers_are_not_backfilled(legacy_engine, legacy):
    mistake_migration.migrate(legacy_engine)
    keys = {row.item_key for row in states(legacy_engine)}
    assert f"question:{legacy['pending_question']}" not in keys  # 未批改
    assert f"question:{legacy['correct_question']}" not in keys  # 已答对
    events = [row for row in states(legacy_engine) if row.block_id]
    assert len(events) == 1  # 未批改的块事件未采


def test_migration_keeps_old_srs_state(legacy_engine, legacy):
    mistake_migration.migrate(legacy_engine)
    factory = sessionmaker(bind=legacy_engine)
    with factory() as session:
        item = session.get(ReviewItem, legacy["item"])
        assert item.status == "mastered"  # 旧 mastered 不回填 redo_passed
        assert item.wrong_count == 3
        assert item.interval_days == 14
        assert item.due_at > now()


def test_review_origin_uses_last_wrong_history(legacy_engine, legacy):
    mistake_migration.migrate(legacy_engine)
    state = next(row for row in states(legacy_engine)
                 if row.item_key == f"question:{legacy['wrong_question']}")
    # quiz 错答证据更强，保留 quiz 出处；复习队列只作为兜底来源
    assert state.origin_ref["kind"] == "quiz_attempt"


def test_orphan_review_gets_history_reference(legacy_engine):
    factory = sessionmaker(bind=legacy_engine)
    with factory() as session:
        quiz = Quiz(user_id="local", title="孤儿测验", document_ids=[])
        session.add(quiz)
        session.flush()
        question = Question(user_id="local", quiz_id=quiz.id, ordinal=1, type="true_false",
                           stem="只有复习记录", answer="true")
        session.add(question)
        session.flush()
        item = ReviewItem(user_id="local", question_id=question.id, due_at=now())
        session.add(item)
        session.flush()
        history = ReviewHistory(user_id="local", review_item_id=item.id, answer="false",
                                correct=False, interval_days=1, due_at=now(), status="learning")
        session.add(history)
        session.commit()
        history_id, question_id = history.id, question.id
    report = mistake_migration.migrate(legacy_engine)
    assert report["created"] == 1
    state = states(legacy_engine)[0]
    assert state.origin_ref == {"kind": "review_history", "id": history_id,
                                "question_key": question_id}
    assert state.origin_snapshot["answer"] == "false"
    assert state.calibration_reason and "待人工校准" in state.calibration_reason


def test_cross_user_rows_stay_separate(legacy_engine):
    factory = sessionmaker(bind=legacy_engine)
    with factory() as session:
        for owner in ("local", "other"):
            quiz = Quiz(user_id=owner, title=f"{owner} 测验", document_ids=[])
            session.add(quiz)
            session.flush()
            question = Question(user_id=owner, quiz_id=quiz.id, ordinal=1,
                                type="true_false", stem="题", answer="true")
            session.add(question)
            session.flush()
            session.add(QuizAttempt(
                user_id=owner, quiz_id=quiz.id, score=0,
                results=[{"question_id": question.id, "correct": False, "grading_status": "graded",
                          "your_answer": "false"}],
                submitted_at=now(),
            ))
        session.commit()
    report = mistake_migration.migrate(legacy_engine)
    assert report["created"] == 2
    factory = sessionmaker(bind=legacy_engine)
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(MistakeState).where(
            MistakeState.user_id == "local")) == 1
        assert session.scalar(select(func.count()).select_from(MistakeState).where(
            MistakeState.user_id == "other")) == 1


def test_user_filter_limits_backfill(legacy_engine, legacy):
    report = mistake_migration.migrate(legacy_engine, user_id="nobody")
    assert report["created"] == 0
    assert report["skipped_other_user"] == 2
    assert states(legacy_engine) == []


def test_backfill_maps_points_and_lesson_points_once(tmp_path):
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'mapped.db').as_posix()}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        subject = Subject(user_id="local", name="数学")
        point = KnowledgePoint(user_id="local", name="极限", subject_id=subject.id)
        quiz = Quiz(user_id="local", title="测验", document_ids=[])
        session.add_all([subject, point, quiz])
        session.flush()
        question = Question(user_id="local", quiz_id=quiz.id, ordinal=1,
                            type="true_false", stem="判断", answer="true")
        session.add(question)
        session.flush()
        session.add(KnowledgePointQuestion(knowledge_point_id=point.id,
                                           question_id=question.id))
        session.add(QuizAttempt(
            user_id="local", quiz_id=quiz.id, score=0,
            results=[{"question_id": question.id, "correct": False,
                      "grading_status": "graded", "your_answer": "false"}],
            submitted_at=now(),
        ))
        course = Course(user_id="local", subject_id=subject.id, title="课程")
        session.add(course)
        session.flush()
        lesson = CourseLesson(user_id="local", course_id=course.id, title="课时",
                              order_index=0)
        session.add(lesson)
        session.flush()
        session.add(LectureBlock(
            course_id=course.id, lesson_id=lesson.id, order_index=0, title="块",
            content_md="x", source_doc_ids=[],
            questions=[{"id": "bq1", "stem": "块题", "type": "true_false",
                        "answer": "true", "knowledge_point_id": point.id}],
        ))
        session.commit()
        question_id, point_id = question.id, point.id
    report = mistake_migration.migrate(engine)
    assert report["created"] == 1
    assert report["lesson_points_created"] == 1
    factory = sessionmaker(bind=engine)
    with factory() as session:
        state = session.scalar(select(MistakeState).where(
            MistakeState.question_id == question_id))
        assert state.point_ids == [point_id]
        mappings = list(session.scalars(select(LessonPoint)))
        assert [(row.point_id) for row in mappings] == [point_id]
    again = mistake_migration.migrate(engine)
    assert again["created"] == 0
    assert again["lesson_points_created"] == 0
    assert again["lesson_points_existing"] == 1
    engine.dispose()


def test_schema_init_is_idempotent(tmp_path, monkeypatch):
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'init.db').as_posix()}")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(db, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False))
    db.init_db()
    db.init_db()  # 重复启动不报错、不重复建表
    from sqlalchemy import inspect
    tables = set(inspect(engine).get_table_names())
    assert {"mistake_states", "daily_task_completions", "lesson_points"} <= tables
    engine.dispose()
