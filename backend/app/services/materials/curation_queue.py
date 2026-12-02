"""资域：ready事务内入队、提交后调度；执行器由应用lifespan拥有。"""
import logging
import asyncio
from concurrent.futures import wait
from threading import Lock

from fastapi import HTTPException
from sqlalchemy import event, inspect, select
from sqlalchemy.orm import Session

from ...models.curation_models import CurationJob
from ...models import Chunk, Document
from ..platform.auth_context import bind_user_context

logger = logging.getLogger(__name__)

_scheduler = None
_futures = set()
_lock = Lock()


def set_scheduler(scheduler):
    global _scheduler
    _scheduler = scheduler


def _run_job(job_id):
    from ...db import SessionLocal
    from .curation import run_job

    with SessionLocal() as db:
        user_id = db.scalar(select(CurationJob.user_id).where(CurationJob.id == job_id))
    if user_id is not None:
        with bind_user_context(user_id):
            run_job(job_id)


def submit_job(job_id):
    if _scheduler is None:
        logger.warning("curation_scheduler_unavailable job_id=%s job_stays_queued", job_id)
        return
    future = _scheduler(_run_job, job_id)
    with _lock:
        _futures.add(future)
    future.add_done_callback(_finished)


def _finished(future):
    with _lock:
        _futures.discard(future)
    if not future.cancelled() and future.exception():
        logging.getLogger(__name__).error("治理后台调度失败", exc_info=future.exception())


def drain_tasks(timeout=30):
    """Deterministic test/maintenance join; persisted jobs remain authoritative."""
    with _lock:
        pending = list(_futures)
    if pending:
        _, unfinished = wait(pending, timeout=timeout)
        if unfinished:
            raise TimeoutError("治理任务未在等待时间内完成")


async def recovery_loop():
    """Reclaim leases that were still live at startup, without unmanaged threads."""
    from .curation import follow_up_rescans, recover_jobs
    while True:
        await asyncio.sleep(10)
        for identifier in await asyncio.to_thread(recover_jobs):
            submit_job(identifier)
        # 补扫标记可能由已结束的任务留下（例如租约被接管）；巡查兜底入队。
        await asyncio.to_thread(follow_up_rescans)


@event.listens_for(Session, "before_flush")
def _observe_ready(db, flush_context, instances):
    if db.info.get("curation_suppress"):
        return
    pending = db.info.setdefault("curation_ready", set())
    for row in db.new | db.dirty:
        if isinstance(row, Document) and row.status == "ready":
            state = inspect(row)
            if row in db.new or state.attrs.status.history.has_changes():
                pending.add(row.id)
        elif isinstance(row, Chunk) and row in db.new:
            pending.add(row.document_id)


@event.listens_for(Session, "before_commit")
def _enqueue_ready(db):
    if db.in_nested_transaction() or db.info.get("curation_suppress") or db.info.get("curation_enqueuing"):
        return
    db.flush()
    identifiers = db.info.pop("curation_ready", set())
    if not identifiers:
        return
    from .curation import create_job, request_rescan
    db.info["curation_enqueuing"] = True
    try:
        for identifier in identifiers:
            document = db.scalar(select(Document).where(Document.id == identifier))
            if document is None or document.status != "ready":
                continue
            try:
                job = create_job(db, document.user_id, document.id, commit=False)
            except HTTPException as exc:
                # Automatic enqueue must never fail the user's own writer transaction.
                # A running job froze the old content, so remember that this write still
                # needs a scan and let the job settle first.
                if exc.status_code != 409:
                    raise
                request_rescan(db, document)
                logger.warning("资料治理任务进行中，本次写入已登记为任务结束后的补扫：%s", identifier)
                continue
            if job.status == "queued":
                db.info.setdefault("curation_submit", set()).add(job.id)
    finally:
        db.info.pop("curation_enqueuing", None)


@event.listens_for(Session, "after_commit")
def _dispatch(db):
    if db.in_nested_transaction():
        return
    for identifier in db.info.pop("curation_submit", set()):
        submit_job(identifier)


@event.listens_for(Session, "after_rollback")
def _discard(db):
    if db.in_nested_transaction():
        return
    db.info.pop("curation_ready", None)
    db.info.pop("curation_submit", None)
