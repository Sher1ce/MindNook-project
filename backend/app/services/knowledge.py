import string
import unicodedata
from datetime import timezone
from types import SimpleNamespace

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import object_session

from ..models import (
    Document, KnowledgePoint, KnowledgePointDocument, KnowledgePointQuestion,
    Question, ReviewItem, Subject, now,
)
from ..schemas import KnowledgePointDetail, KnowledgePointOut, KnowledgePointRef
from .concurrency import atomic_update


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
    increments = {"wrong_count": 1} if wrong is True else {
        "review_count": 1, "review_correct": int(correct if correct is not None else True),
    }
    activity = now()
    state = SimpleNamespace(**{field: (getattr(kp, field) or 0) + increments.get(field, 0)
                               for field in ("wrong_count", "review_count", "review_correct")},
                            last_activity_at=activity)
    db = object_session(kp) if hasattr(kp, "_sa_instance_state") else None
    if db is not None and kp.id is not None:
        atomic_update(db, kp, {"last_activity_at": activity, "mastery": mastery_of(state)}, increments)
    else:
        for field in increments:
            setattr(kp, field, getattr(state, field))
        kp.last_activity_at = activity
        kp.mastery = mastery_of(state)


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
    return points_out(db, [kp])[0]


def points_out(db, points) -> list[KnowledgePointOut]:
    if not points:
        return []
    identifiers = [kp.id for kp in points]
    user_id = points[0].user_id
    documents = {identifier: [] for identifier in identifiers}
    chapters = {identifier: set() for identifier in identifiers}
    for identifier, document_id, chapter_id in db.execute(select(
        KnowledgePointDocument.knowledge_point_id, Document.id, Document.chapter_id,
    ).join(Document, Document.id == KnowledgePointDocument.document_id).where(
        KnowledgePointDocument.knowledge_point_id.in_(identifiers), Document.user_id == user_id,
    ).order_by(Document.created_at, Document.id)):
        documents[identifier].append(document_id)
        if chapter_id is not None:
            chapters[identifier].add(chapter_id)
    for identifier, chapter_id in db.execute(select(
        KnowledgePointQuestion.knowledge_point_id, func.coalesce(Question.chapter_id, Document.chapter_id),
    ).join(Question, Question.id == KnowledgePointQuestion.question_id).outerjoin(
        Document, (Document.id == Question.source_document_id) & (Document.user_id == user_id),
    ).where(KnowledgePointQuestion.knowledge_point_id.in_(identifiers), Question.user_id == user_id)):
        if chapter_id is not None:
            chapters[identifier].add(chapter_id)
    subjects = dict(db.execute(select(Subject.id, Subject.name).where(
        Subject.id.in_({kp.subject_id for kp in points}), Subject.user_id == user_id,
    )).all())
    return [KnowledgePointOut(
        **{field: getattr(kp, field) for field in KnowledgePointOut.model_fields
           if field not in {"mastery", "subject_name", "document_ids", "chapter_ids"}},
        mastery=mastery_of(kp), document_ids=documents[kp.id], chapter_ids=sorted(chapters[kp.id]),
        subject_name=subjects.get(kp.subject_id),
    ) for kp in points]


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


def record_quiz_errors(db, questions, user_id):
    if not questions:
        return
    counts = select(KnowledgePointQuestion.knowledge_point_id, func.count().label("total")).where(
        KnowledgePointQuestion.question_id.in_([question.id for question in questions]),
    ).group_by(KnowledgePointQuestion.knowledge_point_id).cte("wrong_knowledge_counts")
    delta = select(counts.c.total).where(
        counts.c.knowledge_point_id == KnowledgePoint.id,
    ).scalar_subquery()
    wrong = KnowledgePoint.wrong_count + delta
    mastery = func.max(0, func.min(100, 50 - func.min(60, 15 * wrong)
        + func.min(50, 10 * KnowledgePoint.review_correct)
        - func.min(50, 10 * (KnowledgePoint.review_count - KnowledgePoint.review_correct))))
    db.execute(update(KnowledgePoint).where(
        KnowledgePoint.user_id == user_id,
        KnowledgePoint.id.in_(select(counts.c.knowledge_point_id)),
    ).values(wrong_count=wrong, version=KnowledgePoint.version + 1,
             last_activity_at=now(), mastery=mastery).execution_options(synchronize_session=False))
