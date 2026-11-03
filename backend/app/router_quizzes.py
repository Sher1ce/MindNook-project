from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import Question, Quiz, QuizAttempt
from .schemas import GradeResult, OK, QuestionOut, QuizIn, QuizOut, QuizSummary, SubmitIn, SubmitOut
from .services.documents import owned, validate_documents
from .services.quiz import generate_questions, grade_question, record_wrong
from .services.knowledge import points_for_question, question_refs, touch
from .services.retrieval import retrieve
from .services.chapters import chapter_name

router = APIRouter(prefix="/quizzes", tags=["自测"])


def questions_for(db: Session, quiz_id: str):
    return db.scalars(select(Question).where(Question.quiz_id == quiz_id).order_by(Question.ordinal)).all()


def quiz_out(db: Session, quiz: Quiz):
    return QuizOut(
        id=quiz.id, title=quiz.title, created_at=quiz.created_at,
        questions=[QuestionOut.model_validate(question).model_copy(update={
            "knowledge_points": question_refs(db, question), "chapter_name": chapter_name(db, question)
        }) for question in questions_for(db, quiz.id)],
    )


@router.post("/generate", response_model=QuizOut)
def generate_quiz(body: QuizIn, db: Session = Depends(get_db)):
    validate_documents(db, body.document_ids)
    hits = retrieve(db, "", body.document_ids)
    if not hits:
        raise HTTPException(422, "没有可用资料，请先导入文档")
    generated = generate_questions(body.model_dump(), hits)
    quiz = Quiz(title="学习自测", document_ids=body.document_ids)
    db.add(quiz)
    db.flush()
    for ordinal, item in enumerate(generated, 1):
        db.add(Question(quiz_id=quiz.id, ordinal=ordinal, **item.model_dump()))
    db.commit()
    return quiz_out(db, quiz)


@router.get("", response_model=list[QuizSummary])
def list_quizzes(db: Session = Depends(get_db)):
    rows = db.scalars(select(Quiz).where(
        Quiz.user_id == get_settings().default_user_id
    ).order_by(Quiz.created_at.desc(), Quiz.id.desc()))
    summaries = []
    for quiz in rows:
        count = db.scalar(select(func.count()).select_from(Question).where(Question.quiz_id == quiz.id))
        last = db.scalar(select(QuizAttempt.score).where(QuizAttempt.quiz_id == quiz.id).order_by(
            QuizAttempt.submitted_at.desc()).limit(1))
        summaries.append(QuizSummary(id=quiz.id, title=quiz.title, created_at=quiz.created_at,
                                     question_count=count, last_score=last))
    return summaries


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
    results, credits = [], []
    for question in questions:
        answer = answers.get(question.id, "")
        grade = grade_question(question, answer)
        if not grade.correct:
            record_wrong(db, question)
            for kp in points_for_question(db, question):
                touch(kp, wrong=True)
        credits.append(grade.credit)
        results.append(GradeResult(
            question_id=question.id, correct=grade.correct, your_answer=answer,
            correct_answer=question.answer, explanation=grade.explanation,
            source_quote=question.source_quote,
        ))
    score = round(sum(credits) / len(questions) * 100, 2) if questions else 0
    db.add(QuizAttempt(quiz_id=quiz_id, score=score))
    db.commit()
    return SubmitOut(quiz_id=quiz_id, score=score, correct_count=sum(item.correct for item in results),
                     total=len(questions), results=results)


@router.delete("/{quiz_id}", response_model=OK)
def delete_quiz(quiz_id: str, db: Session = Depends(get_db)):
    db.delete(owned(db, Quiz, quiz_id))
    db.commit()
    return OK()
