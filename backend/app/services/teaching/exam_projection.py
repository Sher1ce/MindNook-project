"""教域：考试建议时长、题面和结果白名单；内部评分快照永不直接序列化。"""
import math
from collections import Counter
from datetime import timezone

from ...schemas.exam import ExamQuestion


def estimate(questions):
    groups = Counter()
    for q in questions:
        kind = q["type"] if isinstance(q, dict) else q.type
        difficulty = q.get("difficulty") if isinstance(q, dict) else q.difficulty
        seconds = (90 if kind in {"single_choice", "true_false"} else 120
                   if kind == "fill_blank" else {"easy": 240, "medium": 360, "hard": 540}.get(difficulty, 360))
        groups[kind, difficulty if kind in {"short_answer", "calculation"} else None, seconds] += 1
    basis = [{"type": kind, "difficulty": difficulty, "count": count,
              "per_question_seconds": seconds,
              "note": "缺少难度，按 medium" if difficulty is None and kind in {"short_answer", "calculation"} else None}
             for (kind, difficulty, seconds), count in groups.items()]
    return {"suggested_seconds": sum(r["count"] * r["per_question_seconds"] for r in basis) + 600,
            "basis": basis, "buffer_seconds": 600, "duration_rule_version": 1}


def iso(value):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


def public_questions(snapshot):
    return [ExamQuestion.model_validate({key: q[key] for key in ExamQuestion.model_fields}).model_dump()
            for q in snapshot or []]


def public_results(attempt, *, revealed=False):
    keys = {"question_id", "your_answer", "grading_status", "correct", "score"}
    if revealed:
        keys |= {"correct_answer", "explanation", "source_quote", "reference_answer", "answer_source",
                 "reference_citations", "reference_steps", "reference_confidence", "reference_warnings"}
    references = {}
    if revealed:
        for q in attempt.question_snapshot or []:
            references[q["id"]] = {"correct_answer": q.get("answer", ""), "reference_answer": q.get("answer", ""),
                "explanation": q.get("explanation", ""), "source_quote": q.get("source_quote"),
                **q.get("reference", {})}
    return [{key: value for key, value in {**references.get(result["question_id"], {}), **result}.items()
             if key in keys} for result in attempt.results or []]


def progress(attempt, stamp):
    active = attempt.status == "in_progress"
    end = attempt.submitted_at or stamp
    elapsed = max(0, int((end - attempt.started_at).total_seconds()))
    remaining = max(0, math.ceil((attempt.deadline_at - stamp).total_seconds())) if active and attempt.deadline_at else None
    timing = estimate(attempt.question_snapshot or [])
    result = dict(quiz_id=attempt.quiz_id, attempt_id=attempt.id, activity_kind=attempt.activity_kind,
                  contract_version=1, status=attempt.status, mode=attempt.mode,
                  timing_choice=attempt.timing_choice, time_limit_seconds=attempt.time_limit_seconds,
                  started_at=iso(attempt.started_at), deadline_at=iso(attempt.deadline_at),
                  submitted_at=iso(attempt.submitted_at), finalized_at=iso(attempt.finalized_at),
                  server_now=iso(stamp), elapsed_seconds=elapsed, remaining_seconds=remaining,
                  draft_revision=attempt.version, revision=attempt.version,
                  draft_saved_at=iso(attempt.draft_saved_at),
                  draft={key: value["answer"] for key, value in (attempt.draft_json.get("answers") or {}).items()},
                  locks={"ask": active, "visualization": active}, **timing)
    if active:
        result["questions"] = public_questions(attempt.question_snapshot)
        return result
    rows = attempt.results or []
    graded = [r for r in rows if r["grading_status"] == "graded"]
    unanswered = sum(r["grading_status"] == "unanswered" for r in rows)
    correct = sum(r["correct"] is True for r in graded)
    incorrect = len(graded) - correct
    result.update(submitted_mode=attempt.submitted_mode, submit_reason=attempt.submitted_mode,
                  grading_state=attempt.grading_state, score=attempt.score, total=len(rows),
                  correct=correct, incorrect=incorrect, unanswered=unanswered,
                  correct_count=correct, wrong_count=incorrect, unanswered_count=unanswered,
                  answered_count=len(rows) - unanswered, graded_count=len(graded),
                  pending_count=len(rows) - unanswered - len(graded),
                  accuracy=correct / len(graded) if graded else None,
                  timeout_unanswered=attempt.timeout_unanswered,
                  message=f"超时未答 {attempt.timeout_unanswered} 题" if attempt.submitted_mode == "timeout" else None,
                  results=public_results(attempt), revealed_at=iso(attempt.revealed_at))
    return result
