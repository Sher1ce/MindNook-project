"""教域：R7 任务令牌、源校验与执行事务门禁。"""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

from ...models import (Chunk, Course, Document, KnowledgePoint, LearningEvent, LectureBlock,
                      MistakeState, Question, ReviewItem, UserSettings, UserWord, now)
from .daily_plan import error, read_task_token, _snapshot_hash
from ..review.review_metadata import public_options
from ..review.srs import next_slot, review_date


def begin_write(db):
    """Even an existing read transaction must acquire the SQLite write reservation."""
    try:
        if db.get_bind().dialect.name == "sqlite":
            if not db.in_transaction():
                db.execute(text("BEGIN IMMEDIATE"))
            else:
                db.execute(text("UPDATE daily_task_completions SET minutes=minutes WHERE 0"))
    except OperationalError as exc:
        db.rollback()
        raise error(409, "BUDGET_EXCEEDED", "计划正在被并发处理，请重试") from exc


def token_payload(user_id, task_id, task_token):
    payload = read_task_token(task_token)
    if payload.get("u") != user_id:
        snapshot = payload.get("s")
        if not isinstance(snapshot, dict) or snapshot.get("token_version") != 2:
            raise error(422, "INVALID_TOKEN", "任务令牌不属于当前用户")
        raise error(404, "NOT_FOUND", "未找到指定任务")
    if payload.get("t") != task_id:
        raise error(422, "INVALID_TOKEN", "任务令牌与任务 ID 不一致")
    try:
        day = date.fromisoformat(str(payload.get("d")))
        minutes = int(payload.get("m"))
    except (ValueError, TypeError) as exc:
        raise error(422, "INVALID_TOKEN", "任务令牌日期或分钟不合法") from exc
    snapshot = payload.get("s")
    if (day != review_date(now()) or minutes <= 0 or not isinstance(snapshot, dict)
            or payload.get("h") != _snapshot_hash(snapshot)):
        raise error(422, "INVALID_TOKEN", "任务令牌已失效，请重新获取计划")
    return payload, day, snapshot


def owned(db, model, identifier, user_id):
    row = db.get(model, identifier) if identifier else None
    if row is None or row.user_id != user_id:
        raise error(404, "NOT_FOUND", "未找到指定记录")
    return row


def changed():
    raise error(409, "SOURCE_CHANGED", "任务来源或执行状态已改变，请刷新计划")


def check_source(db, user_id, snapshot):
    source = snapshot.get("source") or {}
    point_id = snapshot.get("target_point")
    if point_id:
        owned(db, KnowledgePoint, point_id, user_id)
    doc_id, chunk_id = source.get("doc_id"), source.get("chunk_id")
    if doc_id:
        document = owned(db, Document, doc_id, user_id)
        if document.status in {"deleted", "archived", "disabled", "failed"}:
            changed()
    if chunk_id:
        from ...models.curation_models import active_chunk
        chunk = owned(db, Chunk, chunk_id, user_id)
        if doc_id and chunk.document_id != doc_id:
            changed()
        document = owned(db, Document, chunk.document_id, user_id)
        if document.status in {"deleted", "archived", "disabled", "failed"}:
            changed()
        if db.scalar(select(Chunk.id).where(Chunk.id == chunk_id, active_chunk())) is None:
            changed()
    if snapshot.get("kind") != "word" and not (chunk_id or source.get("page_no")):
        changed()


def check_question_source(db, question, snapshot):
    from ..review.mistake_states import question_source
    current = question_source(db, question)
    expected = snapshot.get("source") or {}
    if not current or any(expected.get(key) != current.get(key)
                          for key in ("doc_id", "chunk_id", "page_no")):
        changed()


def block_owned(db, block_id, user_id):
    block = db.get(LectureBlock, block_id) if block_id else None
    if block is None:
        raise error(404, "NOT_FOUND", "未找到指定讲义块")
    owned(db, Course, block.course_id, user_id)
    return block


def check_review_quota(db, user_id, item, day):
    if item.last_review_date == day:
        return
    settings = db.get(UserSettings, user_id)
    quota = settings.review_daily_quota if settings else 10
    used = db.scalar(select(func.count()).select_from(ReviewItem).where(
        ReviewItem.user_id == user_id, ReviewItem.last_review_date == day)) or 0
    if used >= quota:
        raise error(409, "REVIEW_QUOTA_EXCEEDED", "今日复习首题配额已用完")


def validate_execution(db, user_id, snapshot, day, *, enforce_quota=False):
    check_source(db, user_id, snapshot)
    action = snapshot.get("action") or {}
    kind, identifier = action.get("kind"), action.get("ref_id")
    if not action and snapshot.get("kind") == "practice" and not snapshot.get("block_id"):
        refs = snapshot.get("question_refs") or []
        if len(refs) != 1 or refs[0].get("kind") != "question":
            changed()
        kind, identifier = "question", refs[0].get("id")
    if not action and snapshot.get("kind") == "review":
        refs = snapshot.get("question_refs") or []
        if len(refs) != 1 or refs[0].get("kind") != "review_item":
            changed()
        kind, identifier = "review_item", refs[0].get("id")
    obligations = snapshot.get("obligations") or []
    # Check all merged obligations, not merely the visible primary action.
    for obligation in obligations:
        fact_kind, ref_id = obligation.get("kind"), obligation.get("ref_id")
        if fact_kind == "srs":
            item = owned(db, ReviewItem, ref_id, user_id)
            owned(db, Question, item.question_id, user_id)
            slot = next_slot(item, day)
            if (slot > 2 or slot != obligation.get("slot", 1) or item.due_at > now()
                    or obligation.get("question_key") != item.question_id):
                changed()
            if enforce_quota:
                check_review_quota(db, user_id, item, day)
        elif fact_kind == "mistake_redo":
            state = owned(db, MistakeState, ref_id, user_id)
            if (state.status != "corrected" or state.redo_at is None or state.redo_at > now()
                    or state.cycle != obligation.get("cycle", 1)):
                changed()
        elif fact_kind == "retention":
            from ..review.retention import _completed, _due_at
            check = owned(db, LearningEvent, ref_id, user_id)
            detail = check.detail if isinstance(check.detail, dict) else {}
            block_owned(db, check.block_id or detail.get("block_id"), user_id)
            due = _due_at(detail)
            if check.kind != "check" or not detail.get("question") or due is None or due > now() or _completed(db, check):
                changed()
    if kind == "review_item":
        item = owned(db, ReviewItem, identifier, user_id)
        question = owned(db, Question, item.question_id, user_id)
        check_question_source(db, question, snapshot)
        return {"prompt": question.stem, "options": public_options(question.options)}
    if kind == "retention_check":
        check = owned(db, LearningEvent, identifier, user_id)
        block_id = check.block_id or (check.detail or {}).get("block_id")
        block_owned(db, block_id, user_id)
        return {"prompt": (check.detail or {}).get("question", ""), "options": [], "block_id": block_id}
    if kind == "mistake":
        from ..review.mistake_states import question_of
        state = owned(db, MistakeState, identifier, user_id)
        question = question_of(db, state)
        if question is not None:
            owned(db, Question, question.id, user_id)
            check_question_source(db, question, snapshot)
            return {"prompt": question.stem, "options": question.options or []}
        block = block_owned(db, state.block_id, user_id)
        row = next((q for q in block.questions or [] if isinstance(q, dict)
                    and str(q.get("id") or q.get("question_id")) == str(state.question_key)), None)
        if row is None:
            changed()
        return {"prompt": row.get("stem") or row.get("question") or "", "options": row.get("options") or []}
    if kind == "word":
        word = owned(db, UserWord, identifier, user_id)
        if snapshot.get("due_at") is not None and (word.status == "mastered" or word.due_at > now()):
            changed()
        return {"prompt": word.word, "options": []}
    if kind == "lesson":
        block = block_owned(db, snapshot.get("block_id"), user_id)
        if block.status == "completed":
            changed()
        rows = block.questions or []
        wanted = {str(q.get("question_key") or q.get("id")) for q in snapshot.get("question_refs") or []}
        prompts = [{"id": str(q.get("id")), "prompt": q.get("stem") or q.get("question") or "",
                    "options": q.get("options") or []} for q in rows if isinstance(q, dict) and str(q.get("id")) in wanted]
        return {"prompt": block.content_md if snapshot.get("kind") == "watch" else "\n".join(q["prompt"] for q in prompts),
                "options": [], "questions": prompts, "block_id": block.id}
    if kind == "question":
        question = owned(db, Question, identifier, user_id)
        check_question_source(db, question, snapshot)
        return {"prompt": question.stem, "options": question.options or []}
    changed()


def validate_plan_context(db, *, user_id, plan_context, action_kind, ref_id, lock=True,
                          question_key=None):
    """Validate immediately before the fact write; returns the signed snapshot."""
    if plan_context is None:
        return None
    context = plan_context.model_dump() if hasattr(plan_context, "model_dump") else plan_context
    if lock:
        begin_write(db)
    _, day, snapshot = token_payload(user_id, context.get("task_id"), context.get("task_token", ""))
    action = snapshot.get("action") or {}
    permitted = action == {"kind": action_kind, "ref_id": ref_id}
    if not action and action_kind == "question" and snapshot.get("kind") == "practice":
        permitted = any(ref.get("kind") == "question" and ref.get("id") == ref_id
                        for ref in snapshot.get("question_refs") or [])
    if not action and action_kind == "review_item" and snapshot.get("kind") == "review":
        permitted = any(ref.get("kind") == "review_item" and ref.get("id") == ref_id
                        for ref in snapshot.get("question_refs") or [])
    if action_kind == "lesson" and permitted and snapshot.get("kind") != "watch":
        allowed = {str(ref.get("question_key") or ref.get("id"))
                   for ref in snapshot.get("question_refs") or []}
        permitted = question_key is not None and str(question_key) in allowed
    if action.get("kind") == "mistake" and action_kind in {"lesson", "question"}:
        state = owned(db, MistakeState, action.get("ref_id"), user_id)
        if action_kind == "lesson":
            permitted = (state.block_id == ref_id and question_key is not None
                         and str(state.question_key) == str(question_key))
        else:
            permitted = state.question_id == ref_id and question_key in (None, state.question_id)
    if action_kind == "mistake":
        permitted |= any(o.get("kind") == "mistake_redo" and o.get("ref_id") == ref_id
                         for o in snapshot.get("obligations") or [])
    if not permitted:
        raise error(422, "ACTION_MISMATCH", "执行对象与计划任务不一致")
    if action_kind == "mistake":
        # Verification follows the original answer; SRS may already be scheduled
        # forward. Validate only the immutable source and this redo cycle here.
        check_source(db, user_id, snapshot)
        state = owned(db, MistakeState, ref_id, user_id)
        expected = next((o for o in snapshot.get("obligations") or []
                         if o.get("kind") == "mistake_redo" and o.get("ref_id") == ref_id), {})
        if state.cycle != expected.get("cycle", state.cycle):
            changed()
    else:
        validate_execution(db, user_id, snapshot, day, enforce_quota=True)
    return snapshot
