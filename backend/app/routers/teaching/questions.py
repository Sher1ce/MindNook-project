from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import Question
from ...schemas import QuestionOut
from ...services.materials.chapters import validate_chapter, chapter_name
from ...services.materials.documents import owned
from ...services.knowledge.knowledge import question_refs

router = APIRouter(prefix="/questions", tags=["题目"])


class QuestionPatch(BaseModel):
    chapter_id: str | None = None


@router.patch("/{question_id}", response_model=QuestionOut)
def patch_question(question_id: str, body: QuestionPatch, db: Session = Depends(get_db)):
    question = owned(db, Question, question_id)
    if "chapter_id" in body.model_fields_set:
        validate_chapter(db, body.chapter_id)
        question.chapter_id = body.chapter_id
    db.commit()
    return QuestionOut.model_validate(question).model_copy(update={
        "chapter_name": chapter_name(db, question), "knowledge_points": question_refs(db, question)})
