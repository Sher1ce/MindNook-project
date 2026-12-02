"""shared：Q9 首页按需评估三类信号；不运行后台任务、不调用 LLM。"""
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import SQLAlchemyError

from ...models import AiHintLedger, Document, KnowledgeEvidence, KnowledgePoint, UserSettings, now
from .assistant_context import guard_assessment, quality
from ..review.due_service import due_reviews
from ..review.srs import review_date

LIMIT = 3


def enabled(db, user_id):
    value = db.scalar(select(UserSettings.ai_proactive_hints).where(UserSettings.user_id == user_id))
    return value is not False


def _wrong_point(db, user_id, timestamp):
    # 只读原始去重证据，不使用累计 wrong_count；最近两次必须均已判错。
    rows = db.execute(select(KnowledgeEvidence.knowledge_point_id, KnowledgeEvidence.correct,
        KnowledgeEvidence.dedupe_key, KnowledgeEvidence.id).join(KnowledgePoint).where(
        KnowledgeEvidence.user_id == user_id, KnowledgePoint.user_id == user_id,
        KnowledgeEvidence.created_at >= timestamp - timedelta(hours=24),
        KnowledgeEvidence.created_at <= timestamp, KnowledgeEvidence.correct.is_not(None),
        KnowledgeEvidence.source.in_(("quiz", "photo", "review", "variant", "lesson")),
    ).order_by(KnowledgeEvidence.created_at.desc(), KnowledgeEvidence.id.desc()))
    by_point, seen = {}, set()
    for point_id, correct, dedupe, identifier in rows:
        key = (point_id, dedupe or identifier)
        if key in seen:
            continue
        seen.add(key)
        values = by_point.setdefault(point_id, [])
        if len(values) < 2:
            values.append(correct)
    return next((point for point, values in by_point.items() if values == [False, False]), None)


def candidates(db, user_id, timestamp):
    point = _wrong_point(db, user_id, timestamp)
    if point:
        yield {"kind": "repeated_wrong", "title": "这个知识点最近连续出错",
               "detail": "近 24 小时最近两次有效判分均错，建议回看讲解。",
               "actions": [{"kind": "reteach", "label": "重讲本知识点", "target": {"point_id": point}}]}
    # 资料仅消费已记录的清洗统计，未知不能当 0 或凭字符猜测。
    unknown = func.json_extract(Document.clean_stats, "$.unknown_glyphs")
    doc = db.scalar(select(Document).where(Document.user_id == user_id,
        (Document.status == "failed") | ((Document.status == "ready") & (unknown > 20) &
            (func.json_type(Document.clean_stats, "$.unknown_glyphs") == "integer")))
        .order_by(Document.updated_at.desc(), Document.id).limit(1))
    if doc and quality(doc)["issue_codes"]:
        yield {"kind": "asset_issue", "title": "有资料需要检查",
               "detail": "资料解析失败或已记录的 OCR 不确定字形超过 20 处。",
               "actions": [{"kind": "open_document", "label": "查看资料体检", "target": {"doc_id": doc.id}}]}
    if len(due_reviews(db, user_id, as_of=timestamp)) >= 10:
        yield {"kind": "review_backlog", "title": "到期复习有积压",
               "detail": "到期复习至少 10 项，建议从现有复习入口继续。",
               "actions": [{"kind": "open_review", "label": "去复习", "target": {}}]}


def hints(db, user_id):
    from fastapi import HTTPException

    timestamp = now()
    day = review_date(timestamp).isoformat()
    key = (user_id, day)
    empty = {"hints": [], "ledger": {"used": 0, "limit": LIMIT}}
    try:
        row = db.get(AiHintLedger, key)
        used = row.count if row else 0
        empty["ledger"]["used"] = used
        if not enabled(db, user_id) or used >= LIMIT:
            return empty
        try:
            guard_assessment(db, user_id)  # 主动提醒在作答中静默（不 409），陈旧会话先被清理
        except HTTPException:
            return empty
        options = list(candidates(db, user_id, timestamp))
        if not options:
            return empty
        # 同时有多信号时轮换，单响应仅签发一张卡，一张卡消耗一次额度。
        candidate = next((item for item in options if not row or item["kind"] != row.last_kind), options[0])
        db.rollback()  # 结束读取快照，下面唯一事务做 UPSERT + 带条件自增
        db.execute(insert(AiHintLedger).values(user_id=user_id, date=day, count=0)
                   .on_conflict_do_nothing(index_elements=["user_id", "date"]))
        allowed = ~select(UserSettings.user_id).where(UserSettings.user_id == user_id,
            UserSettings.ai_proactive_hints.is_(False)).exists()
        claimed = db.execute(update(AiHintLedger).where(AiHintLedger.user_id == user_id,
            AiHintLedger.date == day, AiHintLedger.count < LIMIT, allowed)
            .values(count=AiHintLedger.count + 1, last_kind=candidate["kind"])
            .returning(AiHintLedger.count)).scalar_one_or_none()
        db.commit()
        if claimed is None:
            db.expire_all()
            current = db.get(AiHintLedger, key)
            return {"hints": [], "ledger": {"used": current.count if current else 0, "limit": LIMIT}}
        return {"hints": [candidate], "ledger": {"used": claimed, "limit": LIMIT}}
    except SQLAlchemyError:
        db.rollback()
        # 频控/偏好读取失败时禁止签发，避免越过频控。
        return empty
