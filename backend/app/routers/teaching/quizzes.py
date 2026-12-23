from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from ...config import get_settings
from ...db import get_db
from ...models import KnowledgePoint, KnowledgePointQuestion, Question, QuestionVariant, Quiz, QuizAttempt, now
from ...schemas.exam import ExamDraft, ExamStart, ExamSubmit
from ...schemas import AnswerCorrectionIn, AnswerReference, GradeResult, OK, QuestionOut, QuizAttemptOut, QuizIn, QuizOut, QuizSummary, SubmitIn, SubmitOut, VariantOut
from ...services.platform.auth_context import current_user_id
from ...services.materials.documents import owned, validate_documents
from ...services.teaching.quiz import SUBJECTIVE_TYPES, generate_questions, grade_question, record_wrongs
from ...services.knowledge.knowledge import question_refs, record_quiz_errors
from ...services.materials.retrieval import retrieve
from ...services.materials.chapters import chapter_name
from ...services.teaching import adaptive, course_feedback, exam_guard, exam_mode, exam_projection, quiz_export
from ...services.platform import idempotency
from ...services.agent import workspace
from ...services.teaching.answer_key import answer_document_scope, reference_fields, resolve_answer, save_correction
from ...services.knowledge.evidence_policy import compute_independence
from ...services.knowledge.knowledge_evidence import COURSE_FEEDBACK_POINTS, record_question_evidence
from ...services.teaching.good_questions import auto_suggest_questions
from ...services.teaching.variants import generate_variant
from ...services.teaching.plan_execution import validate_plan_context

router = APIRouter(prefix="/quizzes", tags=["自测"])
variants_router = APIRouter(prefix="/variants", tags=["变式题"])


def questions_for(db: Session, quiz_id: str):
    return db.scalars(select(Question).where(
        Question.quiz_id == quiz_id, Question.user_id == current_user_id(),
    ).order_by(Question.ordinal)).all()


def quiz_out(db: Session, quiz: Quiz):
    exam_mode.reconcile_expired(db)
    active = exam_mode.active_for(db)
    if quiz.activity_kind == "summative" or (active and active.quiz_id == quiz.id):
        frozen = active.question_snapshot if active and active.quiz_id == quiz.id else exam_mode.snapshot(db, quiz)
        result = dict(id=quiz.id, title=quiz.title, created_at=exam_projection.iso(quiz.created_at),
                      activity_kind="summative", question_count=len(frozen), **exam_projection.estimate(frozen),
                      active_attempt_id=active.id if active and active.quiz_id == quiz.id else None)
        if active and active.quiz_id == quiz.id:
            result["questions"] = exam_projection.public_questions(frozen)
        else:
            latest = exam_mode.current(db, quiz.id)
            if latest:
                result["last_attempt"] = latest
        return result
    questions = questions_for(db, quiz.id)
    attempt = db.scalar(select(QuizAttempt).where(
        QuizAttempt.quiz_id == quiz.id, QuizAttempt.user_id == quiz.user_id, QuizAttempt.status == "submitted",
    ).order_by(QuizAttempt.submitted_at.desc(), QuizAttempt.id.desc()).limit(1))
    last_attempt = None
    if attempt is not None:
        results = attempt.results or []
        if attempt.revealed_at is None:
            results = [{**item, "correct_answer": "", "reference_answer": "", "explanation": "",
                        "source_quote": None, "reference_steps": [], "reference_citations": [],
                        "reference_warnings": [], "answer_source": "none"} for item in results]
        last_attempt = QuizAttemptOut(
            id=attempt.id, submitted_at=attempt.submitted_at, quiz_id=quiz.id,
            score=attempt.score, answers=attempt.answers or {}, results=results,
            correct_count=sum(item["correct"] for item in results) if attempt.results is not None else None,
            total=len(results) if attempt.results is not None else len(questions),
            snapshot_available=attempt.results is not None,
            lesson_guidance=adaptive.lesson_guidance(db, quiz, results) if attempt.revealed_at is not None else None,
        )
    return QuizOut(
        id=quiz.id, title=quiz.title, created_at=quiz.created_at,
        questions=[QuestionOut.model_validate(question).model_copy(update={
            "knowledge_points": question_refs(db, question), "chapter_name": chapter_name(db, question)
        }) for question in questions], last_attempt=last_attempt,
    )


@router.post("/generate")
def generate_quiz(body: QuizIn, db: Session = Depends(get_db),
                  idempotency_key: str | None = Header(None)):
    key = idempotency.request_key(idempotency_key, body.idempotency_key)
    payload = body.model_dump(exclude={"idempotency_key"})
    return idempotency.execute(db, "quiz.generate", key, payload, lambda: _generate_quiz(body, db))


def _generate_quiz(body, db):
    validate_documents(db, body.document_ids)
    hits = retrieve(db, "", body.document_ids)
    if not hits:
        raise HTTPException(422, "没有可用资料，请先导入文档")
    db.commit()
    generated = generate_questions(body.model_dump(exclude={"idempotency_key"}), hits)
    quiz = Quiz(title="学习自测", document_ids=body.document_ids,
                activity_kind="summative" if get_settings().exam_mode_enabled else None)
    db.add(quiz)
    db.flush()
    from ...services.knowledge.knowledge import bind_generated_question
    for ordinal, item in enumerate(generated, 1):
        question = Question(quiz_id=quiz.id, ordinal=ordinal, difficulty=body.difficulty, **item.model_dump())
        db.add(question)
        db.flush()
        bind_generated_question(db, question)
    return quiz_out(db, quiz)


@router.get("", response_model=list[QuizSummary])
def list_quizzes(limit: int = Query(100, ge=1, le=500), subject_id: str | None = None,
                 db: Session = Depends(get_db)):
    user_id = current_user_id()
    quizzes = select(Quiz.id, Quiz.title, Quiz.created_at).where(
        Quiz.user_id == user_id,
        *([Quiz.id.in_(select(Question.quiz_id).join(KnowledgePointQuestion).join(KnowledgePoint).where(
            Question.user_id == user_id, KnowledgePoint.user_id == user_id,
            KnowledgePoint.subject_id == subject_id))] if subject_id else []),
        ~select(QuestionVariant.id).where(QuestionVariant.quiz_id == Quiz.id).exists(),
    ).order_by(
        Quiz.created_at.desc(), Quiz.id.desc(),
    ).limit(limit).cte("listed_quizzes")
    identifiers = select(quizzes.c.id)
    counts = select(Question.quiz_id, func.count().label("total")).where(
        Question.quiz_id.in_(identifiers), Question.user_id == user_id,
    ).group_by(Question.quiz_id).subquery()
    attempts = select(QuizAttempt.quiz_id, QuizAttempt.score, func.row_number().over(
        partition_by=QuizAttempt.quiz_id,
        order_by=(QuizAttempt.submitted_at.desc(), QuizAttempt.id.desc()),
    ).label("rank")).where(QuizAttempt.quiz_id.in_(identifiers), QuizAttempt.user_id == user_id,
                           QuizAttempt.status == "submitted").subquery()
    rows = db.execute(select(
        quizzes.c.id, quizzes.c.title, quizzes.c.created_at,
        func.coalesce(counts.c.total, 0).label("question_count"), attempts.c.score.label("last_score"),
    ).outerjoin(counts, counts.c.quiz_id == quizzes.c.id).outerjoin(
        attempts, (attempts.c.quiz_id == quizzes.c.id) & (attempts.c.rank == 1),
    ).order_by(quizzes.c.created_at.desc(), quizzes.c.id.desc())).mappings()
    return [QuizSummary(**row) for row in rows]


@router.get("/attempts/active")
def active_exam(db: Session = Depends(get_db)):
    exam_mode.reconcile_expired(db)
    attempt = exam_mode.active_for(db)
    if not attempt:
        return None
    result = exam_projection.progress(attempt, now())
    result.pop("questions", None)
    result.pop("draft", None)
    return result


@router.get("/{quiz_id}/estimate")
def estimate_exam(quiz_id: str, db: Session = Depends(get_db)):
    exam_mode.require_enabled()
    owned(db, Quiz, quiz_id)
    return exam_projection.estimate(questions_for(db, quiz_id))


@router.post("/{quiz_id}/attempts/start")
def start_exam(quiz_id: str, body: ExamStart, db: Session = Depends(get_db),
               idempotency_key: str | None = Header(None)):
    return exam_mode.start(db, quiz_id, body, idempotency.request_key(idempotency_key, None))


@router.get("/{quiz_id}/attempts/current")
def current_exam(quiz_id: str, db: Session = Depends(get_db)):
    return exam_mode.current(db, quiz_id)


@router.get("/{quiz_id}/attempts/{attempt_id}")
def read_exam(quiz_id: str, attempt_id: str, db: Session = Depends(get_db)):
    return exam_mode.read(db, quiz_id, attempt_id)


@router.patch("/{quiz_id}/attempts/{attempt_id}")
def save_exam(quiz_id: str, attempt_id: str, body: ExamDraft, db: Session = Depends(get_db),
              idempotency_key: str | None = Header(None)):
    return exam_mode.save(db, quiz_id, attempt_id, body, idempotency.request_key(idempotency_key, None))


@router.post("/{quiz_id}/attempts/{attempt_id}/submit")
def submit_exam(quiz_id: str, attempt_id: str, body: ExamSubmit, db: Session = Depends(get_db),
                idempotency_key: str | None = Header(None)):
    from fastapi.responses import JSONResponse
    result = exam_mode.submit(db, quiz_id, attempt_id, body, idempotency.request_key(idempotency_key, None))
    return JSONResponse(result, status_code=202 if result.get("grading_state") != "complete" else 200)


@router.post("/{quiz_id}/attempts/{attempt_id}/reconcile")
def reconcile_exam(quiz_id: str, attempt_id: str, body: ExamSubmit, db: Session = Depends(get_db),
                   idempotency_key: str | None = Header(None)):
    if body.answers is not None or body.draft_revision is not None:
        raise HTTPException(422, "恢复接口不接受答案或客户端版本")
    from fastapi.responses import JSONResponse
    result = exam_mode.submit(db, quiz_id, attempt_id, body, idempotency.request_key(idempotency_key, None), reconcile=True)
    pending = result.get("status") == "submitted" and result.get("grading_state") != "complete"
    return JSONResponse(result, status_code=202 if pending else 200)


@router.get("/{quiz_id}")
def get_quiz(quiz_id: str, db: Session = Depends(get_db)):
    return quiz_out(db, owned(db, Quiz, quiz_id))


class QuizWorkspaceExport(BaseModel):
    format: quiz_export.ExportFormat
    include_answers: bool = True
    subdir: str = "quizzes"


@router.get("/{quiz_id}/export")
def export_quiz(quiz_id: str, format: quiz_export.ExportFormat, include_answers: bool = True,
                download: bool = True, db: Session = Depends(get_db)):
    data = quiz_export.export_quiz_data(db, quiz_id, include_answers=include_answers)
    content, media_type = quiz_export.render_export(data, format, include_answers=include_answers)
    filename = quote(quiz_export.quiz_filename(data, format, include_answers=include_answers), safe="")
    disposition = "inline" if format == "html" and not download else "attachment"
    return Response(content, media_type=media_type, headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{filename}",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.post("/{quiz_id}/save-to-workspace")
def save_quiz_to_workspace(quiz_id: str, body: QuizWorkspaceExport, db: Session = Depends(get_db)):
    data = quiz_export.export_quiz_data(db, quiz_id, include_answers=body.include_answers)
    try:
        return quiz_export.save_export(data, body.format, include_answers=body.include_answers, subdir=body.subdir)
    except workspace.WorkspaceError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


def variant_out(db, variant):
    quiz = quiz_out(db, owned(db, Quiz, variant.quiz_id))
    return VariantOut(id=variant.id, quiz_id=variant.quiz_id,
                      original_question_id=variant.original_question_id,
                      question=quiz.questions[0], last_attempt=quiz.last_attempt)


@router.post("/{quiz_id}/questions/{qid}/variant", response_model=VariantOut)
def create_variant(quiz_id: str, qid: str, db: Session = Depends(get_db)):
    try:
        variant = generate_variant(db, quiz_id, qid)
    except IntegrityError:
        # Concurrent clicks may finish generation together; keep exactly one quiz.
        db.rollback()
        owned(db, Quiz, quiz_id)
        question = owned(db, Question, qid)
        if question.quiz_id != quiz_id:
            raise HTTPException(404, "未找到本次测验中的题目")
        variant = db.scalar(select(QuestionVariant).where(
            QuestionVariant.original_question_id == qid, QuestionVariant.user_id == question.user_id))
        if variant is None:
            raise
    result = variant_out(db, variant)
    db.commit()
    return result


@variants_router.get("/{variant_id}", response_model=VariantOut)
def get_variant(variant_id: str, db: Session = Depends(get_db)):
    variant = owned(db, QuestionVariant, variant_id)
    owned(db, Question, variant.original_question_id)
    return variant_out(db, variant)


@router.post("/{quiz_id}/submit", response_model=SubmitOut)
def submit_quiz(quiz_id: str, body: SubmitIn, db: Session = Depends(get_db),
                 idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    key = idempotency.request_key(idempotency_key, body.idempotency_key)
    if key is None and body.plan_context is not None:
        key = "plan:" + body.plan_context.task_id
    wrong_ids = []

    def action():
        return _submit_quiz(quiz_id, body, db, wrong_ids=wrong_ids)

    try:
        result = idempotency.execute(db, "quiz_submit:" + quiz_id, key, body.model_dump(), action)
    except HTTPException as exc:
        if exc.status_code == 409 and isinstance(exc.detail, str) and "不同的请求内容" in exc.detail:
            raise HTTPException(409, detail={"code": "IDEMPOTENCY_CONFLICT", "message": exc.detail}) from exc
        raise
    if wrong_ids:
        auto_suggest_questions(db, wrong_ids)
    return result


def _submit_quiz(quiz_id, body, db, *, wrong_ids=None):
    quiz = owned(db, Quiz, quiz_id)
    if quiz.activity_kind == "summative" or exam_mode.active_for(db, quiz_id):
        exam_mode.reconcile_expired(db)
        raise HTTPException(409, {"code": "EXAM_ATTEMPT_REQUIRED", "message": "请使用考试作答接口"})
    initial_scope = course_feedback.quiz_scope(db, quiz)
    if initial_scope:
        exam_guard.guard(db)
    variant = db.scalar(select(QuestionVariant).where(
        QuestionVariant.quiz_id == quiz_id, QuestionVariant.user_id == quiz.user_id))
    if body.source == "variant" and variant is None:
        raise HTTPException(422, "本次测验不是变式练习")
    source = "variant" if variant else "quiz"
    questions = questions_for(db, quiz_id)
    answers = {answer.question_id: answer.answer for answer in body.answers}
    contexts = {answer.question_id: answer for answer in body.answers}
    if len(answers) != len(body.answers) or not set(answers).issubset({q.id for q in questions}):
        raise HTTPException(422, "答案包含重复题目或不属于本测验的题目")
    if body.plan_context is not None:
        if not answers or any(not value.strip() for value in answers.values()):
            raise HTTPException(422, detail={"code": "ACTION_REQUIRED", "message": "请完成计划中的题目后提交"})
        for identifier in answers:
            snapshot = validate_plan_context(db, user_id=quiz.user_id, plan_context=body.plan_context,
                                             action_kind="question", ref_id=identifier,
                                             question_key=identifier, lock=False)
        expected = {ref.get("question_key") or ref.get("id") for ref in snapshot.get("question_refs") or []}
        if set(answers) != expected:
            raise HTTPException(422, detail={"code": "ACTION_MISMATCH", "message": "作答题目与计划题目集合不一致"})
        # A plan targets exact questions; untouched quiz siblings are not attempts.
        questions = [question for question in questions if question.id in answers]
    if variant:
        if set(answers) != {q.id for q in questions} or not all(value.strip() for value in answers.values()):
            raise HTTPException(422, "请完成变式题后提交")
        owned(db, Question, variant.original_question_id)
        if variant.submitted:
            prior = quiz_out(db, quiz).last_attempt
            if prior and prior.answers == answers:
                refs = [{"kind": "quiz_attempt", "id": prior.id, "question_key": identifier}
                        for identifier in answers]
                return SubmitOut(quiz_id=quiz_id, score=prior.score, correct_count=prior.correct_count,
                                 total=prior.total, results=prior.results, attempt_id=prior.id,
                                 graded_count=sum(r.grading_status == "graded" for r in prior.results),
                                 pending_count=sum(r.grading_status == "pending" for r in prior.results),
                                 attempt_ref=refs[0] if len(refs) == 1 else None, attempt_refs=refs)
            raise HTTPException(409, "这道变式题已提交，请查看反馈并按计划复习")
    document_ids = answer_document_scope(db, quiz.document_ids)
    db.commit()  # Release the read transaction before grading/model calls.
    results, credits = [], []
    for question in questions:
        answer = answers.get(question.id, "")
        if question.type in SUBJECTIVE_TYPES and variant is None:
            reference = reference_fields(resolve_answer(db, question, document_ids, body.allow_ai))
            db.commit()
        else:
            reference = AnswerReference(reference_answer=question.answer, answer_source="builtin",
                                        reference_confidence="high").model_dump()
        if reference["answer_source"] == "none":
            results.append(GradeResult(
                question_id=question.id, correct=False, your_answer=answer, my_answer=answer,
                score=None, grading_status="pending", correct_answer="",
                explanation="；".join(reference["reference_warnings"]),
                source_quote=question.source_quote, **reference,
            ))
            continue
        grade = (grade_question(question, answer, reference["reference_answer"])
                 if question.type in SUBJECTIVE_TYPES else grade_question(question, answer))
        credits.append(grade.credit)
        results.append(GradeResult(
            question_id=question.id, correct=grade.correct, your_answer=answer,
            my_answer=answer, score=round(grade.credit * 100, 2),
            correct_answer=reference["reference_answer"],
            explanation="\n".join([grade.explanation] + reference["reference_warnings"]),
            source_quote=question.source_quote, **reference,
        ))
    score = round(sum(credits) / len(credits) * 100, 2) if credits else 0
    if body.plan_context is not None:
        for identifier in answers:
            validate_plan_context(db, user_id=quiz.user_id, plan_context=body.plan_context,
                                  action_kind="question", ref_id=identifier,
                                  question_key=identifier)
    owned(db, Quiz, quiz_id)
    if variant:
        claimed = db.execute(update(QuestionVariant).where(
            QuestionVariant.id == variant.id, QuestionVariant.user_id == quiz.user_id,
            QuestionVariant.submitted.is_(False),
        ).values(submitted=True).execution_options(synchronize_session=False))
        if claimed.rowcount != 1:
            raise HTTPException(409, "这道变式题已提交，请刷新查看反馈")
    attempt = QuizAttempt(quiz_id=quiz_id, user_id=quiz.user_id, score=score,
                          answers={question.id: answers.get(question.id, "") for question in questions},
                          results=[], revealed_at=now())
    db.add(attempt)
    db.flush()
    scope = course_feedback.quiz_scope(db, quiz)
    course_practice = scope is not None or initial_scope is not None or quiz.activity_kind == "formative"
    if scope:
        exam_guard.guard_active(db)
    qualifying_practice = scope is not None and not course_feedback.has_revealed_practice(db, attempt)
    eligible = {}
    points = {}
    saved_results = []
    for question, result in zip(questions, results):
        context = contexts.get(question.id)
        metadata = context.model_dump(exclude={"question_id", "answer"}) if context else {}
        saved = {**result.model_dump(mode="json"), **metadata,
                 "used_hint": metadata.get("used_hint", False),
                 "used_answer": metadata.get("used_answer", False), "evidence_source": source}
        if course_practice:
            qualified = qualifying_practice and course_feedback.qualifies(question, result, metadata)
            mapped = course_feedback.practice_points(db, *scope, question) if qualified else []
            eligible[question.id], points[question.id] = qualified, mapped
            saved["course_feedback_eligible"] = qualified
            saved[COURSE_FEEDBACK_POINTS] = [point.id for point in mapped]
        saved_results.append(saved)
    wrong = [q for q, result in zip(questions, results) if not result.correct
             and result.grading_status == "graded" and eligible.get(q.id, True)]
    if wrong_ids is not None:
        wrong_ids.extend(q.id for q in wrong)
    record_wrongs(db, wrong)
    record_quiz_errors(
        db, [q for q in wrong if points.get(q.id)] if scope else wrong,
        quiz.user_id, subject_id=scope[0].subject_id if scope else None,
    )
    for question, result in zip(questions, results):
        if result.grading_status != "graded":
            continue
        context = contexts.get(question.id)
        metadata = context.model_dump(exclude={"question_id", "answer"}) if context else {}
        if scope and points[question.id]:
            for point in points[question.id]:
                db.expire(point)  # The legacy wrong counter increments its row version using SQL.
            course_feedback.record_practice_feedback(db, scope[0], attempt, question, result,
                                                     points[question.id], metadata)
        elif not course_practice:
            record_question_evidence(
                db, question, source=source, correct=result.correct,
                dedupe_key=f"quiz:{attempt.id}:{question.id}", created_at=attempt.submitted_at,
                detail={"origin_table": "quiz_attempts", "origin_id": attempt.id,
                        "answer": answers.get(question.id, ""), "question_summary": question.stem},
                **metadata,
            )
        should_note = (result.correct and metadata.get("confidence_level") in {"guessed", "eliminated"}) or (
            str(metadata.get("self_note") or "").strip())
        if should_note and (not course_practice or qualifying_practice):
            from ...services.knowledge.memory_bank import record_self_eval_memory
            record_self_eval_memory(
                db, user_id=quiz.user_id, question=question, correct=result.correct,
                confidence_level=metadata.get("confidence_level"),
                self_note=metadata.get("self_note"),
                source_ref=f"quiz_attempt:{attempt.id}:{question.id}",
            )
    # T41：已判分的错答统一挂到错题三态；未批改（pending）不造错题。
    from ...services.review.mistake_states import record_wrong_answer, subject_id_for_question
    user_id = current_user_id()
    references = {item.question_id: item.correct_answer for item in results}
    for question, result in zip(questions, results):
        if result.grading_status != "graded" or result.correct or not eligible.get(question.id, True):
            continue
        context = contexts.get(question.id)
        flags = context.model_dump(exclude={"question_id", "answer"}) if context else {}
        record_wrong_answer(
            db, user_id=user_id, kind="quiz_attempt", ref_id=attempt.id, question=question,
            answer=answers.get(question.id, ""), graded=True, correct=False,
            independent=True if scope else None if context is None else compute_independence(
                used_hint=flags.get("used_hint", False), used_answer=flags.get("used_answer", False),
                confidence_level=flags.get("confidence_level"),
                self_reported_guess=flags.get("self_reported_guess"),
            ),
            subject_id=scope[0].subject_id if scope else subject_id_for_question(db, question),
            point_ids=[point.id for point in points[question.id]] if scope else None,
            occurred_at=attempt.submitted_at, source=source,
            reference_answer=references.get(question.id),
        )
    from ...services.wisdom.wisdom_observations import emit_domain_signal
    for question, result in zip(questions, results):
        if course_practice or result.grading_status != "graded":
            continue
        emit_domain_signal(
            db,
            user_id,
            origin_kind="quiz",
            origin_key=f"quiz:{attempt.id}:{question.id}",
            focus_key=f"q:{question.id}",
            correct=result.correct,
            urgent_title=f"测验错题：{question.stem[:40]}",
            urgent_summary=f"quiz:{quiz_id}; source={source}",
        )
    attempt.results = saved_results
    guidance = adaptive.lesson_guidance(db, quiz, saved_results)
    refs = [{"kind": "quiz_attempt", "id": attempt.id, "question_key": question.id} for question in questions]
    return SubmitOut(
        mastery_transition=next((q.mastery_transition for q in questions if hasattr(q, "mastery_transition")), None),
        auto_retest_scheduled=next((q.auto_retest_scheduled for q in questions if hasattr(q, "auto_retest_scheduled")), None),
        quiz_id=quiz_id, score=score, correct_count=sum(item.correct for item in results),
                     total=len(questions), results=results, attempt_id=attempt.id,
                     graded_count=len(credits), pending_count=len(questions) - len(credits),
                     attempt_ref=refs[0] if len(refs) == 1 else None, attempt_refs=refs,
                     lesson_guidance=guidance)


@router.get("/{quiz_id}/attempts/{attempt_id}/answers")
@router.post("/{quiz_id}/attempts/{attempt_id}/reveal")
def attempt_answers(quiz_id: str, attempt_id: str, db: Session = Depends(get_db)):
    owned(db, Quiz, quiz_id)
    attempt = owned(db, QuizAttempt, attempt_id)
    if attempt.quiz_id != quiz_id:
        raise HTTPException(404, "未找到指定记录")
    exam_mode.reconcile_expired(db)
    if exam_mode.active_for(db, quiz_id):
        raise HTTPException(409, {"code": "EXAM_ACTIVE"})
    if attempt.contract_version == 1:
        # Explicit reveal is the sole operation that enables full answer projection.
        if attempt.status != "submitted":
            raise HTTPException(409, {"code": "EXAM_ACTIVE"})
        attempt.revealed_at = attempt.revealed_at or now()
        db.commit()
        return dict(quiz_id=quiz_id, attempt_id=attempt_id,
                    results=exam_projection.public_results(attempt, revealed=True),
                    revealed_at=exam_projection.iso(attempt.revealed_at), snapshot_available=True)
    # Older attempts cannot prove where their built-in answers came from.
    attempt.revealed_at = attempt.revealed_at or now()
    db.commit()
    results = []
    for item in attempt.results or []:
        result = GradeResult.model_validate(item).model_dump(mode="json")
        if "answer_source" not in item:
            result.update(reference_warnings=["历史记录未保存判分依据，需人工核对"])
        results.append(result)
    if attempt.results is None:
        for question in questions_for(db, quiz_id):
            answer = (attempt.answers or {}).get(question.id, "")
            results.append(GradeResult(
                question_id=question.id, correct=False, your_answer=answer, my_answer=answer,
                score=None, grading_status="pending", correct_answer="", source_quote=None,
                explanation="历史记录未保存判分依据，需人工核对",
                reference_warnings=["历史记录未保存判分依据，需人工核对"],
            ).model_dump(mode="json"))
    return dict(quiz_id=quiz_id, attempt_id=attempt_id, results=results,
                snapshot_available=attempt.results is not None)


@router.post("/{quiz_id}/questions/{qid}/answer-correction", response_model=AnswerReference)
def correct_answer(quiz_id: str, qid: str, body: AnswerCorrectionIn, db: Session = Depends(get_db)):
    owned(db, Quiz, quiz_id)
    question = owned(db, Question, qid)
    if question.quiz_id != quiz_id:
        raise HTTPException(404, "未找到指定题目")
    if question.type not in SUBJECTIVE_TYPES:
        raise HTTPException(422, "仅简答和计算题支持参考答案纠正")
    save_correction(db, question, body.answer, body.reason)
    # Editing the reference answer is assisted learning, not a successful attempt.
    record_question_evidence(db, question, source="correction", correct=False, used_answer=True)
    db.commit()
    return AnswerReference(reference_answer=body.answer, answer_source="user",
                           reference_confidence="high", reference_warnings=["已采用你的纠正"])


@router.delete("/{quiz_id}", response_model=OK)
def delete_quiz(quiz_id: str, db: Session = Depends(get_db)):
    exam_mode.reconcile_expired(db)
    if exam_mode.active_for(db, quiz_id):
        raise HTTPException(409, {"code": "EXAM_ACTIVE"})
    db.delete(owned(db, Quiz, quiz_id))
    db.commit()
    return OK()
