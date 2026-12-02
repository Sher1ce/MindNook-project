import re

from fastapi import HTTPException
from sqlalchemy import func, select, update

from ...models import Chapter, Document, Question, KnowledgePoint, KnowledgePointDocument, KnowledgePointQuestion
from .documents import owned


def normalized_name(name):
    return re.sub(r"\s+", "", name)


def upsert_chapter(db, user_id, subject_id, name):
    name = name.strip()
    if not normalized_name(name):
        raise HTTPException(422, "章节名不能为空")
    rows = db.scalars(select(Chapter).where(
        Chapter.user_id == user_id, Chapter.subject_id == subject_id
    ).order_by(Chapter.created_at, Chapter.id)).all()
    for row in rows:
        if normalized_name(row.name) == normalized_name(name):
            return row
    row = Chapter(user_id=user_id, subject_id=subject_id, name=name)
    db.add(row)
    db.flush()
    return row


def validate_chapter(db, chapter_id, subject_id=None):
    if chapter_id is None:
        return None
    chapter = owned(db, Chapter, chapter_id)
    if subject_id is not None and chapter.subject_id != subject_id:
        raise HTTPException(400, "章节与学科不一致")
    return chapter


def chapter_name(db, record):
    return db.scalar(select(Chapter.name).where(
        Chapter.id == record.chapter_id, Chapter.user_id == record.user_id
    )) if record.chapter_id else None


def chapter_out(db, chapter):
    documents = select(Document.id).where(Document.chapter_id == chapter.id,
                                           Document.user_id == chapter.user_id)
    questions = select(Question.id).where(Question.chapter_id == chapter.id,
                                           Question.user_id == chapter.user_id)
    points = select(KnowledgePointDocument.knowledge_point_id).where(
        KnowledgePointDocument.document_id.in_(documents)
    ).union(select(KnowledgePointQuestion.knowledge_point_id).where(
        KnowledgePointQuestion.question_id.in_(questions)))
    return dict(id=chapter.id, subject_id=chapter.subject_id, name=chapter.name,
                order_index=chapter.order_index,
                document_count=db.scalar(select(func.count()).select_from(documents.subquery())),
                knowledge_point_count=db.scalar(select(func.count()).select_from(KnowledgePoint).where(
                    KnowledgePoint.user_id == chapter.user_id, KnowledgePoint.id.in_(points))))


def remove_chapter(db, chapter, replacement=None):
    for model in (Document, Question):
        db.execute(update(model).where(model.chapter_id == chapter.id).values(chapter_id=replacement))
    db.delete(chapter)
    db.flush()


def ensure_chapters_from_document(db, document):
    if not document.subject_id:
        return []
    from ..knowledge.knowledge import points_for_document
    pattern = re.compile(r"第\s*[零〇一二三四五六七八九十百千万两\d]+\s*[章节]|\b(?:Unit|Chapter)\s+\d+\b", re.I)
    rows = {}
    for title in [document.title, *(kp.name for kp in points_for_document(db, document))]:
        for match in pattern.finditer(title):
            row = upsert_chapter(db, document.user_id, document.subject_id, match.group())
            rows[row.id] = row
    if document.chapter_id is None and len(rows) == 1:
        document.chapter_id = next(iter(rows))
    return list(rows.values())
