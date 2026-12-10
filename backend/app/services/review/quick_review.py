"""首页三分钟复习：复用 SRS 与记忆弱点，只在显式开测时加入既有队列。"""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from ...config import get_settings
from ...models import KnowledgePoint, KnowledgePointQuestion, Question, ReviewItem, now
from ...models.memory_models import LearnerMemory
from ...schemas.quick_review import QuickReviewMetadata
from ..knowledge.memory_self_manage import compute_decay_urgency, is_weakness
from ..platform import entry_compat
from ..platform.auth_context import current_user_id
from ..teaching import exam_guard
from ..teaching.plan_execution import begin_write, check_review_quota
from .review_metadata import public_options, review_metadata
from .review_obligation import token_for
from .review_queue import due_queue, quota_for, reviewed_today
from .srs import review_date


def _due_rows(db, stamp):
    queue = entry_compat.review_due_rows if get_settings().r7_compat_projection else due_queue
    return queue(db, timestamp=stamp)


def _due_target(db, row, question):
    return dict(id=f"srs:{row.id}", title=question.stem[:120], reason="间隔复习已到期",
                question_id=question.id, available=True,
                **review_metadata(db, question, document_id=row.document_id))


def _memory_question(db, point_id, uid):
    return db.execute(select(Question, ReviewItem.id).join(
        KnowledgePointQuestion, KnowledgePointQuestion.question_id == Question.id,
    ).outerjoin(ReviewItem, (ReviewItem.question_id == Question.id) & (ReviewItem.user_id == uid)
    ).where(KnowledgePointQuestion.knowledge_point_id == point_id,
            Question.user_id == uid, Question.answer != "").order_by(Question.id).limit(1)).first()


def candidates(db):
    exam_guard.guard(db)
    stamp = now()
    return _candidates(db, stamp, _due_rows(db, stamp))


def _candidates(db, stamp, rows):
    uid = current_user_id()
    items, seen, points_seen = [], set(), set()
    for row, question, *_ in rows:
        if question.answer and question.id not in seen:
            items.append(_due_target(db, row, question))
            seen.add(question.id)
        if len(items) == 3:
            return items
    memories = db.scalars(select(LearnerMemory).where(
        LearnerMemory.user_id == uid, LearnerMemory.status == "active",
        LearnerMemory.is_baseline.is_(False),
    )).all()
    ranked = sorted((m for m in memories if is_weakness(m)),
                    key=lambda m: (-compute_decay_urgency(m, stamp), m.id))
    can_add_review = bool(ranked) and reviewed_today(db, stamp) < quota_for(db)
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
        match = _memory_question(db, point.id, uid)
        question, review_id = match if match is not None else (None, None)
        if question is not None and question.id in seen:
            continue
        available = question is not None and review_id is None and can_add_review
        metadata = (review_metadata(db, question, point=point) if question is not None else
                    dict(knowledge_point_id=point.id, knowledge_point_name=point.name))
        items.append(dict(id=f"memory:{memory.id}", title=point.name, reason="记忆库薄弱知识点",
                          question_id=question.id if question else None, available=available,
                          **metadata))
        if question:
            seen.add(question.id)
    return items


def _resumed_memory(db, target_id, rows, uid):
    memory = db.get(LearnerMemory, target_id.removeprefix("memory:"))
    if (memory is None or memory.user_id != uid or memory.status != "active"
            or memory.is_baseline or not is_weakness(memory)):
        return None
    point = db.get(KnowledgePoint, memory.knowledge_point_id)
    if point is None or point.user_id != uid:
        return None
    bank = _memory_question(db, point.id, uid)
    if bank is not None:
        match = next(((row, question) for row, question, *_ in rows if row.id == bank[1]), None)
        if match:
            target = _due_target(db, *match)
            target.update(knowledge_point_id=point.id, knowledge_point_name=point.name)
            return target
    return None


def start(db, target_id):
    exam_guard.guard(db)
    db.commit()
    begin_write(db)
    exam_guard.guard_active(db)
    stamp = now()
    uid = current_user_id()
    rows = _due_rows(db, stamp)
    if target_id.startswith("srs:"):
        match = next(((row, question) for row, question, *_ in rows
                      if row.id == target_id[4:] and question.answer), None)
        target = _due_target(db, *match) if match else None
    else:
        target = next((item for item in _candidates(db, stamp, rows) if item["id"] == target_id), None)
        if target_id.startswith("memory:") and not (target and target["available"]):
            target = _resumed_memory(db, target_id, rows, uid)
    if not target or not target["available"]:
        raise HTTPException(404, "该复习项已更新或暂无可判分题目，请刷新后重试")
    question = db.scalar(select(Question).where(Question.id == target["question_id"], Question.user_id == uid))
    if question is None:
        raise HTTPException(404, "未找到该复习题目")
    db.execute(insert(ReviewItem).values(user_id=uid, question_id=question.id,
               document_id=question.source_document_id, due_at=stamp, wrong_count=0)
               .on_conflict_do_nothing(index_elements=[ReviewItem.question_id]))
    row = db.scalar(select(ReviewItem).where(ReviewItem.question_id == question.id, ReviewItem.user_id == uid))
    if row is None:
        raise HTTPException(404, "未找到该复习项")
    check_review_quota(db, uid, row, review_date(stamp))
    # 只投影题面和选项，绝不返回答案、解析或内部评分字段。
    options = public_options(question.options)
    metadata = QuickReviewMetadata.model_validate(target).model_dump()
    result = dict(review_id=row.id, stem=question.stem, options=options,
                  review_token=token_for(row, stamp), **metadata)
    db.commit()
    return result
