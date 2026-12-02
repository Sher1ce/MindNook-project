from datetime import timedelta

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from ...models.curation_models import active_chunk
from ..platform.auth_context import current_user_id
from ...models import Chunk, Document, Question, Quiz, ReviewItem, KnowledgePoint, now
from ...schemas import MistakeOut, MistakeQuestion, MistakeReview
from ..platform import prompts
from ..materials.documents import owned, validate_subject
from ..knowledge.knowledge import link_question, point_out, touch, upsert_points
from ..materials.summarize import ExtractedPoint, generate_object
from ..materials.classify import classify, classification_out
from ..materials.chapters import validate_chapter, chapter_name
from ..teaching.answer_key import save_correction
from ..knowledge.knowledge_evidence import record_question_evidence
from ..teaching.good_questions import auto_suggest_questions


class GeneratedMistake(BaseModel):
    answer: str = Field(min_length=1)
    explanation: str = Field(min_length=1)
    kp_analysis: str = Field(min_length=1)
    knowledge_points: list[ExtractedPoint] = Field(min_length=1, max_length=15)


def create_mistake(db, payload) -> dict:
    if not payload["question_text"].strip():
        raise HTTPException(422, "题干不能为空")
    validate_subject(db, payload.get("subject_id"))
    chapter = validate_chapter(db, payload.get("chapter_id"), payload.get("subject_id"))
    if chapter:
        payload["subject_id"] = chapter.subject_id
    classification = None
    if not payload.get("subject_id") and not payload.get("chapter_id"):
        result = classify(db, current_user_id(), payload["question_text"], "question")
        auto = result.get("confidence", 0) >= 0.75 and bool(result.get("subject_id"))
        classification = classification_out(result, auto)
        if auto:
            payload["subject_id"] = result["subject_id"]
            payload["chapter_id"] = result.get("chapter_id")
    document_id = payload.get("document_id")
    image_id = payload.get("image_document_id")
    document = owned(db, Document, document_id) if document_id else None
    image = owned(db, Document, image_id) if image_id else None
    if image is not None and image.source_type != "image":
        raise HTTPException(400, "image_document_id 必须为图片资料")
    sources = []
    if document is not None:
        chunks = db.scalars(select(Chunk).where(active_chunk(), 
            Chunk.document_id == document.id, Chunk.user_id == document.user_id
        ).order_by(Chunk.ordinal).limit(8)).all()
        sources = [{"index": index, "document_id": document.id, "text": chunk.text}
                   for index, chunk in enumerate(chunks, 1)]
    image_text = ""
    if image is not None:
        image_text = "\n".join(db.scalars(select(Chunk.text).where(active_chunk(), 
            Chunk.document_id == image.id, Chunk.user_id == image.user_id
        ).order_by(Chunk.ordinal)).all())
    result = generate_object(prompts.MISTAKE, {
        **payload, "sources": sources, "image_context": image_text,
    }, GeneratedMistake)
    user_id = current_user_id()
    quiz = Quiz(user_id=user_id, title="手动录入",
                document_ids=list(dict.fromkeys(item for item in (document_id, image_id) if item)))
    db.add(quiz)
    db.flush()
    question = Question(
        user_id=user_id, quiz_id=quiz.id, ordinal=1, type="short_answer",
        stem=payload["question_text"].strip(), answer=payload.get("correct_answer") or result.answer,
        explanation=result.explanation, kp_analysis=result.kp_analysis,
        source_document_id=document_id,
        chapter_id=payload.get("chapter_id"),
        source_quote=sources[0]["text"][:200] if sources else None,
    )
    db.add(question)
    db.flush()
    if (payload.get("correct_answer") or "").strip():
        save_correction(db, question, payload["correct_answer"], "手动录入的用户确认答案")
    points = upsert_points(db, user_id, payload.get("subject_id"), document_id,
                           [item.model_dump() for item in result.knowledge_points])
    if classification and classification["auto"]:
        existing = {point.id for point in points}
        for identifier in classification.get("knowledge_point_ids", []):
            point = db.get(KnowledgePoint, identifier)
            if point and point.user_id == user_id and point.subject_id == payload.get("subject_id") and point.id not in existing:
                points.append(point)
                existing.add(point.id)
    for kp in points:
        link_question(kp, question.id)
        touch(kp, wrong=True)
    record_question_evidence(db, question, source="correction", correct=False, used_answer=True)
    item = ReviewItem(user_id=user_id, question_id=question.id, document_id=document_id,
                      wrong_count=1, interval_days=0, due_at=now() - timedelta(minutes=1))
    db.add(item)
    # T41：手录错题进入三态 pending；原始 answer 记 my_answer，独立性未知（自报不算独立作答）。
    from .mistake_states import mistake_out, record_wrong_answer
    state = record_wrong_answer(
        db, user_id=user_id, kind="manual", ref_id=question.id, question=question,
        answer=payload.get("my_answer") or "", graded=None, correct=None, independent=None,
        point_ids=[point.id for point in points], subject_id=payload.get("subject_id"),
        source="manual", reference_answer=question.answer,
        explanation=result.explanation, occurred_at=now(),
    )
    db.commit()
    suggestion = auto_suggest_questions(db, [question.id])
    return MistakeOut(
        good_question_scan=suggestion,
        question=MistakeQuestion.model_validate(question).model_copy(update={"chapter_name": chapter_name(db, question)}),
        classification=classification,
        needs_confirmation=bool(classification and classification.get("needs_confirmation")),
        candidates=classification.get("candidates") if classification else None,
        knowledge_points=[point_out(db, kp) for kp in points],
        review_item=MistakeReview.model_validate(item),
        mistake=mistake_out(db, state) if state is not None else None,
    ).model_dump()
