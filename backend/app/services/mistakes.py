from datetime import timedelta

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..config import get_settings
from ..models import Chunk, Document, Question, Quiz, ReviewItem, now
from ..schemas import MistakeOut, MistakeQuestion, MistakeReview
from . import prompts
from .documents import owned, validate_subject
from .knowledge import link_question, point_out, touch, upsert_points
from .summarize import ExtractedPoint, generate_object


class GeneratedMistake(BaseModel):
    answer: str = Field(min_length=1)
    explanation: str = Field(min_length=1)
    kp_analysis: str = Field(min_length=1)
    knowledge_points: list[ExtractedPoint] = Field(min_length=1, max_length=15)


def create_mistake(db, payload) -> dict:
    if not payload["question_text"].strip():
        raise HTTPException(422, "题干不能为空")
    validate_subject(db, payload.get("subject_id"))
    document_id = payload.get("document_id")
    image_id = payload.get("image_document_id")
    document = owned(db, Document, document_id) if document_id else None
    image = owned(db, Document, image_id) if image_id else None
    if image is not None and image.source_type != "image":
        raise HTTPException(400, "image_document_id 必须为图片资料")
    sources = []
    if document is not None:
        chunks = db.scalars(select(Chunk).where(
            Chunk.document_id == document.id, Chunk.user_id == document.user_id
        ).order_by(Chunk.ordinal).limit(8)).all()
        sources = [{"index": index, "document_id": document.id, "text": chunk.text}
                   for index, chunk in enumerate(chunks, 1)]
    image_text = ""
    if image is not None:
        image_text = "\n".join(db.scalars(select(Chunk.text).where(
            Chunk.document_id == image.id, Chunk.user_id == image.user_id
        ).order_by(Chunk.ordinal)).all())
    result = generate_object(prompts.MISTAKE, {
        **payload, "sources": sources, "image_context": image_text,
    }, GeneratedMistake)
    user_id = get_settings().default_user_id
    quiz = Quiz(user_id=user_id, title="手动录入",
                document_ids=list(dict.fromkeys(item for item in (document_id, image_id) if item)))
    db.add(quiz)
    db.flush()
    question = Question(
        user_id=user_id, quiz_id=quiz.id, ordinal=1, type="short_answer",
        stem=payload["question_text"].strip(), answer=payload.get("correct_answer") or result.answer,
        explanation=result.explanation, kp_analysis=result.kp_analysis,
        source_document_id=document_id,
        source_quote=sources[0]["text"][:200] if sources else None,
    )
    db.add(question)
    db.flush()
    points = upsert_points(db, user_id, payload.get("subject_id"), document_id,
                           [item.model_dump() for item in result.knowledge_points])
    for kp in points:
        link_question(kp, question.id)
        touch(kp, wrong=True)
    item = ReviewItem(user_id=user_id, question_id=question.id, document_id=document_id,
                      wrong_count=1, interval_days=0, due_at=now() - timedelta(minutes=1))
    db.add(item)
    db.commit()
    return MistakeOut(
        question=MistakeQuestion.model_validate(question),
        knowledge_points=[point_out(db, kp) for kp in points],
        review_item=MistakeReview.model_validate(item),
    ).model_dump()
