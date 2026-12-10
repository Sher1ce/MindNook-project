"""首页三分钟复习：复用 SRS 与记忆弱点，只在显式开测时加入既有队列。"""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from ...models import KnowledgePoint, KnowledgePointQuestion, Question, ReviewItem, now
from ...models.memory_models import LearnerMemory
from ...schemas.quick_review import QuickReviewMetadata
from ..knowledge.memory_self_manage import compute_decay_urgency, is_weakness
from ..platform.auth_context import current_user_id
from ..teaching import exam_guard
from .review_metadata import review_metadata
from .review_queue import due_queue


def candidates(db):
    exam_guard.guard(db)
    uid, stamp = current_user_id(), now()
    items, seen, points_seen = [], set(), set()
    for row, question, *_ in due_queue(db, timestamp=stamp):
        if question.answer and question.id not in seen:
            items.append(dict(id=f"srs:{row.id}", title=question.stem[:120], reason="间隔复习已到期",
                              question_id=question.id, available=True,
                              **review_metadata(db, question, document_id=row.document_id)))
            seen.add(question.id)
        if len(items) == 3:
            return items
    memories = db.scalars(select(LearnerMemory).where(
        LearnerMemory.user_id == uid, LearnerMemory.status == "active",
        LearnerMemory.is_baseline.is_(False),
    )).all()
    ranked = sorted((m for m in memories if is_weakness(m)),
                    key=lambda m: (-compute_decay_urgency(m, stamp), m.id))
    for memory in ranked:
        if len(items) >= 3:
            break
        point = db.scalar(select(KnowledgePoint).where(
            KnowledgePoint.id == memory.knowledge_point_id, KnowledgePoint.user_id == uid))
        if not point:
            continue
        if point.id in points_seen:
            continue
        points_seen.add(point.id)
        question = db.scalar(select(Question).join(
            KnowledgePointQuestion, KnowledgePointQuestion.question_id == Question.id,
        ).where(KnowledgePointQuestion.knowledge_point_id == point.id,
                Question.user_id == uid, Question.answer != "").order_by(Question.id))
        if question and question.id in seen:
            continue
        metadata = (review_metadata(db, question, point=point) if question is not None else
                    dict(knowledge_point_id=point.id, knowledge_point_name=point.name))
        items.append(dict(id=f"memory:{memory.id}", title=point.name, reason="记忆库薄弱知识点",
                          question_id=question.id if question else None, available=question is not None,
                          **metadata))
        if question:
            seen.add(question.id)
    return items


def start(db, target_id):
    exam_guard.guard(db)
    target = next((item for item in candidates(db) if item["id"] == target_id), None)
    if not target or not target["available"]:
        raise HTTPException(404, "该复习项已更新或暂无可判分题目，请刷新后重试")
    uid = current_user_id()
    question = db.scalar(select(Question).where(Question.id == target["question_id"], Question.user_id == uid))
    if question is None:
        raise HTTPException(404, "未找到该复习题目")
    db.execute(insert(ReviewItem).values(user_id=uid, question_id=question.id,
               document_id=question.source_document_id, due_at=now(), wrong_count=0)
               .on_conflict_do_nothing(index_elements=[ReviewItem.question_id]))
    row = db.scalar(select(ReviewItem).where(ReviewItem.question_id == question.id, ReviewItem.user_id == uid))
    if row is None:
        raise HTTPException(404, "未找到该复习项")
    db.commit()
    # 只投影题面和选项，绝不返回答案、解析或内部评分字段。
    options = [{"key": str(o["key"]), "text": str(o["text"])} for o in (question.options or [])
               if isinstance(o, dict) and "key" in o and "text" in o]
    metadata = QuickReviewMetadata.model_validate(target).model_dump()
    return dict(review_id=row.id, stem=question.stem, options=options, **metadata)
