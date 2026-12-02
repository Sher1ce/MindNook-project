"""教域：封卷后独立判分、租约 fencing、已判作答副作用原子落库。"""
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from functools import partial
from types import SimpleNamespace

from sqlalchemy import select, update

from ...models import KnowledgePoint, Question, QuizAttempt, new_id, now
from ..knowledge import knowledge_evidence
from . import quiz
from .quiz import record_wrongs

logger = logging.getLogger(__name__)
LEASE_SECONDS = 300
MAX_QUESTIONS_PER_PASS = 5


def grade_question(*args, **kwargs):
    # Keep the exam hook while resolving the shared grader at call time.
    return quiz.grade_question(*args, **kwargs)


def _grade_task(identifier, task):
    question, answer = task
    question_id = question["id"]
    try:
        grade = grade_question(SimpleNamespace(**question), answer, question["answer"])
        return question_id, (grade.correct, round(100 * grade.credit, 2), grade.explanation)
    except Exception:
        logger.warning("考试判分暂不可用 attempt=%s question=%s", identifier, question_id, exc_info=True)
        return question_id, None


def grade_attempt(db, attempt):
    """只由 submit/reconcile 调用；失败保留 pending，可重试且不重写已判题。"""
    identifier = attempt.id
    token, stamp = new_id(), now()
    db.commit()
    claimed = db.execute(update(QuizAttempt).where(
        QuizAttempt.id == identifier, QuizAttempt.status == "submitted",
        QuizAttempt.grading_state != "complete",
        (QuizAttempt.judging_token.is_(None) | (QuizAttempt.lease_expires_at <= stamp)),
    ).values(judging_token=token, lease_expires_at=stamp + timedelta(seconds=LEASE_SECONDS), grading_state="running"))
    db.commit()
    if claimed.rowcount != 1:
        return db.get(QuizAttempt, identifier, populate_existing=True)
    db.refresh(attempt)
    snapshots = {q["id"]: q for q in attempt.question_snapshot}
    rows = [dict(r) for r in attempt.results]
    db.commit()  # No transaction/SQLite write lock during LLM calls.
    local_tasks, llm_tasks = [], []
    dispatch_deadline = stamp + timedelta(seconds=LEASE_SECONDS - 60)
    for result in rows:
        if result["grading_status"] != "pending":
            continue
        q = snapshots[result["question_id"]]
        if not (q.get("answer") or "").strip():
            continue
        if len(local_tasks) + len(llm_tasks) >= MAX_QUESTIONS_PER_PASS or now() >= dispatch_deadline:
            break
        # Only detached grading inputs cross the worker boundary.
        question = {field: q.get(field) for field in ("id", "type", "stem", "answer", "explanation", "source_quote")}
        tasks = llm_tasks if question["type"] in quiz.SUBJECTIVE_TYPES and result["your_answer"].strip() else local_tasks
        tasks.append((question, result["your_answer"]))
    judge = partial(_grade_task, identifier)
    grades = dict(map(judge, local_tasks))
    if len(llm_tasks) > 1:
        with ThreadPoolExecutor(max_workers=min(4, len(llm_tasks))) as pool:
            grades.update(pool.map(judge, llm_tasks))
    else:
        grades.update(map(judge, llm_tasks))
    # Acquire the write lock and re-check token/lease AFTER potentially slow grading.
    db.execute(update(QuizAttempt).where(QuizAttempt.id == identifier).values(id=identifier))
    db.refresh(attempt)
    if attempt.judging_token != token or not attempt.lease_expires_at or attempt.lease_expires_at <= now():
        db.rollback()
        return db.get(QuizAttempt, identifier, populate_existing=True)
    previous = {r["question_id"]: r for r in attempt.results}
    try:
        for result in rows:
            question_id = result["question_id"]
            grade = grades.get(question_id)
            if grade is None or previous[question_id]["grading_status"] != "pending":
                continue
            q = snapshots[question_id]
            correct, score, explanation = grade
            result.update(grading_status="graded", correct=correct, score=score,
                          correct_answer=q["answer"], reference_answer=q["answer"],
                          explanation=explanation, source_quote=q.get("source_quote"),
                          **{k: v for k, v in q.get("reference", {}).items() if k != "reference_answer"})
            question = db.get(Question, q["id"])
            flags = attempt.draft_json.get("assistance", {}).get(q["id"], {})
            used_hint = flags.get("used_hint", False)
            used_answer = flags.get("used_answer", False) or q.get("prior_exposure", False)
            independent = False if used_hint or used_answer else None
            result.update(used_hint=used_hint, used_answer=used_answer, independent=independent, evidence_source="quiz")
            for point in db.scalars(select(KnowledgePoint).where(
                KnowledgePoint.id.in_(q["point_ids"]), KnowledgePoint.user_id == attempt.user_id)):
                knowledge_evidence.add_evidence(
                    db, point, source="quiz", correct=result["correct"], independent=independent,
                    used_hint=used_hint, used_answer=used_answer, question_id=q["id"],
                    dedupe_key=f"quiz:{identifier}:{q['id']}", created_at=attempt.submitted_at,
                    difficulty=q.get("difficulty"), detail={"origin_table": "quiz_attempts", "origin_id": identifier,
                        "answer": result["your_answer"], "question_summary": q["stem"], "mode": attempt.mode,
                        "activity_kind": "summative", "submit_reason": attempt.submitted_mode})
                knowledge_evidence.recompute_understanding(db, point, backfill=False)
            if not result["correct"] and question is not None and question.user_id == attempt.user_id:
                from ..knowledge.knowledge import record_quiz_errors
                from ..review.mistake_states import record_wrong_answer, subject_id_for_question
                record_wrongs(db, [question])
                record_quiz_errors(db, [question], attempt.user_id)
                record_wrong_answer(db, user_id=attempt.user_id, kind="quiz_attempt", ref_id=identifier,
                    question=SimpleNamespace(**{**q, "user_id": attempt.user_id}),
                    answer=result["your_answer"], graded=True, correct=False, independent=independent,
                    subject_id=subject_id_for_question(db, question), occurred_at=attempt.submitted_at,
                    point_ids=q["point_ids"],
                    source="quiz", reference_answer=q["answer"])
        graded = [r["score"] for r in rows if r["grading_status"] == "graded"]
        attempt.results = rows
        attempt.score = round(sum(graded) / len(graded), 2) if graded else None
        pending = any(r["grading_status"] == "pending" for r in rows)
        attempt.grading_state = "partial" if pending and graded else "pending" if pending else "complete"
        attempt.judging_token = None
        attempt.lease_expires_at = None
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("考试判分写入失败，已封卷答案保留 attempt=%s", identifier)
        db.execute(update(QuizAttempt).where(QuizAttempt.id == identifier, QuizAttempt.judging_token == token).values(
            judging_token=None, lease_expires_at=None, grading_state="pending"))
        db.commit()
    return db.get(QuizAttempt, identifier, populate_existing=True)
