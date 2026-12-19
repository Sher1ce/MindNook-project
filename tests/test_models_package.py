"""shared: model facade registration, DDL side effects and init_db compatibility."""
import json
from pathlib import Path
import subprocess
import sys

from sqlalchemy import inspect, select, text

from app import db, models


def test_models_facade_cold_import_registers_original_tables():
    """Cold import registers original tables and the Q1/Q9/Q11 additive models."""
    code = """
import json
from app import models
print(json.dumps(sorted(models.Base.metadata.tables)))
assert len(models.__all__) == len(set(models.__all__))
assert all(hasattr(models, name) for name in models.__all__)
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1] / "backend",
        capture_output=True, text=True, check=True,
    )
    assert set(json.loads(result.stdout)) == set("""
        agent_confirmations agent_events agent_runs agent_steps artifact_revisions artifacts
        chat_card_drafts chat_drills course_discussions course_spec_drafts
        analogies answer_corrections archive_jobs block_attempts cards chapters
        chat_messages chat_sessions chunks course_lessons courses daily_quotes
        daily_task_completions documents good_questions idempotent_requests
        knowledge_drafts knowledge_evidence knowledge_notes knowledge_points
        kp_documents kp_questions learning_events lecture_blocks lesson_points
        mistake_states paper_analyses paper_comparisons paper_guides profiles question_variants
        questions quiz_attempts quizzes quote_favorites quote_preferences
        review_history review_items session_turns subject_assistants subjects
        teaching_sessions today_knowledge_completions user_settings user_words
        users web_usage word_example_cache word_reviews writing_submissions writing_tasks
        ai_hint_ledger ai_notes word_goals word_task_completions word_stage_quizzes
        word_plan_days word_learning_sessions knowledge_prerequisites
        learning_search_items learner_adjustments today_intents
        learning_signals teaching_suggestions automation_jobs exam_policy_overrides
        retest_tasks automation_events
    """.split())


def test_init_db_still_idempotent_and_legacy_udfs_work(client):
    """Repeated startup must preserve schema and rows on the same SQLite DB."""
    with db.SessionLocal() as session:
        subject = models.Subject(name="R6 retained subject")
        session.add(subject)
        session.commit()
        subject_id = subject.id

    def schema():
        with db.engine.connect() as connection:
            return connection.execute(text(
                "SELECT type, name, tbl_name, sql FROM sqlite_master "
                "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
            )).all()

    before = schema()
    db.init_db()
    db.init_db()
    assert schema() == before
    with db.SessionLocal() as session:
        assert session.scalar(select(models.Subject.name).where(
            models.Subject.id == subject_id)) == "R6 retained subject"
    with db.engine.connect() as connection:
        assert connection.scalar(text("SELECT casefold('AbC')")) == "abc"
        assert connection.scalar(text("SELECT knowledge_mastery(0, 0, 0, NULL)")) == 50.0


def test_create_all_still_repairs_missing_analogy_index(client):
    """The moved after_create listener must also run for existing tables."""
    name = "ix_analogies_user_point_created"
    with db.engine.begin() as connection:
        connection.execute(text(f'DROP INDEX "{name}"'))
    assert name not in {i["name"] for i in inspect(db.engine).get_indexes("analogies")}
    models.Base.metadata.create_all(db.engine)
    assert name in {i["name"] for i in inspect(db.engine).get_indexes("analogies")}
