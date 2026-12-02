"""资域：持久资料治理任务、短事务租约、用户决策与冲突安全回滚。"""
import logging
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select, text, update

from ... import db as database
from ...models.curation_models import CurationItem, CurationJob
from ...models import Chunk, Document, new_id, now
from . import curation_changes as changes
from . import curation_rules as rules

logger = logging.getLogger(__name__)

LEASE_SECONDS = 120


def _owned(db, model, identifier, user_id):
    row = db.scalar(select(model).where(model.id == identifier, model.user_id == user_id))
    if row is None:
        raise HTTPException(404, "未找到指定记录")
    return row


def _write_lock(db):
    db.commit()
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))


def _expire(db, **scope):
    conditions = [getattr(CurationJob, key) == value for key, value in scope.items()]
    expired = db.execute(update(CurationJob).where(
        CurationJob.status == "running", *conditions,
        or_(CurationJob.lease_expires_at.is_(None), CurationJob.lease_expires_at <= now())
    ).values(status="queued", lease_token=None, lease_expires_at=None,
             error="租约中断，等待恢复", updated_at=now()))
    return expired.rowcount


def create_job(db, user_id, document_id, *, manual=False, commit=True):
    if commit:
        _write_lock(db)
    document = _owned(db, Document, document_id, user_id)
    if document.status != "ready":
        raise HTTPException(409, "文档尚未就绪，不能治理")
    _expire(db, user_id=user_id, document_id=document_id)
    frozen = changes.snapshot(db, document)
    checksum = changes.digest(frozen)
    stable = {"title": " ".join(frozen["title"].split()), "chunks": [
        {key: rules._ocr(value) if key == "text" else value
         for key, value in chunk.items() if key != "id"} for chunk in frozen["chunks"]]}
    auto_key = changes.digest(stable)
    active = db.scalar(select(CurationJob).where(
        CurationJob.document_id == document_id, CurationJob.user_id == user_id,
        CurationJob.status.in_(("queued", "running"))))
    if active:
        if active.input_hash != checksum:
            raise HTTPException(409, "该资料治理任务进行中，请完成后重试变更")
        if commit:
            db.commit()
        return active
    if not manual:
        previous = db.scalar(select(CurationJob).where(
            CurationJob.user_id == user_id, CurationJob.document_id == document_id,
            CurationJob.auto_key == auto_key))
        if previous:
            if commit:
                db.commit()
            return previous
    job = CurationJob(id=new_id(), user_id=user_id, document_id=document_id, input_hash=checksum,
                      auto_key=None if manual else auto_key, input_snapshot=frozen,
                      summary={"automatic": 0, "pending": 0, "skipped": 0,
                               "text": "自动0项、待确认0项、跳过0项"})
    db.add(job)
    db.flush()
    changes.save_version(db, document, "curation_input", job.id)
    if commit:
        db.commit()
    return job


def recover_jobs():
    with database.SessionLocal() as db:
        expired = _expire(db)
        if expired:
            logger.warning("curation_leases_requeued count=%s", expired)
        identifiers = list(db.scalars(select(CurationJob.id).where(CurationJob.status == "queued")))
        db.commit()
        return identifiers


def heartbeat(job_id, token):
    with database.SessionLocal() as db:
        stamp = now()
        changed = db.execute(update(CurationJob).where(
            CurationJob.id == job_id, CurationJob.status == "running",
            CurationJob.lease_token == token, CurationJob.lease_expires_at > stamp,
        ).values(heartbeat_at=stamp, lease_expires_at=stamp + timedelta(seconds=LEASE_SECONDS)))
        db.commit()
        return changed.rowcount == 1


def _summary(db, job, skipped=None):
    counts = dict(db.execute(select(CurationItem.status, func.count()).where(
        CurationItem.job_id == job.id, CurationItem.user_id == job.user_id,
        CurationItem.rolled_back_at.is_(None)).group_by(CurationItem.status)).all())
    skipped = skipped if skipped is not None else job.summary.get("warnings", [])
    automatic, pending = counts.get("auto_applied", 0), counts.get("pending", 0)
    # 已显式确认的高风险待核项（split/other）：只标记、不改原文，单独计入报告。
    reviewed_kinds = dict(db.execute(select(CurationItem.kind, func.count()).where(
        CurationItem.job_id == job.id, CurationItem.user_id == job.user_id,
        CurationItem.kind.in_(changes.REVIEW_KINDS), CurationItem.status == "accepted",
        CurationItem.rolled_back_at.is_(None)).group_by(CurationItem.kind)).all())
    reviewed = sum(reviewed_kinds.values())
    job.summary = {"automatic": automatic, "pending": pending, "skipped": len(skipped),
                   "accepted": counts.get("accepted", 0), "rejected": counts.get("rejected", 0),
                   "reviewed": reviewed, "reviewed_kinds": reviewed_kinds,
                   "warnings": skipped,
                   "text": f"自动{automatic}项、待确认{pending}项、已核对{reviewed}项、"
                           f"跳过{len(skipped)}项"}


def run_job(job_id):
    """Claim once; model work has no write lock; final effects are one transaction."""
    token = new_id()
    with database.SessionLocal() as db:
        stamp = now()
        claimed = db.execute(update(CurationJob).where(
            CurationJob.id == job_id, CurationJob.status == "queued"
        ).values(status="running", lease_token=token, heartbeat_at=stamp,
                 lease_expires_at=stamp + timedelta(seconds=LEASE_SECONDS), error=None))
        db.commit()
        if claimed.rowcount != 1:
            return
        job = db.get(CurationJob, job_id)
        frozen = job.input_snapshot
        user_id = job.user_id
        # Release the read transaction before bounded optional model work.
        db.commit()
        try:
            proposals, skipped = rules.analyze(db, frozen)
            db.rollback()
            if not heartbeat(job_id, token):
                return
            _write_lock(db)
            job = db.scalar(select(CurationJob).where(
                CurationJob.id == job_id, CurationJob.user_id == user_id,
                CurationJob.status == "running", CurationJob.lease_token == token,
                CurationJob.lease_expires_at > now()))
            if job is None:
                return
            document = _owned(db, Document, job.document_id, user_id)
            if changes.digest(changes.snapshot(db, document)) != job.input_hash:
                raise HTTPException(409, "资料在治理期间发生变化，请重新扫描")
            db.info["curation_suppress"] = True
            for proposed in proposals:
                item = CurationItem(id=new_id(), user_id=user_id, document_id=document.id,
                                    job_id=job.id, **proposed)
                db.add(item)
                if item.risk == "low" and item.kind in {"title_normalize", "ocr_fix", "duplicate"}:
                    changes.apply_item(db, item, document)
                    item.status = "auto_applied"
                    item.decided_at = now()
                else:
                    item.risk, item.status = "high", "pending"
            db.flush()
            changes.save_version(db, document, "curation_output", job.id)
            _summary(db, job, skipped)
            job.status, job.finished_at = "done", now()
            job.lease_token, job.lease_expires_at = None, None
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.warning("curation_job_failed job_id=%s status=%s error=%s", job_id,
                           exc.status_code if isinstance(exc, HTTPException) else 500,
                           type(exc).__name__)
            # A worker whose lease was replaced must not fail the new owner.
            db.execute(update(CurationJob).where(
                CurationJob.id == job_id, CurationJob.status == "running", CurationJob.lease_token == token
            ).values(status="failed", error=str(exc.detail) if isinstance(exc, HTTPException)
                     else "治理执行失败；原文与索引已保留", finished_at=now(),
                     lease_token=None, lease_expires_at=None, updated_at=now()))
            db.commit()
        finally:
            db.info.pop("curation_suppress", None)
    # 活动任务期间被跳过的重索引在这里补扫：先把本任务落定，绝不让旧任务覆盖新内容。
    rescan_after_job(job_id)


def request_rescan(db, document):
    """Flag the active job so a deferred scan runs after it settles."""
    active = db.scalar(select(CurationJob).where(
        CurationJob.user_id == document.user_id, CurationJob.document_id == document.id,
        CurationJob.status.in_(("queued", "running"))))
    if active is None or active.rescan_requested:
        return False
    active.rescan_requested = True
    db.flush()
    return True


def _clear_rescan(db, user_id, document_id):
    db.execute(update(CurationJob).where(
        CurationJob.user_id == user_id, CurationJob.document_id == document_id,
        CurationJob.rescan_requested.is_(True),
    ).values(rescan_requested=False, updated_at=now()))


def rescan_after_job(job_id):
    """Enqueue one follow-up scan for a reindex that was skipped during a job.

    A running job freezes its input, so the write that happened meanwhile is only
    analysed once this job has settled. Exactly one new job is created per document;
    the flag is cleared under the same write lock, and a second call is a no-op.
    """
    try:
        with database.SessionLocal() as db:
            job = db.get(CurationJob, job_id)
            if job is None or not job.rescan_requested:
                return None
            _write_lock(db)
            job = db.get(CurationJob, job_id)
            if job is None or not job.rescan_requested:
                db.commit()
                return None
            user_id, document_id = job.user_id, job.document_id
            document = db.scalar(select(Document).where(
                Document.id == document_id, Document.user_id == user_id))
            if document is None or document.status != "ready":
                db.commit()
                return None
            if job.rolled_back_at is not None:
                _clear_rescan(db, user_id, document_id)
                db.commit()
                return None
            if db.scalar(select(CurationJob.id).where(
                    CurationJob.user_id == user_id, CurationJob.document_id == document_id,
                    CurationJob.status.in_(("queued", "running")))) is not None:
                # 仍有活动任务；它结束时自己会带着标记补扫，这里不重复入队。
                db.commit()
                return None
            try:
                created = create_job(db, user_id, document_id, manual=True, commit=False)
            except HTTPException:
                db.rollback()
                return None
            _clear_rescan(db, user_id, document_id)
            db.commit()
            identifier, ready = created.id, created.status == "queued"
    except Exception:
        logger.error("治理补扫入队失败", exc_info=True)
        return None
    if ready:
        from .curation_queue import submit_job
        submit_job(identifier)
    return identifier


def follow_up_rescans():
    """Recovery sweep for flags whose owning job ended outside ``run_job``."""
    with database.SessionLocal() as db:
        identifiers = list(db.scalars(select(CurationJob.id).where(
            CurationJob.rescan_requested.is_(True))))
    return [created for created in (rescan_after_job(identifier) for identifier in identifiers)
            if created]


def _check_decision(db, user_id, item_id):
    item = _owned(db, CurationItem, item_id, user_id)
    job = _owned(db, CurationJob, item.job_id, user_id)
    if job.status != "done" or job.rolled_back_at or item.rolled_back_at:
        raise HTTPException(409, "任务未完成或已回滚")
    if db.scalar(select(CurationJob.id).where(
            CurationJob.document_id == item.document_id, CurationJob.user_id == user_id,
            CurationJob.status.in_(("queued", "running")))):
        raise HTTPException(409, "资料治理任务进行中，请稍后确认")
    document = _owned(db, Document, item.document_id, user_id)
    return item, job, document


def decide_item(db, user_id, item_id, accept=True, confirm=False):
    _write_lock(db)
    try:
        item, job, document = _check_decision(db, user_id, item_id)
        desired = "accepted" if accept else "rejected"
        if item.status == desired:
            db.commit()
            return item
        if item.status != "pending":
            raise HTTPException(409, "建议已处理，不能重复更改决定")
        if accept and item.kind in changes.REVIEW_KINDS and not confirm:
            # 高风险待核项必须显式确认；未确认时不改任何状态，让它留在队列。
            raise HTTPException(409, "高风险待核建议需 confirm=true 显式确认（只标记已核对，不改原文）")
        db.info["curation_suppress"] = True
        if accept:
            # Citations must still describe the current document version.
            current = {c["id"]: c for c in changes.snapshot(db, document)["chunks"]}
            corrections = db.scalars(select(CurationItem).where(
                CurationItem.job_id == job.id, CurationItem.user_id == user_id,
                CurationItem.kind == "ocr_fix", CurationItem.status == "auto_applied",
                CurationItem.rolled_back_at.is_(None))).all()
            for correction in corrections:
                replacement = current.get(correction.after.get("chunk_id"))
                if replacement and replacement["text"] == correction.after["text"]:
                    original = db.get(Chunk, correction.before["chunk_id"])
                    if original and original.user_id == user_id and original.text == correction.before["text"]:
                        current[original.id] = {"text": original.text}
            for ref in item.evidence:
                if ref.get("chunk_id") and (ref["chunk_id"] not in current or
                        ref.get("quote", "") not in current[ref["chunk_id"]]["text"]):
                    raise HTTPException(409, "建议来源片段已变化，请重新扫描")
            changes.save_version(db, document, "before_accept", job.id)
            if item.kind in changes.REVIEW_KINDS:
                changes.acknowledge_review(item)
            else:
                changes.apply_item(db, item, document)
        item.status, item.decided_at = desired, now()
        db.flush()
        _summary(db, job)
        db.commit()
        return item
    except Exception as exc:
        db.rollback()
        if not isinstance(exc, HTTPException):
            logger.error("curation_decision_failed item_id=%s error=%s", item_id, type(exc).__name__)
        raise
    finally:
        db.info.pop("curation_suppress", None)


def rollback_job(db, user_id, job_id):
    _write_lock(db)
    try:
        job = _owned(db, CurationJob, job_id, user_id)
        if job.rolled_back_at:
            db.commit()
            return job
        if job.status != "done":
            raise HTTPException(409, "只能回滚已完成任务")
        if db.scalar(select(CurationJob.id).where(
                CurationJob.document_id == job.document_id, CurationJob.user_id == user_id,
                CurationJob.status.in_(("queued", "running")))):
            raise HTTPException(409, "资料有活动治理任务，不能回滚")
        document = _owned(db, Document, job.document_id, user_id)
        # Rollback covers every change this job left in effect, including suggestions the
        # user accepted later. Undo in reverse application order so chained edits unwind.
        items = db.scalars(select(CurationItem).where(
            CurationItem.job_id == job.id, CurationItem.user_id == user_id,
            CurationItem.status.in_(("auto_applied", "accepted")),
            CurationItem.rolled_back_at.is_(None)
        ).order_by(func.coalesce(CurationItem.decided_at, CurationItem.created_at).desc(),
                   CurationItem.id.desc())).all()
        db.info["curation_suppress"] = True
        changes.save_version(db, document, "before_rollback", job.id)
        for item in items:
            changes.undo_item(db, item, document)
            item.rolled_back_at = now()
        job.rolled_back_at = now()
        db.flush()
        # 回滚恢复的是治理前原文；若还留着补扫标记，补扫会再把低风险改动应用一遍。
        _clear_rescan(db, job.user_id, job.document_id)
        _summary(db, job)
        db.commit()
        return job
    except Exception as exc:
        db.rollback()
        logger.log(logging.WARNING if isinstance(exc, HTTPException) else logging.ERROR,
                   "curation_rollback_failed job_id=%s status=%s error=%s", job_id,
                   getattr(exc, "status_code", 500), type(exc).__name__)
        raise
    finally:
        db.info.pop("curation_suppress", None)


def row_out(row):
    return {column.name: getattr(row, column.name) for column in row.__table__.columns
            if column.name not in {"input_snapshot", "lease_token", "auto_key"}}


def list_rows(db, model, user_id, document_id=None, status=None, limit=20, offset=0):
    if document_id is not None:
        _owned(db, Document, document_id, user_id)
    query = select(model).where(model.user_id == user_id)
    if document_id is not None:
        query = query.where(model.document_id == document_id)
    if status is not None:
        query = query.where(model.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(model.created_at.desc(), model.id.desc()).limit(limit).offset(offset))
    return {"items": [row_out(row) for row in rows], "total": total}
