from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import Question, Quiz, QuizAttempt
from .schemas import GradeResult, OK, QuestionOut, QuizAttemptOut, QuizIn, QuizOut, QuizSummary, SubmitIn, SubmitOut
from .services.documents import owned, validate_documents
from .services.quiz import generate_questions, grade_question, record_wrongs
from .services.knowledge import question_refs, record_quiz_errors
from .services.retrieval import retrieve
from .services.chapters import chapter_name
from .services import idempotency

router = APIRouter(prefix="/quizzes", tags=["自测"])


def questions_for(db: Session, quiz_id: str):
    return db.scalars(select(Question).where(Question.quiz_id == quiz_id).order_by(Question.ordinal)).all()


def quiz_out(db: Session, quiz: Quiz):
    questions = questions_for(db, quiz.id)
    attempt = db.scalar(select(QuizAttempt).where(
        QuizAttempt.quiz_id == quiz.id, QuizAttempt.user_id == quiz.user_id,
    ).order_by(QuizAttempt.submitted_at.desc(), QuizAttempt.id.desc()).limit(1))
    last_attempt = None
    if attempt is not None:
        results = attempt.results or []
        last_attempt = QuizAttemptOut(
            id=attempt.id, submitted_at=attempt.submitted_at, quiz_id=quiz.id,
            score=attempt.score, answers=attempt.answers or {}, results=results,
            correct_count=sum(item["correct"] for item in results) if attempt.results is not None else None,
            total=len(results) if attempt.results is not None else len(questions),
            snapshot_available=attempt.results is not None,
        )
    return QuizOut(
        id=quiz.id, title=quiz.title, created_at=quiz.created_at,
        questions=[QuestionOut.model_validate(question).model_copy(update={
            "knowledge_points": question_refs(db, question), "chapter_name": chapter_name(db, question)
        }) for question in questions], last_attempt=last_attempt,
    )


@router.post("/generate", response_model=QuizOut)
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
    quiz = Quiz(title="学习自测", document_ids=body.document_ids)
    db.add(quiz)
    db.flush()
    for ordinal, item in enumerate(generated, 1):
        db.add(Question(quiz_id=quiz.id, ordinal=ordinal, **item.model_dump()))
    db.flush()
    return quiz_out(db, quiz)


@router.get("", response_model=list[QuizSummary])
def list_quizzes(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    user_id = get_settings().default_user_id
    quizzes = select(Quiz.id, Quiz.title, Quiz.created_at).where(Quiz.user_id == user_id).order_by(
        Quiz.created_at.desc(), Quiz.id.desc(),
    ).limit(limit).cte("listed_quizzes")
    identifiers = select(quizzes.c.id)
    counts = select(Question.quiz_id, func.count().label("total")).where(
        Question.quiz_id.in_(identifiers), Question.user_id == user_id,
    ).group_by(Question.quiz_id).subquery()
    attempts = select(QuizAttempt.quiz_id, QuizAttempt.score, func.row_number().over(
        partition_by=QuizAttempt.quiz_id,
        order_by=(QuizAttempt.submitted_at.desc(), QuizAttempt.id.desc()),
    ).label("rank")).where(QuizAttempt.quiz_id.in_(identifiers), QuizAttempt.user_id == user_id).subquery()
    rows = db.execute(select(
        quizzes.c.id, quizzes.c.title, quizzes.c.created_at,
        func.coalesce(counts.c.total, 0).label("question_count"), attempts.c.score.label("last_score"),
    ).outerjoin(counts, counts.c.quiz_id == quizzes.c.id).outerjoin(
        attempts, (attempts.c.quiz_id == quizzes.c.id) & (attempts.c.rank == 1),
    ).order_by(quizzes.c.created_at.desc(), quizzes.c.id.desc())).mappings()
    return [QuizSummary(**row) for row in rows]


@router.get("/{quiz_id}", response_model=QuizOut)
def get_quiz(quiz_id: str, db: Session = Depends(get_db)):
    return quiz_out(db, owned(db, Quiz, quiz_id))


@router.post("/{quiz_id}/submit", response_model=SubmitOut)
def submit_quiz(quiz_id: str, body: SubmitIn, db: Session = Depends(get_db)):
    owned(db, Quiz, quiz_id)
    questions = questions_for(db, quiz_id)
    answers = {answer.question_id: answer.answer for answer in body.answers}
    if len(answers) != len(body.answers) or not set(answers).issubset({q.id for q in questions}):
        raise HTTPException(422, "答案包含重复题目或不属于本测验的题目")
    db.commit()  # Release the read transaction before grading/model calls.
    results, credits, wrong = [], [], []
    for question in questions:
        answer = answers.get(question.id, "")
        grade = grade_question(question, answer)
        if not grade.correct:
            wrong.append(question)
        credits.append(grade.credit)
        results.append(GradeResult(
            question_id=question.id, correct=grade.correct, your_answer=answer,
            my_answer=answer, score=round(grade.credit * 100, 2),
            correct_answer=question.answer, explanation=grade.explanation,
            source_quote=question.source_quote,
        ))
    score = round(sum(credits) / len(questions) * 100, 2) if questions else 0
    owned(db, Quiz, quiz_id)
    record_wrongs(db, wrong)
    record_quiz_errors(db, wrong, get_settings().default_user_id)
    db.add(QuizAttempt(quiz_id=quiz_id, score=score,
                       answers={question.id: answers.get(question.id, "") for question in questions},
                       results=[item.model_dump(mode="json") for item in results]))
    db.commit()
    return SubmitOut(quiz_id=quiz_id, score=score, correct_count=sum(item.correct for item in results),
                     total=len(questions), results=results)


@router.delete("/{quiz_id}", response_model=OK)
def delete_quiz(quiz_id: str, db: Session = Depends(get_db)):
    db.delete(owned(db, Quiz, quiz_id))
    db.commit()
    return OK()
