import string
import unicodedata
from datetime import timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import object_session

from ..models import (
    Document, KnowledgePoint, KnowledgePointDocument, KnowledgePointQuestion,
    Question, ReviewItem, Subject, now,
)
from ..schemas import KnowledgePointDetail, KnowledgePointOut, KnowledgePointRef


def normalized_name(name: str) -> str:
    return "".join(char for char in name.strip()
                   if char not in string.punctuation
                   and not unicodedata.category(char).startswith("P")).strip()


def mastery_of(kp) -> float:
    score = (50 - min(60, 15 * (kp.wrong_count or 0))
             + min(50, 10 * (kp.review_correct or 0))
             - min(50, 10 * ((kp.review_count or 0) - (kp.review_correct or 0))))
    activity = kp.last_activity_at
    if activity is not None:
        if activity.tzinfo is not None:
            activity = activity.astimezone(timezone.utc).replace(tzinfo=None)
        elapsed = (now() - activity).total_seconds()
        if elapsed > 7 * 86400:
            # 四个周期之后已到衰减下限，无须计算更大的幂。
            score *= max(0.7, 0.9 ** min(4, int(elapsed // (7 * 86400))))
    return round(max(0.0, min(100.0, score)), 1)


def touch(kp, *, wrong: bool | None = None, correct: bool | None = None):
    """wrong 标记测验错误；correct 标记复习结果，复习失败只扣复习分。"""
    if (wrong is None) == (correct is None):
        raise ValueError("应指定一次测验错误或复习结果")
    if wrong is True:
        kp.wrong_count = (kp.wrong_count or 0) + 1
    else:
        kp.review_count = (kp.review_count or 0) + 1
        kp.review_correct = (kp.review_correct or 0) + int(correct if correct is not None else True)
    kp.last_activity_at = now()
    kp.mastery = mastery_of(kp)


def _link(kp, identifier: str, model, target, field: str):
    db = object_session(kp)
    if db is None:
        raise ValueError("知识点必须属于数据库会话")
    db.flush()
    record = db.get(target, identifier)
    if record is None or record.user_id != kp.user_id:
        raise HTTPException(404, "未找到指定关联记录")
    exists = db.scalar(select(model.id).where(
        model.knowledge_point_id == kp.id, getattr(model, field) == identifier
    ))
    if exists is None:
        db.add(model(knowledge_point_id=kp.id, **{field: identifier}))
        db.flush()


def link_document(kp, document_id):
    _link(kp, document_id, KnowledgePointDocument, Document, "document_id")


def link_question(kp, question_id):
    _link(kp, question_id, KnowledgePointQuestion, Question, "question_id")


def upsert_points(db, user_id, subject_id, document_id, items) -> list[KnowledgePoint]:
    existing = db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == user_id, KnowledgePoint.subject_id == subject_id
    ).order_by(KnowledgePoint.created_at, KnowledgePoint.id)).all()
    by_name = {normalized_name(kp.name): kp for kp in existing}
    involved = {}
    for item in items:
        name = item["name"].strip()
        key = normalized_name(name)
        if not key:
            raise HTTPException(422, "知识点名称不能为空或只有标点")
        kp = by_name.get(key)
        if kp is None:
            kp = KnowledgePoint(user_id=user_id, subject_id=subject_id, name=name,
                                summary=item.get("summary", ""), detail=item.get("detail", ""),
                                importance=item.get("importance", 3))
            db.add(kp)
            db.flush()
            by_name[key] = kp
        else:
            for field in ("summary", "detail"):
                if len(item.get(field, "")) > len(getattr(kp, field)):
                    setattr(kp, field, item[field])
            kp.importance = max(kp.importance, item.get("importance", 3))
        if document_id is not None:
            link_document(kp, document_id)
        involved[kp.id] = kp
    return sorted(involved.values(), key=lambda kp: (kp.created_at, kp.id))


def points_for_question(db, question) -> list[KnowledgePoint]:
    return list(db.scalars(select(KnowledgePoint).join(KnowledgePointQuestion).where(
        KnowledgePointQuestion.question_id == question.id,
        KnowledgePoint.user_id == question.user_id,
    ).order_by(KnowledgePoint.created_at, KnowledgePoint.id)))


def question_refs(db, question):
    return [KnowledgePointRef.model_validate(kp) for kp in points_for_question(db, question)]


def points_for_document(db, document) -> list[KnowledgePoint]:
    return list(db.scalars(select(KnowledgePoint).join(KnowledgePointDocument).where(
        KnowledgePointDocument.document_id == document.id,
        KnowledgePoint.user_id == document.user_id,
    ).order_by(KnowledgePoint.created_at, KnowledgePoint.id)))


def point_out(db, kp) -> KnowledgePointOut:
    documents = db.scalars(select(Document.id).join(KnowledgePointDocument).where(
        KnowledgePointDocument.knowledge_point_id == kp.id, Document.user_id == kp.user_id
    ).order_by(Document.created_at, Document.id)).all()
    document_chapters = select(Document.chapter_id).join(KnowledgePointDocument).where(
        KnowledgePointDocument.knowledge_point_id == kp.id, Document.user_id == kp.user_id,
    )
    question_chapters = select(func.coalesce(Question.chapter_id, Document.chapter_id)).join(
        KnowledgePointQuestion, KnowledgePointQuestion.question_id == Question.id,
    ).outerjoin(Document, (Document.id == Question.source_document_id)
                & (Document.user_id == kp.user_id)).where(
        KnowledgePointQuestion.knowledge_point_id == kp.id, Question.user_id == kp.user_id,
    )
    chapters = sorted(identifier for identifier in db.scalars(document_chapters.union(question_chapters))
                      if identifier is not None)
    return KnowledgePointOut(
        **{field: getattr(kp, field) for field in KnowledgePointOut.model_fields
           if field not in {"mastery", "subject_name", "document_ids", "chapter_ids"}},
        mastery=mastery_of(kp), document_ids=documents, chapter_ids=chapters,
        subject_name=db.scalar(select(Subject.name).where(
            Subject.id == kp.subject_id, Subject.user_id == kp.user_id
        )) if kp.subject_id else None,
    )


def point_detail(db, kp) -> KnowledgePointDetail:
    documents = db.scalars(select(Document).join(KnowledgePointDocument).where(
        KnowledgePointDocument.knowledge_point_id == kp.id, Document.user_id == kp.user_id
    ).order_by(Document.created_at, Document.id)).all()
    questions = db.execute(select(Question, ReviewItem.wrong_count).join(
        KnowledgePointQuestion, KnowledgePointQuestion.question_id == Question.id
    ).outerjoin(ReviewItem, (ReviewItem.question_id == Question.id)
                & (ReviewItem.user_id == kp.user_id)).where(
        KnowledgePointQuestion.knowledge_point_id == kp.id, Question.user_id == kp.user_id
    ).order_by(Question.id)).all()
    return KnowledgePointDetail(
        **point_out(db, kp).model_dump(),
        documents=[{"id": doc.id, "title": doc.title} for doc in documents],
        questions=[{"id": q.id, "stem": q.stem, "type": q.type, "wrong_count": wrong or 0}
                   for q, wrong in questions],
    )


def merge_points(db, source, target):
    """PATCH 改名/换学科撞名时保留所有关联及历史计数。"""
    for field in ("summary", "detail"):
        if len(getattr(source, field)) > len(getattr(target, field)):
            setattr(target, field, getattr(source, field))
    target.importance = max(source.importance, target.importance)
    for field in ("wrong_count", "review_count", "review_correct"):
        setattr(target, field, getattr(target, field) + getattr(source, field))
    target.last_activity_at = max(source.last_activity_at, target.last_activity_at)
    target.mastery = mastery_of(target)
    for doc in points_document_ids(db, source):
        link_document(target, doc)
    for question_id in db.scalars(select(KnowledgePointQuestion.question_id).where(
        KnowledgePointQuestion.knowledge_point_id == source.id
    )).all():
        link_question(target, question_id)
    db.delete(source)
    db.flush()
    return target


def points_document_ids(db, kp):
    return db.scalars(select(KnowledgePointDocument.document_id).where(
        KnowledgePointDocument.knowledge_point_id == kp.id
    )).all()
