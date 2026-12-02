from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import Chapter
from ...schemas import OK
from ...services.materials import chapters as service
from ...services.platform.auth_context import current_user_id
from ...services.materials.documents import owned, validate_subject

router = APIRouter(prefix="/chapters", tags=["章节"])


class ChapterIn(BaseModel):
    subject_id: str
    name: str = Field(min_length=1, max_length=200)


class ChapterPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    order_index: int | None = None


@router.get("")
def list_chapters(subject_id: str | None = None, db: Session = Depends(get_db)):
    query = select(Chapter).where(Chapter.user_id == current_user_id())
    if subject_id is not None:
        query = query.where(Chapter.subject_id == subject_id)
    return [service.chapter_out(db, row) for row in db.scalars(query.order_by(Chapter.order_index, Chapter.created_at, Chapter.id))]


@router.post("")
def create_chapter(body: ChapterIn, db: Session = Depends(get_db)):
    validate_subject(db, body.subject_id)
    chapter = service.upsert_chapter(db, current_user_id(), body.subject_id, body.name)
    db.commit()
    return service.chapter_out(db, chapter)


@router.patch("/{chapter_id}")
def patch_chapter(chapter_id: str, body: ChapterPatch, db: Session = Depends(get_db)):
    chapter = owned(db, Chapter, chapter_id)
    if body.name is not None:
        if not service.normalized_name(body.name):
            raise HTTPException(422, "章节名不能为空")
        target = next((row for row in db.scalars(select(Chapter).where(
            Chapter.user_id == chapter.user_id, Chapter.subject_id == chapter.subject_id,
            Chapter.id != chapter.id))
            if service.normalized_name(row.name) == service.normalized_name(body.name)), None)
        if target is not None:
            service.remove_chapter(db, chapter, target.id)
            chapter = target
        chapter.name = body.name.strip()
    if body.order_index is not None:
        chapter.order_index = body.order_index
    db.commit()
    return service.chapter_out(db, chapter)


@router.delete("/{chapter_id}", response_model=OK)
def delete_chapter(chapter_id: str, db: Session = Depends(get_db)):
    service.remove_chapter(db, owned(db, Chapter, chapter_id))
    db.commit()
    return OK()
