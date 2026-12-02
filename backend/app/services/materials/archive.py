"""Persistent archive jobs; LLM work runs outside the request session."""

import logging
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256 as sha256
from threading import BoundedSemaphore, Event, Thread
from time import monotonic, perf_counter

from fastapi import HTTPException
from pydantic import BaseModel as BaseModel, ConfigDict as ConfigDict, Field as Field
from sqlalchemy import or_, select, text, update
from sqlalchemy.exc import IntegrityError

from ... import db as database
from ...config import get_settings as get_settings
from ...llm import get_fast_llm, get_llm
from ...models import ArchiveJob, Document, new_id, now
from ...schemas import ArchiveJobOut, Nonempty as Nonempty
from . import papers
from ..platform import prompts
from .archive_helpers import (
    BATCH_CHARS as BATCH_CHARS,
    BATCH_CHUNKS as BATCH_CHUNKS,
    HASH_VERSION,
    SNAPSHOT_VERSION,
    SUMMARY_VERSION as SUMMARY_VERSION,
    _BatchSummary,
    _DocumentSummary,
    _Outline as _Outline,
    _SubjectSummary,
    _Summary as _Summary,
    _cache_valid,
    _cached_summaries,
    _context,
    _digest,
    _has_active_job,
    _historical_manifest,
    _index_archive,
    _initial_result,
    _inline,
    _normalize,
    _ordered_summaries,
    _prepare_job,
    _read_snapshot,
    _render_markdown,
    _request_summary,
    _source_batches,
    _sources,
    _sources_changed,
    _subject,
    _versions,
)
from ..platform.auth_context import bind_user_context
from .documents import clear_chunks, index_document, prepare_index

CONFLICT = "该学科已有归档任务在进行中"
LEASE_SECONDS = 120
HEARTBEAT_SECONDS = 20
JOB_TIMEOUT_SECONDS = 600
_original_get_llm = get_llm

def _expire_jobs(db, *conditions):
    # Test expiry in the UPDATE itself so a renewed lease cannot be reclaimed.
    return db.execute(update(ArchiveJob).where(
        ArchiveJob.status == "running",
        or_(ArchiveJob.lease_expires_at.is_(None), ArchiveJob.lease_expires_at <= now()),
        *conditions,
    ).values(status="failed", stage="任务中断", error="归档任务租约已过期，请重新归档",
             lease_token=None, lease_expires_at=None, input_snapshot=None, updated_at=now()))


def recover_jobs():
    with database.SessionLocal() as db:
        _expire_jobs(db)
        queued = list(db.scalars(select(ArchiveJob.id).where(ArchiveJob.status == "queued")))
        db.commit()
        return queued


def _lease_owner(job_id, token):
    return (ArchiveJob.id == job_id, ArchiveJob.status == "running",
            ArchiveJob.lease_token == token, ArchiveJob.lease_expires_at > now())


def heartbeat(job_id, token):
    with database.SessionLocal() as db:
        timestamp = now()
        changed = db.execute(update(ArchiveJob).where(*_lease_owner(job_id, token)).values(
            heartbeat_at=timestamp, lease_expires_at=timestamp + timedelta(seconds=LEASE_SECONDS),
        ))
        db.commit()
        return changed.rowcount == 1


@contextmanager
def _keep_alive(job_id, token):
    stopped = Event()

    def renew():
        while not stopped.wait(HEARTBEAT_SECONDS):
            try:
                if not heartbeat(job_id, token):
                    return
            except Exception:
                logging.getLogger(__name__).warning("归档心跳更新失败", exc_info=True)

    worker = Thread(target=renew, name="archive-heartbeat", daemon=True)
    worker.start()
    try:
        yield
    finally:
        stopped.set()
        worker.join()


class _JobDeleted(Exception):
    """Deletion during execution cancels work without recreating records."""


def create_job(db, user_id, subject_id, max_batches=40, *, incremental=True) -> ArchiveJob:
    started = perf_counter()
    if not 1 <= max_batches <= 120:
        raise HTTPException(422, "max_batches 必须在 1–120 之间")
    # The short SQLite write transaction freezes all reads and serializes creation,
    # including noop requests. Model calls always happen after this transaction.
    db.commit()
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
    subject = _subject(db, user_id, subject_id)
    _expire_jobs(db, ArchiveJob.user_id == user_id, ArchiveJob.subject_id == subject_id)
    if _has_active_job(db, user_id, subject_id):
        raise HTTPException(409, CONFLICT)
    baseline = db.scalar(select(ArchiveJob).where(
        ArchiveJob.user_id == user_id, ArchiveJob.subject_id == subject_id,
        ArchiveJob.status == "ready",
    ).order_by(ArchiveJob.created_at.desc(), ArchiveJob.id.desc()).limit(1))
    documents = db.scalars(_sources(user_id, subject_id)).all()
    if not documents and baseline is None:
        raise HTTPException(400, "该学科暂无可用资料")
    job, previous, valid, context_hash = _prepare_job(
        db, user_id, subject, documents, baseline, max_batches, incremental,
        context_for=_context, normalize=_normalize, source_batches=_source_batches,
        versions_for=_versions, digest=_digest, cache_valid=_cache_valid,
        historical_manifest=_historical_manifest, snapshot_version=SNAPSHOT_VERSION, hash_version=HASH_VERSION,
    )
    db.add(job)
    try:
        db.flush()  # Apply the active-job unique constraint before marking a noop ready.
        if incremental and valid and job.changed == job.removed == 0 and previous["context_hash"] == context_hash:
            job.mode = "noop"
            job.status, job.progress, job.stage = "ready", 100, "归档无变更"
            job.result = previous
            job.archive_version_id = baseline.archive_version_id or baseline.id
            job.input_snapshot = None
            job.elapsed_ms = round((perf_counter() - started) * 1000)
        db.commit()
    except IntegrityError:
        db.rollback()
        if _has_active_job(db, user_id, subject_id):
            raise HTTPException(409, CONFLICT) from None
        raise
    return job


def job_out(db, job):
    if job.status == "running":
        _expire_jobs(db, ArchiveJob.id == job.id)
        db.commit()
        db.refresh(job)
    stale = is_stale(db, job)
    return ArchiveJobOut(
        **{key: getattr(job, key) for key in ArchiveJobOut.model_fields
           if key not in {"subject_name", "stale", "warnings"}},
        subject_name=_subject(db, job.user_id, job.subject_id).name,
        stale=stale, warnings=[STALE_WARNING] if stale else [],
    )


def _checkpoint(db, job_id, progress, stage, result):
    if monotonic() >= db.info.get("archive_deadline", float("inf")):
        raise HTTPException(504, "归档处理超时，请重新归档")
    timestamp = now()
    changed = db.execute(update(ArchiveJob).where(
        *_lease_owner(job_id, db.info["archive_lease_token"]),
    ).values(progress=progress, stage=stage, result=result, updated_at=timestamp,
             heartbeat_at=timestamp, lease_expires_at=timestamp + timedelta(seconds=LEASE_SECONDS)))
    if changed.rowcount != 1:
        raise _JobDeleted()
    # Release the DB transaction before each potentially slow LLM call.
    db.commit()


def _call(llm, prompt, payload, schema, *, retry=False, deadline):
    return _request_summary(llm, prompt, payload, schema, retry=retry, deadline=deadline,
                            bounded_call=papers.bounded_call, clock=monotonic)


def render_markdown(subject_name, result):
    return _render_markdown(subject_name, result, inline=_inline)


def _write_document(db, job, subject_name, result, markdown):
    return _index_archive(db, job, subject_name, result, markdown, prepare=prepare_index, index=index_document)


def run_job(job_id: str) -> None:
    token = new_id()
    with _keep_alive(job_id, token):
        _run_job(job_id, token)


class _BatchLimit(ValueError):
    pass


_BATCH_SLOTS = BoundedSemaphore(3)


def _batch_summaries(source, llm, deadline):
    return _ordered_summaries(
        tuple(_source_batches(source)), llm, deadline, slots=_BATCH_SLOTS,
        summarize=_call, prompt=prompts.ARCHIVE_BATCH, schema=_BatchSummary, clock=monotonic,
    )


def _summarize(db, job, frozen, result, completed, *, reuse):
    sources = frozen["sources"]
    unchanged = set(frozen["unchanged_ids"]) if reuse else set()
    required = sum(item["batch_count"] for item in frozen["source_manifest"]
                   if item["document_id"] not in unchanged)
    if required > job.max_batches:
        raise _BatchLimit("资料批次超过上限，请提高 max_batches 上限或减少资料")
    if any(item["batch_count"] == 0 for item in frozen["source_manifest"]):
        raise ValueError("该学科暂无可用资料片段")
    result["batches"], result["document_summaries"] = [], []
    if not sources:
        result.update(overview="暂无可用资料", outline=[], exam_focus=[], pitfalls=[], priorities=[])
        return
    baseline = frozen["baseline_result"] if reuse else None
    old_summaries, old_batches = _cached_summaries(baseline)
    manifest = {item["document_id"]: item for item in frozen["source_manifest"]}
    llm = fast_llm = None
    for index, source in enumerate(sources):
        identifier = source["document_id"]
        progress = max(job.progress, 10 + 60 * index // len(sources))
        if identifier in completed:
            summary, batches = completed[identifier]
            result["batches"].extend(deepcopy(batches))
        elif identifier in unchanged:
            summary = deepcopy(old_summaries[identifier])
            result["batches"].extend(deepcopy(old_batches[identifier]))
        else:
            # Only fully reduced documents enter completed. Failed documents are retried
            # on fallback, and previously successful documents contribute exactly once.
            batches = []
            _checkpoint(db, job.id, progress, "② 分段摘要", result)
            if fast_llm is None:
                if get_llm is _original_get_llm:
                    fast_llm = get_fast_llm()
                else:
                    llm = fast_llm = get_llm()
            with _batch_summaries(source, fast_llm, db.info["archive_deadline"]) as summaries:
                for points in summaries:
                    saved = {"document_id": identifier, **points}
                    batches.append(saved)
                    result["batches"].append(saved)
                    _checkpoint(db, job.id, progress, "② 分段摘要", result)
            _checkpoint(db, job.id, progress, "③ 文档归纳", result)
            if llm is None:
                llm = get_llm()
            summary = _call(llm, prompts.ARCHIVE_DOC,
                            {"document_id": identifier, "title": source["title"],
                             "batches": [batch["points"] for batch in batches]}, _DocumentSummary,
                            deadline=db.info["archive_deadline"])
            summary.update(document_id=identifier, title=source["title"],
                           content_hash=manifest[identifier]["content_hash"], complete=True)
            completed[identifier] = (deepcopy(summary), deepcopy(batches))
        result["document_summaries"].append(summary)
        _checkpoint(db, job.id, max(job.progress, 10 + 60 * (index + 1) // len(sources)),
                    "③ 文档归纳", result)
    _checkpoint(db, job.id, max(job.progress, 85), "④ 学科归纳", result)
    if llm is None:
        llm = get_llm()
    result.update(_call(llm, prompts.ARCHIVE_SUBJECT, {
        "subject_name": frozen["subject_name"], "documents": result["document_summaries"],
        "chapters": result["chapters"],
        "knowledge_points": result["knowledge_points"], "stats": result["stats"], "truncated": False,
    }, _SubjectSummary, deadline=db.info["archive_deadline"]))


def _run_job(job_id: str, token: str) -> None:
    started = perf_counter()
    with database.SessionLocal() as db, ExitStack() as context:
        db.info["archive_lease_token"] = token
        db.info["archive_deadline"] = monotonic() + JOB_TIMEOUT_SECONDS
        try:
            # Atomic claim also makes an accidental second invocation harmless.
            claimed = db.execute(update(ArchiveJob).where(
                ArchiveJob.id == job_id, ArchiveJob.status == "queued",
            ).values(status="running", progress=5, stage="① 准备资料", updated_at=now(),
                     lease_token=token, heartbeat_at=now(),
                     lease_expires_at=now() + timedelta(seconds=LEASE_SECONDS)))
            db.commit()
            if claimed.rowcount != 1:
                return
            job = db.get(ArchiveJob, job_id)
            if job is None:
                return
            context.enter_context(bind_user_context(job.user_id))
            frozen = _read_snapshot(job.input_snapshot)
            subject_name = frozen["subject_name"]
            result = _initial_result(frozen, snapshot_version=SNAPSHOT_VERSION, hash_version=HASH_VERSION)
            _checkpoint(db, job_id, 10, "② 准备摘要", result)
            completed = {}
            try:
                _summarize(db, job, frozen, result, completed, reuse=job.mode == "incremental")
            except (_JobDeleted, _BatchLimit, HTTPException):
                raise
            except Exception:
                if job.mode != "incremental":
                    raise
                # Ownership is checked before changing modes or performing any fallback work.
                job.mode, job.fallback_reason = "full", "incremental_failed"
                _checkpoint(db, job_id, job.progress, "增量失败，回退全量", result)
                _summarize(db, job, frozen, result, completed, reuse=False)
            _checkpoint(db, job_id, 95, "⑤ 渲染归档", result)
            markdown = render_markdown(subject_name, result)
            result["markdown"] = markdown
            result["snapshot_checksum"] = _digest(result)
            document = _write_document(db, job, subject_name, result, markdown)
            if monotonic() >= db.info["archive_deadline"]:
                raise HTTPException(504, "归档处理超时，请重新归档")
            changed = db.execute(update(ArchiveJob).where(
                *_lease_owner(job_id, token),
            ).values(status="ready", progress=100, stage="归档完成", document_id=document.id,
                     result=result, input_snapshot=None, archive_version_id=job_id,
                     elapsed_ms=round((perf_counter() - started) * 1000), updated_at=now(),
                     lease_token=None, lease_expires_at=None))
            if changed.rowcount != 1:
                raise _JobDeleted()
            db.commit()
        except _JobDeleted:
            db.rollback()
            _expire_jobs(db, ArchiveJob.id == job_id, ArchiveJob.lease_token == token)
            db.commit()
        except Exception as exc:
            db.rollback()
            db.execute(update(ArchiveJob).where(
                *_lease_owner(job_id, token),
            ).values(status="failed", stage="归档失败",
                     error=(str(exc.detail) if isinstance(exc, HTTPException) else str(exc) or type(exc).__name__)[:500],
                     input_snapshot=None,
                     elapsed_ms=round((perf_counter() - started) * 1000), updated_at=now(),
                     lease_token=None, lease_expires_at=None))
            _expire_jobs(db, ArchiveJob.id == job_id, ArchiveJob.lease_token == token)
            db.commit()


STALE_WARNING = "stale：来源资料已变更或历史版本无法核验，旧归档摘要已失效，请重新归档。"


def is_stale(db, job):
    return _sources_changed(db, job, sources_for=_sources, historical_manifest=_historical_manifest,
                            normalize=_normalize, digest=_digest, hash_version=HASH_VERSION)


def markdown_of(db, job):
    if job.status != "ready":
        raise HTTPException(409, "归档尚未完成")
    if not job.result or not job.result.get("markdown"):
        raise HTTPException(404, "归档正文不存在")
    warning = f"> {STALE_WARNING}\n\n" if is_stale(db, job) else ""
    return warning + job.result["markdown"]


def delete_job(db, job):
    if job.document_id:
        document = db.get(Document, job.document_id)
        if document and document.user_id == job.user_id and document.source_type == "archive":
            clear_chunks(db, document.id)
            db.delete(document)
    db.delete(job)
    db.commit()
