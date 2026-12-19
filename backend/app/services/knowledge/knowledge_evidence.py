"""Six evidence-gated levels and deterministic, auditable history replay.

Full replay derives the highest supported level without consulting current state.
An explicit requested_status is a transition request, limited to one level.
Unknown independence never defaults to an independent answer.
Cross-table keys use source + immutable origin attempt ID + question, rather than
source + question + date: distinct answers on the same date must stay distinct.
"""
from datetime import timedelta, timezone
import hashlib
import json
from uuid import uuid4

from sqlalchemy import select

from ...models import KnowledgeEvidence, KnowledgePoint, Question, now
from ..platform.concurrency import atomic_update
from .memory_lifecycle import is_formal_success, resolve_mastered_failure_memories, resolve_solid_question_skills

STATUSES = ("没接触过", "见过", "能跟做", "能独立做", "熟练稳定", "能讲明白")
SOURCES = {"quiz", "photo", "lesson", "self", "review", "variant", "explain", "correction"}
SPACED_INTERVAL = timedelta(hours=24)
COURSE_FEEDBACK_POINTS = "course_feedback_point_ids"


def quiz_receipt_points(db, attempt, result) -> set[str] | None:
    """Use frozen course attribution when replaying an attempt, including old unverified course rows."""
    from ...models import Course, CourseLesson, Quiz

    if COURSE_FEEDBACK_POINTS in result:
        ids = result[COURSE_FEEDBACK_POINTS]
        return set(ids) if isinstance(ids, list) and all(isinstance(value, str) for value in ids) else set()
    quiz = db.get(Quiz, attempt.quiz_id)
    if quiz is not None and quiz.activity_kind == "formative":
        return set()
    bound = db.scalar(select(CourseLesson.id).join(Course).where(
        CourseLesson.quiz_id == attempt.quiz_id, CourseLesson.user_id == attempt.user_id,
        Course.user_id == attempt.user_id, Course.engine_version == 4,
    ).limit(1))
    return set() if bound else None


def _utc(timestamp):
    return (timestamp.astimezone(timezone.utc).replace(tzinfo=None)
            if timestamp.tzinfo is not None else timestamp)


def unique_evidence(evidence):
    unique = {}
    for row in evidence:
        key = getattr(row, "dedupe_key", None) or row.id
        unique.setdefault((getattr(row, "user_id", None), key), row)
    return sorted(unique.values(), key=lambda row: (_utc(row.created_at), row.id or ""))


def _is_chat_micro(row) -> bool:
    detail = getattr(row, "detail", None)
    return (
        getattr(row, "source", None) == "lesson"
        and isinstance(detail, dict)
        and detail.get("subtype") == "chat_micro"
    )


FORBIDDEN_EVIDENCE_DETAIL_KEYS = frozenset({
    "answer", "expected_answer", "standard_answer", "reference_answer",
    "private_grading_contract", "private_grading_contract_json",
    "grading_contract", "grading_contract_json", "grading_anchors",
    "error_signatures", "error_signatures_json", "private_explanation",
    "explanation", "correct_option", "expected_expr", "expected_value",
    "grading", "self_note", "correct_answer", "reference_steps", "your_answer",
})

SAFE_EVIDENCE_DETAIL_KEYS = frozenset({
    "subtype", "origin_table", "origin_id", "check_id", "session_id",
    "direct_subskill_id", "sub_skill_id", "wisdom_node_id", "family_id",
    "outcome", "matched_signature", "reason_code", "prompt_version",
    "source_ref", "quiz_id", "question_id", "original_question_id",
    "knowledge_point_id", "attempt_id", "quiz_attempt_id", "review_history_id",
    "duration_ms", "difficulty", "assisted", "self_reported_guess",
    "used_hint", "used_answer", "graded", "source", "verdict",
    "hint_level_used", "semantic_verification", "confidence_level",
    "quality", "legacy", "legacy_correct", "promotion_eligible",
})


def sanitize_evidence_detail(detail: dict | None) -> dict:
    """对证据 detail 进行严格正向白名单标量投影，彻底剥离 grading、self_note、答案与私有判分契约。"""
    if not isinstance(detail, dict):
        return {}
    out: dict = {}
    for k, v in detail.items():
        if k in SAFE_EVIDENCE_DETAIL_KEYS and k not in FORBIDDEN_EVIDENCE_DETAIL_KEYS:
            if isinstance(v, (str, int, float, bool)) or v is None:
                out[k] = v
    return out


def calculate_understanding(evidence, explained_at=None):
    rows = unique_evidence(evidence)
    successes = []
    misses = 0
    for row in rows:
        if is_formal_success(row):
            successes.append(row)
            misses = 0
        elif (row.source in {"quiz", "photo", "review"} and row.correct is False
              and row.independent is True and not row.used_hint and not row.used_answer
              and (getattr(row, "detail", None) or {}).get("promotion_eligible", True)):
            misses += 1
            if misses >= 2:
                successes.clear()
    count = len(successes)
    spaced = count >= 2 and _utc(successes[-1].created_at) - _utc(successes[0].created_at) >= SPACED_INTERVAL
    level = 1 if rows else 0
    if any(r.correct is True for r in rows if r.source not in {"self", "explain", "review"} and not _is_chat_micro(r)):
        level = 2
    if count:
        level = 3
    if spaced:
        level = 4
    if spaced and count >= 3 and explained_at is not None:
        level = 5
    return {"understanding_status": STATUSES[level], "score": count,
            "independent_correct_count": count, "evidence_count": len(rows),
            "calibrated": all(getattr(r, "independent", None) is not None and
                (r.correct is not None or r.source in {"self", "explain", "lesson"}) for r in rows)}


def retest_guidance(point, records):
    """Only independent formal evidence can start the 24-hour mastery window."""
    summary = calculate_understanding(records, point.explained_at)
    summary["calibrated"] = summary["calibrated"] and point.calibrated
    count = summary["independent_correct_count"]
    successes = [row for row in unique_evidence(records) if is_formal_success(row)][-count:] if count else []
    due = None
    if records and max(records, key=lambda r: (_utc(r.created_at), r.id)).correct is False:
        action = "relearn"
    elif not successes or not summary["calibrated"]:
        action = "independent_retest"
    elif summary["understanding_status"] in STATUSES[4:]:
        action = "explain" if summary["understanding_status"] == STATUSES[4] else "spaced_review"
    else:
        action = "independent_retest"
        due = _utc(successes[0].created_at) + SPACED_INTERVAL
    return {**summary, "next_action": action, "retest_not_before": due}


def evidence_for_points(db, points):
    if not points:
        return []
    return list(db.scalars(select(KnowledgeEvidence).where(
        KnowledgeEvidence.user_id == points[0].user_id,
        KnowledgeEvidence.knowledge_point_id.in_([p.id for p in points]),
    ).order_by(KnowledgeEvidence.created_at.desc(), KnowledgeEvidence.id.desc())))


def recompute_understanding(db, point, requested_status=None, *, backfill=True):
    if backfill:
        backfill_point(db, point)
    rows = evidence_for_points(db, [point])
    result = calculate_understanding(rows, point.explained_at)
    unsupported = (
        sum(r.correct is False for r in rows if r.source in {"quiz", "photo", "variant", "correction"}) < (point.wrong_count or 0)
        or sum(r.source == "review" and r.correct is not None for r in rows) < (point.review_count or 0)
        or (point.legacy_understanding_status not in {None, "未接触", STATUSES[0]}
            and not result["independent_correct_count"]))
    result["calibrated"] = result["calibrated"] and not bool(unsupported)
    reason = None
    request_key = None
    if requested_status is not None:
        if requested_status not in STATUSES:
            raise ValueError("未知掌握度档位")
        request_key = hashlib.sha256(json.dumps([requested_status, str(point.explained_at),
            sorted([r.id, r.source, r.correct, r.independent, r.used_hint, r.used_answer, str(r.created_at)] for r in rows)],
            ensure_ascii=False).encode()).hexdigest()
        from ...models import LearningEvent
        previous = db.scalar(select(LearningEvent).where(LearningEvent.user_id == point.user_id,
            LearningEvent.idempotency_key == f"mastery:{point.id}:{request_key}"))
        if previous is not None:
            return previous.detail["result"]
        if point.status_request_key == request_key:
            result.update(understanding_status=point.understanding_status, calibrated=point.calibrated,
                          status_reason=point.status_reason)
            return result
        current = STATUSES.index(point.understanding_status) if point.understanding_status in STATUSES else 0
        requested = STATUSES.index(requested_status)
        supported = STATUSES.index(result["understanding_status"])
        reasons = []
        if requested > current + 1:
            reasons.append("跳档请求已压回：一次最多晋升一档")
        if requested > supported:
            reasons.append("证据门禁未满足，已压回可认证档位")
        reason = "；".join(reasons) or None
        result["understanding_status"] = STATUSES[min(requested, current + 1, supported)]
    if not result["calibrated"]:
        reason = (reason + "；" if reason else "") + "历史独立性或作答流水缺失，待校准"
    changes = {"understanding_status": result["understanding_status"], "calibrated": result["calibrated"]}
    if request_key is not None:
        changes["status_request_key"] = request_key
    if requested_status is not None or reason is not None:
        changes["status_reason"] = reason
    changes = {field: value for field, value in changes.items() if getattr(point, field) != value}
    if changes:
        atomic_update(db, point, changes)
    if result["understanding_status"] in STATUSES[4:]:
        latest_success = max((_utc(row.created_at) for row in rows if is_formal_success(row)), default=None)
        if latest_success is not None:
            resolve_mastered_failure_memories(db, point.user_id, knowledge_point_id=point.id,
                                             evidence_at=latest_success)
    if requested_status is not None:
        from ...models import LearningEvent
        result["status_reason"] = point.status_reason
        db.add(LearningEvent(user_id=point.user_id, subject_id=point.subject_id,
            knowledge_point_id=point.id, kind="mastery", detail={"requested_status": requested_status,
                "understanding_status": result["understanding_status"], "reason": reason,
                "evidence_ids": [r.id for r in rows], "result": dict(result)},
            idempotency_key=f"mastery:{point.id}:{request_key}"))
        db.flush()
    result["status_reason"] = point.status_reason
    return result


def add_evidence(db, point, *, source, dedupe_key, correct=None, independent=None,
                 used_hint=False, used_answer=False, question_id=None, created_at=None,
                 duration_ms=None, difficulty=None, detail=None):
    if source not in SOURCES:
        raise ValueError("未知证据来源")
    existing = db.scalar(select(KnowledgeEvidence).where(
        KnowledgeEvidence.user_id == point.user_id, KnowledgeEvidence.knowledge_point_id == point.id,
        KnowledgeEvidence.dedupe_key == dedupe_key))
    if existing is not None:
        return existing
    question = db.get(Question, question_id) if question_id else None
    if question is None or question.user_id != point.user_id:
        question_id = None
    if used_hint or used_answer:
        independent = False
    from ..wisdom import wisdom_spine as formal
    if question_id and source in {"quiz", "photo", "review"}:
        detail = formal.enrich(db, point, question, source, independent, detail or {})
    row = KnowledgeEvidence(user_id=point.user_id, knowledge_point_id=point.id,
        question_id=question_id, source=source, dedupe_key=dedupe_key, correct=correct,
        independent=independent, used_hint=used_hint, used_answer=used_answer,
        duration_ms=duration_ms, difficulty=difficulty, created_at=created_at or now(), detail=detail or {})
    db.add(row)
    db.flush()
    if question_id and source in {"quiz", "photo", "review"}:
        formal.followup(db, row)
    from .mastery_map import evolve
    evolve(db, point, row)
    resolve_solid_question_skills(db, row)
    return row


def is_reported_guess(value):
    return value == "guess" or value is True


def record_question_evidence(db, question, *, source, correct, used_hint=False,
                             used_answer=False, duration_ms=None, difficulty=None,
                             dedupe_key=None, created_at=None, detail=None,
                             confidence_level=None, self_note=None, self_reported_guess=None):
    from .knowledge import points_for_question
    key = dedupe_key or "answer:" + str(uuid4())
    lucky_guess = confidence_level in {"guessed", "eliminated"}
    independent = not (used_hint or used_answer or lucky_guess or is_reported_guess(self_reported_guess))
    merged_detail = sanitize_evidence_detail(detail)
    if confidence_level is not None:
        merged_detail["confidence_level"] = confidence_level
    if self_reported_guess is not None:
        merged_detail["self_reported_guess"] = self_reported_guess
    points = points_for_question(db, question)
    for point in points:
        from ..automation import active_retest, track
        task = active_retest(db, point, question)
        before = point.understanding_status
        effective = "quiz" if task and source == "variant" else source
        fresh = not db.scalar(select(KnowledgeEvidence.id).filter_by(user_id=point.user_id, knowledge_point_id=point.id, dedupe_key=key))
        evidence = add_evidence(db, point, source=effective, correct=correct,
            independent=independent, used_hint=used_hint,
            used_answer=used_answer, question_id=question.id, dedupe_key=key,
            duration_ms=duration_ms, difficulty=question.difficulty or difficulty,
            created_at=created_at, detail=merged_detail)
        if fresh:
            track(db, point, question, source, correct, independent, merged_detail, verified=task)
        recompute_understanding(db, point, backfill=False)
        if task and task.status == "passed" and evidence.independent:
            question.mastery_transition = dict(task_id=task.id, point_id=point.id, before=before, after=point.understanding_status)
    return bool(points)


def record_chat_micro_evidence(
    db,
    point,
    *,
    check_id: str,
    correct: bool | None,
    independent: bool = False,
    used_hint: bool = False,
    used_answer: bool = False,
    session_id: str | None = None,
    direct_subskill_id: str | None = None,
    family_id: str | None = None,
    outcome: str | None = None,
    matched_signature: str | None = None,
    idempotency_key: str | None = None,
    created_at=None,
    duration_ms: int | None = None,
    difficulty: str | None = None,
    detail: dict | None = None,
    refresh: bool = True,
):
    """受控写入 S1 对话微检验（chat_micro）证据：仅记录引用 ID，严禁写入私有答案或判分契约。"""
    point_row = db.get(KnowledgePoint, point) if isinstance(point, str) else point
    if point_row is None:
        raise ValueError("知识点不存在")
    if not check_id or not str(check_id).strip():
        raise ValueError("check_id 不能为空")
    clean_check_id = str(check_id).strip()
    dedupe_key = f"chat_micro:{clean_check_id}"
    safe_detail = sanitize_evidence_detail(detail)
    safe_detail.update({
        "subtype": "chat_micro",
        "origin_table": "wisdom_micro_checks",
        "origin_id": clean_check_id,
        "check_id": clean_check_id,
    })
    for key, val in (
        ("session_id", session_id),
        ("direct_subskill_id", direct_subskill_id),
        ("family_id", family_id),
        ("outcome", outcome),
        ("matched_signature", matched_signature),
    ):
        if val is not None:
            safe_detail[key] = val
    is_independent = bool(independent and not used_hint and not used_answer)
    row = add_evidence(
        db,
        point_row,
        source="lesson",
        dedupe_key=dedupe_key,
        correct=correct,
        independent=is_independent,
        used_hint=used_hint,
        used_answer=used_answer,
        created_at=created_at,
        duration_ms=duration_ms,
        difficulty=difficulty,
        detail=safe_detail,
    )
    if refresh:
        recompute_understanding(db, point_row, backfill=False)
    return row


def _independence(data):
    if (data.get("used_hint") is True or data.get("used_answer") is True
            or is_reported_guess(data.get("self_reported_guess"))):
        return False
    if "independent" in data:
        return data["independent"] if type(data["independent"]) is bool else None
    if type(data.get("used_hint")) is bool and type(data.get("used_answer")) is bool:
        return not data["used_hint"] and not data["used_answer"]
    return None


def _block_point_ids(db, block_id, user_id, question_id=None):
    from ...models import Course, LectureBlock
    block = db.scalar(select(LectureBlock).join(Course).where(
        LectureBlock.id == block_id, Course.user_id == user_id)) if block_id else None
    if block is None:
        return set()
    return {q.get("knowledge_point_id") for q in block.questions or [] if isinstance(q, dict)
            and (question_id is None or str(q.get("id") or q.get("question_id")) == str(question_id))
            and q.get("knowledge_point_id")}


def _event_points(db, event):
    from .knowledge import points_for_question
    data = event.detail or {}
    point_id = event.knowledge_point_id or data.get("knowledge_point_id")
    question_id = event.question_id or data.get("question_id")
    ids = {point_id} if point_id else set()
    question = db.get(Question, question_id) if question_id else None
    if question is not None and question.user_id == event.user_id:
        ids.update(p.id for p in points_for_question(db, question))
    ids.update(_block_point_ids(db, event.block_id, event.user_id, question_id))
    return list(db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.id.in_(ids), KnowledgePoint.user_id == event.user_id))) if ids else []


def record_learning_event(db, event, *, refresh=True):
    db.flush()
    data = event.detail or {}
    if data.get("session_id") or event.kind not in {
        "note", "summary", "chat", "practice", "lecture", "check", "retention", "photo", "quiz", "review"}:
        return  # Session turns own the evidence, not their summary mirror.
    source = data.get("source") if data.get("source") in SOURCES else (
        "self" if event.kind in {"note", "summary", "chat"} else "lesson")
    from ...models import BlockAttempt, QuizAttempt, ReviewHistory, ReviewItem
    original = data.get("attempt_id")
    quiz_id = data.get("quiz_attempt_id") or (original if source in {"quiz", "variant"} and db.get(QuizAttempt, original) else None)
    review_id = data.get("review_history_id") or (original if source == "review" and db.get(ReviewHistory, original) else None)
    block_id = original if original and db.get(BlockAttempt, original) else None
    qid = event.question_id or data.get("question_id")
    original_quiz = db.get(QuizAttempt, quiz_id) if quiz_id else None
    question = db.get(Question, qid) if qid else None
    quiz_valid = (original_quiz is not None and original_quiz.user_id == event.user_id
        and question is not None and question.user_id == event.user_id and question.quiz_id == original_quiz.quiz_id
        and (qid in (original_quiz.answers or {}) or any(r.get("question_id") == qid for r in original_quiz.results or [])))
    if not quiz_valid:
        quiz_id = None
    original_block = db.get(BlockAttempt, block_id) if block_id else None
    if original_block is None or original_block.user_id != event.user_id or original_block.block_id != event.block_id or original_block.question_id != qid:
        block_id = None
    original_review = db.get(ReviewHistory, review_id) if review_id else None
    item = db.get(ReviewItem, original_review.review_item_id) if original_review else None
    if original_review is None or original_review.user_id != event.user_id or item is None or item.user_id != event.user_id or item.question_id != qid:
        review_id = None
    correct, independent = event.correct, _independence(data) if event.correct is not None else None
    quiz_points = None
    if source in {"quiz", "variant"}:
        if not quiz_id:
            source, independent = "lesson", None
        else:
            result = next((r for r in original_quiz.results or [] if r.get("question_id") == qid), {})
            if original_quiz.contract_version == 1 and (
                original_quiz.status != "submitted" or result.get("grading_status") != "graded"
                or not (original_quiz.answers or {}).get(qid, "").strip()):
                return
            quiz_points = quiz_receipt_points(db, original_quiz, result)
            if quiz_points is not None and not quiz_points:
                return
            correct = result.get("correct") if result.get("grading_status") != "pending" else None
            independent = True if quiz_points else _independence(result)
            if qid not in (original_quiz.answers or {}) and not any(k in result for k in ("your_answer", "my_answer", "answer")):
                independent = None
    if refresh and source in {"self", "lesson"} and event.correct is None and not event.question_id:
        independent = False  # New non-answer exposure is explicitly auxiliary.
    key = ("block:" + str(block_id) if block_id else
           "quiz:" + str(quiz_id) + ":" + str(qid) if quiz_id else
           "review:" + str(review_id) if review_id else "event:" + event.id)
    for point in _event_points(db, event):
        if quiz_points is not None and point.id not in quiz_points:
            continue
        add_evidence(db, point, source=source, dedupe_key=key, correct=correct,
            independent=independent,
            used_hint=data.get("used_hint") is True, used_answer=data.get("used_answer") is True,
            question_id=qid, created_at=event.created_at, duration_ms=event.duration_ms,
            difficulty=data.get("difficulty"), detail={**data, "origin_table": "learning_events", "origin_id": event.id,
                "question_summary": data.get("question") or data.get("question_text"), "original_question_id": event.question_id})
        if refresh:
            recompute_understanding(db, point, backfill=False)


def backfill_session(db, row, *, point=None, refresh=False):
    from ...models import SessionTurn
    ids = _block_point_ids(db, row.block_id, row.user_id)
    rubric = row.rubric or {}
    ids.update(rubric.get("knowledge_point_ids") or [])
    if rubric.get("knowledge_point_id"):
        ids.add(rubric["knowledge_point_id"])
    questions = rubric.get("questions") or {}
    for question in questions.values() if isinstance(questions, dict) else []:
        if isinstance(question, dict) and question.get("knowledge_point_id"):
            ids.add(question["knowledge_point_id"])
    points = list(db.scalars(select(KnowledgePoint).where(KnowledgePoint.user_id == row.user_id,
        KnowledgePoint.id.in_(ids)))) if ids else []
    if point is not None:
        points = [p for p in points if p.id == point.id]
    turns = list(db.scalars(select(SessionTurn).where(SessionTurn.session_id == row.id).order_by(SessionTurn.idx)))
    attempts = [t for t in turns if t.role == "student"]
    for kp in points:
        # Exposure markers are superseded by attributable student turns.
        marker = db.scalar(select(KnowledgeEvidence).where(KnowledgeEvidence.user_id == kp.user_id,
            KnowledgeEvidence.knowledge_point_id == kp.id, KnowledgeEvidence.dedupe_key == "session:" + row.id))
        relevant = []
        for turn in attempts:
            data = turn.payload or {}
            qid = data.get("question_id")
            q = questions.get(qid, {}) if isinstance(questions, dict) else {}
            if q.get("knowledge_point_id") and q["knowledge_point_id"] != kp.id:
                continue
            relevant.append(turn)
            revealed = any(t.idx < turn.idx and t.kind == "reveal" and (t.payload or {}).get("question_id") == qid for t in turns)
            verdict = data.get("verdict")
            independent = (verdict == "independent" and data.get("hint_level_used") == 0 and not revealed
                           if verdict in {"independent", "hint_dependent", "wrong"} else None)
            add_evidence(db, kp, source="variant" if turn.kind == "variant" else "lesson",
                dedupe_key="session-turn:" + turn.id,
                correct=True if verdict in {"independent", "hint_dependent"} else False if verdict == "wrong" else None,
                independent=independent, used_hint=(data.get("hint_level_used") or 0) > 0,
                used_answer=revealed, created_at=turn.created_at,
                detail={**data, "origin_table": "session_turns", "origin_id": turn.id, "session_id": row.id,
                        "question_summary": q.get("prompt"), "original_question_id": qid})
        if relevant and marker is not None:
            db.delete(marker)
            db.flush()
        if not relevant:
            add_evidence(db, kp, source="lesson", dedupe_key="session:" + row.id, independent=None,
                created_at=row.created_at, detail={"origin_table": "teaching_sessions", "origin_id": row.id,
                                                  "reason": "会话存在不能证明独立正确"})
        if refresh:
            recompute_understanding(db, kp, backfill=False)


def backfill_point(db, point):
    from ...models import (BlockAttempt, KnowledgePointQuestion, LearningEvent, QuizAttempt,
                          ReviewHistory, ReviewItem, TeachingSession)
    questions = {q.id: q for q in db.scalars(select(Question).join(KnowledgePointQuestion).where(
        KnowledgePointQuestion.knowledge_point_id == point.id, Question.user_id == point.user_id))}
    existing = evidence_for_points(db, [point])
    for attempt in db.scalars(select(QuizAttempt).where(QuizAttempt.user_id == point.user_id,
            QuizAttempt.status == "submitted",
            QuizAttempt.quiz_id.in_({q.quiz_id for q in questions.values()}))):
        results = {item.get("question_id"): item for item in (attempt.results or []) if isinstance(item, dict)}
        for qid, question in questions.items():
            if question.quiz_id != attempt.quiz_id:
                continue
            result = results.get(qid, {})
            quiz_points = quiz_receipt_points(db, attempt, result)
            if quiz_points is not None and point.id not in quiz_points:
                continue
            if attempt.contract_version == 1 and (result.get("grading_status") != "graded"
                    or not (attempt.answers or {}).get(qid, "").strip()):
                continue
            if attempt.contract_version == 1 and not any(
                    q.get("id") == qid and point.id in q.get("point_ids", []) for q in attempt.question_snapshot or []):
                continue
            if result.get("grading_status") == "pending":
                continue
            if qid not in (attempt.answers or {}) and not result:
                continue
            legacy = next((e for e in existing if (not e.dedupe_key or e.dedupe_key.startswith("legacy:")) and e.question_id == qid
                and e.source in {"quiz", "variant"} and abs((_utc(e.created_at) - _utc(attempt.submitted_at)).total_seconds()) < 2), None)
            key = f"quiz:{attempt.id}:{qid}"
            if legacy is not None:
                legacy.dedupe_key = key
                legacy.detail = {**(legacy.detail or {}), "origin_table": "quiz_attempts", "origin_id": attempt.id}
                continue
            source = result.get("evidence_source", "quiz")
            independence = True if quiz_points else _independence(result)
            if qid not in (attempt.answers or {}) and not any(k in result for k in ("your_answer", "my_answer", "answer")):
                independence = None
            add_evidence(db, point, source=source if source in SOURCES else "quiz", dedupe_key=key,
                question_id=qid, correct=result.get("correct") if type(result.get("correct")) is bool else None,
                independent=independence, used_hint=result.get("used_hint") is True,
                used_answer=result.get("used_answer") is True, created_at=attempt.submitted_at,
                difficulty=question.difficulty, duration_ms=result.get("duration_ms"),
                detail={"origin_table": "quiz_attempts", "origin_id": attempt.id,
                        "answer": (attempt.answers or {}).get(qid), "grading": result, "question_summary": question.stem})
    for item in db.scalars(select(ReviewItem).where(ReviewItem.user_id == point.user_id,
            ReviewItem.question_id.in_(questions))):
        history = list(db.scalars(select(ReviewHistory).where(ReviewHistory.user_id == point.user_id,
            ReviewHistory.review_item_id == item.id)))
        for entry in history:
            legacy = next((e for e in existing if (not e.dedupe_key or e.dedupe_key.startswith("legacy:")) and e.source == "review"
                and e.question_id == item.question_id and abs((_utc(e.created_at) - _utc(entry.created_at)).total_seconds()) < 2), None)
            if legacy:
                legacy.dedupe_key = "review:" + entry.id
                legacy.detail = {**(legacy.detail or {}), "origin_table": "review_history", "origin_id": entry.id}
                continue
            add_evidence(db, point, source="review", dedupe_key="review:" + entry.id,
                question_id=item.question_id, correct=entry.correct, independent=None, created_at=entry.created_at,
                detail={"origin_table": "review_history", "origin_id": entry.id, "answer": entry.answer,
                        "quality": entry.quality, "question_summary": questions[item.question_id].stem})
        if not history and not any(e.question_id == item.question_id for e in evidence_for_points(db, [point])):
            add_evidence(db, point, source="review", dedupe_key="review-item:" + item.id,
                question_id=item.question_id, independent=None, created_at=item.created_at,
                detail={"origin_table": "review_items", "origin_id": item.id, "reason": "仅排期，无原始作答"})
    events = list(db.scalars(select(LearningEvent).where(LearningEvent.user_id == point.user_id)))
    for event in events:
        if any(p.id == point.id for p in _event_points(db, event)):
            record_learning_event(db, event, refresh=False)
    for attempt in db.scalars(select(BlockAttempt).where(BlockAttempt.user_id == point.user_id)):
        if point.id not in _block_point_ids(db, attempt.block_id, point.user_id, attempt.question_id):
            continue
        if any((e.detail or {}).get("attempt_id") == attempt.id for e in events):
            continue
        add_evidence(db, point, source="lesson", dedupe_key="block:" + attempt.id,
            independent=None, used_hint=attempt.used_hint, created_at=attempt.created_at,
            duration_ms=attempt.duration_ms, detail={"origin_table": "block_attempts", "origin_id": attempt.id,
                "answer": attempt.answer, "legacy_correct": attempt.correct,
                "reason": "旧作答缺少可靠判分/看答案标记", "original_question_id": attempt.question_id})
    for row in db.scalars(select(TeachingSession).where(TeachingSession.user_id == point.user_id)):
        backfill_session(db, row, point=point)
    db.flush()


def recompute_all(db, user_id):
    points = list(db.scalars(select(KnowledgePoint).where(KnowledgePoint.user_id == user_id).order_by(KnowledgePoint.id)))
    before = sum(len(evidence_for_points(db, [p])) for p in points)
    results = [{"knowledge_point_id": p.id, **recompute_understanding(db, p)} for p in points]
    return {"points": len(points), "evidence_count": sum(r["evidence_count"] for r in results),
            "inserted_evidence": sum(r["evidence_count"] for r in results) - before,
            "uncalibrated": sum(not r["calibrated"] for r in results), "results": results}
