"""Persistent archive jobs; LLM work runs outside the request session."""

import json
import logging
from copy import deepcopy
from contextlib import contextmanager
from datetime import timedelta
from hashlib import sha256
from threading import Event, Thread
from time import monotonic, perf_counter

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.exc import IntegrityError

from .. import db as database
from ..curation_models import active_chunk
from ..config import get_settings
from ..llm import get_llm
from ..models import (
    ArchiveJob, Chapter, Chunk, Document, KnowledgePoint, KnowledgePointDocument,
    KnowledgePointQuestion, Question, ReviewItem, Subject, new_id, now,
)
from ..schemas import ArchiveJobOut, Nonempty
from . import papers, prompts
from .chunking import chunk_pages
from .documents import clear_chunks
from .knowledge import mastery_of
from .parsing import ParsedPage

CONFLICT = "该学科已有归档任务在进行中"
LEASE_SECONDS = 120
HEARTBEAT_SECONDS = 20
JOB_TIMEOUT_SECONDS = 600
SNAPSHOT_VERSION = 1
HASH_VERSION = "archive-input-v1"
SUMMARY_VERSION = "archive-summary-v1"
BATCH_CHARS = 8000
BATCH_CHUNKS = 8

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


class _Summary(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class _BatchSummary(_Summary):
    points: list[Nonempty] = Field(min_length=1)


class _DocumentSummary(_BatchSummary):
    summary: Nonempty


class _Outline(_BatchSummary):
    chapter: Nonempty


class _SubjectSummary(_Summary):
    overview: Nonempty = Field(max_length=300)
    outline: list[_Outline] = Field(min_length=1)
    exam_focus: list[Nonempty] = Field(min_length=1)
    pitfalls: list[Nonempty] = Field(min_length=1)
    priorities: list[Nonempty] = Field(min_length=1)


class _JobDeleted(Exception):
    """Deletion during execution cancels work without recreating records."""


def _subject(db, user_id, subject_id):
    subject = db.scalar(select(Subject).where(
        Subject.id == subject_id, Subject.user_id == user_id,
    ))
    if subject is None:
        raise HTTPException(404, "未找到指定学科")
    return subject


def _sources(user_id, subject_id):
    return select(Document).where(
        Document.user_id == user_id, Document.subject_id == subject_id,
        Document.status == "ready", Document.source_type != "archive",
    ).order_by(Document.created_at, Document.id)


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
    if db.scalar(select(ArchiveJob.id).where(
        ArchiveJob.user_id == user_id, ArchiveJob.subject_id == subject_id,
        ArchiveJob.status.in_(("queued", "running")),
    )) is not None:
        raise HTTPException(409, CONFLICT)
    baseline = db.scalar(select(ArchiveJob).where(
        ArchiveJob.user_id == user_id, ArchiveJob.subject_id == subject_id,
        ArchiveJob.status == "ready",
    ).order_by(ArchiveJob.created_at.desc(), ArchiveJob.id.desc()).limit(1))
    documents = db.scalars(_sources(user_id, subject_id)).all()
    if not documents and baseline is None:
        raise HTTPException(400, "该学科暂无可用资料")
    sources = {doc.id: {"document_id": doc.id, "title": _normalize(doc.title), "chunks": []}
               for doc in documents}
    chunks = db.execute(select(Chunk.document_id, Chunk.ordinal, Chunk.text).where(active_chunk(), 
        Chunk.user_id == user_id, Chunk.document_id.in_(sources),
    ).order_by(Chunk.ordinal, Chunk.id))
    for document_id, ordinal, content in chunks:
        sources[document_id]["chunks"].append({"ordinal": ordinal, "text": _normalize(content)})
    manifest = []
    for source in sources.values():
        manifest.append({"document_id": source["document_id"], "title": source["title"],
                         "content_hash": _digest({"hash_version": HASH_VERSION,
                                                  "title": source["title"], "chunks": source["chunks"]}),
                         "chunk_count": len(source["chunks"]),
                         "batch_count": sum(1 for _ in _source_batches(source)), "complete": True})
    chunk_count = sum(item["chunk_count"] for item in manifest)
    job = ArchiveJob(user_id=user_id, subject_id=subject_id, max_batches=max_batches,
                     doc_count=len(documents), chunk_count=chunk_count, incremental=incremental,
                     base_job_id=baseline.id if baseline else None)
    context = _context(db, job, documents)
    # Use the same normalized title in hashes, model payloads and rendered source lists.
    context["documents"] = [{"id": source["document_id"], "title": source["title"]}
                            for source in sources.values()]
    versions = _versions()
    context_hash = _digest({"subject_name": subject.name, "context": context,
                            "subject_version": versions["subject_version"]})
    previous = deepcopy(baseline.result) if baseline else None
    valid = _cache_valid(previous, versions)
    old_manifest = _historical_manifest(previous)
    old_ids = set(old_manifest)
    old_hashes = {key: value.get("content_hash") for key, value in old_manifest.items()} if valid else {}
    unchanged = {item["document_id"] for item in manifest
                 if old_hashes.get(item["document_id"]) == item["content_hash"]}
    job.changed = len(documents) - len(unchanged)
    job.unchanged = len(unchanged)
    job.removed = len(old_ids - sources.keys())
    job.mode = "incremental" if incremental and valid else "full"
    if incremental and not valid:
        job.fallback_reason = "cache_invalid" if baseline else "no_baseline"
    frozen = {"snapshot_schema_version": SNAPSHOT_VERSION, **versions,
              "hash_version": HASH_VERSION, "subject_name": subject.name, "context": context,
              "sources": list(sources.values()), "source_manifest": manifest,
              "context_hash": context_hash, "unchanged_ids": sorted(unchanged),
              "baseline_result": previous if valid and incremental else None}
    job.input_snapshot = {"data": frozen, "checksum": _digest(frozen)}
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
        if db.scalar(select(ArchiveJob.id).where(
            ArchiveJob.user_id == user_id, ArchiveJob.subject_id == subject_id,
            ArchiveJob.status.in_(("queued", "running")),
        )) is not None:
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


def _normalize(value):
    return value.replace("\r\n", "\n").replace("\r", "\n")


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")).hexdigest()


def _versions():
    settings = get_settings()
    model = {"model": settings.deepseek_model, "base_url": settings.deepseek_base_url}
    return {
        "summary_version": SUMMARY_VERSION,
        "summary_signature": _digest({"version": SUMMARY_VERSION, "model": model,
                                      "prompts": [prompts.ARCHIVE_BATCH, prompts.ARCHIVE_DOC],
                                      "schemas": [_BatchSummary.model_json_schema(),
                                                  _DocumentSummary.model_json_schema()],
                                      "batch_chars": BATCH_CHARS, "batch_chunks": BATCH_CHUNKS}),
        "subject_version": _digest({"model": model, "prompt": prompts.ARCHIVE_SUBJECT,
                                    "schema": _SubjectSummary.model_json_schema()}),
    }


def _source_batches(source):
    # Legacy/imported chunks may exceed the normal chunker's size limit.
    batch, length = [], 0
    for chunk in source["chunks"]:
        for offset in range(0, len(chunk["text"]), BATCH_CHARS):
            content = chunk["text"][offset:offset + BATCH_CHARS]
            if batch and (len(batch) == BATCH_CHUNKS or length + len(content) > BATCH_CHARS):
                yield {"document_id": source["document_id"], "title": source["title"], "chunks": batch}
                batch, length = [], 0
            batch.append({"ordinal": chunk["ordinal"], "text": content})
            length += len(content)
    if batch:
        yield {"document_id": source["document_id"], "title": source["title"], "chunks": batch}


def _historical_manifest(result):
    """Recover only a verifiable ID set, independently of summary compatibility."""
    if not isinstance(result, dict):
        return {}
    manifest = result.get("source_manifest")
    if manifest is None:
        documents = result.get("documents")
        if not isinstance(documents, list):
            return {}
        manifest = [{"document_id": doc.get("id")} for doc in documents
                    if isinstance(doc, dict)]
    if not isinstance(manifest, list):
        return {}
    if any(not isinstance(item, dict) or not isinstance(item.get("document_id"), str)
           or not item["document_id"] for item in manifest):
        return {}
    indexed = {item["document_id"]: item for item in manifest}
    return indexed if len(indexed) == len(manifest) else {}


def _cache_valid(result, versions):
    try:
        if (not isinstance(result, dict) or result.get("snapshot_schema_version") != SNAPSHOT_VERSION
                or result.get("hash_version") != HASH_VERSION
                or result.get("summary_version") != versions["summary_version"]
                or result.get("summary_signature") != versions["summary_signature"]
                or result.get("truncated") is not False or not result.get("markdown")):
            return False
        if result.get("snapshot_checksum") != _digest({key: value for key, value in result.items()
                                                       if key != "snapshot_checksum"}):
            return False
        manifest = _historical_manifest(result)
        if len(manifest) != len(result["source_manifest"]):
            return False
        summaries = result["document_summaries"]
        if len(summaries) != len(manifest) or {item["document_id"] for item in summaries} != set(manifest):
            return False
        if result["documents"] != [{"id": item["document_id"], "title": item["title"]}
                                   for item in result["source_manifest"]]:
            return False
        for item in manifest.values():
            digest = item["content_hash"]
            if (item["complete"] is not True or len(digest) != 64
                    or any(char not in "0123456789abcdef" for char in digest)
                    or item["chunk_count"] < 1 or item["batch_count"] < 1):
                return False
        for summary in summaries:
            item = manifest[summary["document_id"]]
            _DocumentSummary.model_validate(summary)
            if (summary["complete"] is not True or summary["content_hash"] != item["content_hash"]
                    or summary["title"] != item["title"]):
                return False
        counts = dict.fromkeys(manifest, 0)
        for batch in result["batches"]:
            _BatchSummary.model_validate(batch)
            counts[batch["document_id"]] += 1
        if any(counts[key] != item["batch_count"] for key, item in manifest.items()):
            return False
        if len(result["context_hash"]) != 64:
            return False
        if manifest:
            _SubjectSummary.model_validate(result)
        else:
            if any(result[key] for key in ("outline", "exam_focus", "pitfalls", "priorities")):
                return False
        return True
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def _context(db, job, documents):
    """Use existing KP links to infer chapters; do not create or modify knowledge."""
    chapters = dict(db.execute(select(Chapter.id, Chapter.name).where(
        Chapter.user_id == job.user_id, Chapter.subject_id == job.subject_id,
    ).order_by(Chapter.order_index, Chapter.created_at, Chapter.id)).all())
    points = db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.user_id == job.user_id, KnowledgePoint.subject_id == job.subject_id,
    ).order_by(KnowledgePoint.importance.desc(), KnowledgePoint.name, KnowledgePoint.id)).all()
    point_ids = [kp.id for kp in points]
    point_chapters = {identifier: set() for identifier in point_ids}
    for link, model, field in (
        (KnowledgePointDocument, Document, "document_id"),
        (KnowledgePointQuestion, Question, "question_id"),
    ):
        rows = db.execute(select(link.knowledge_point_id, model.chapter_id).join(
            model, model.id == getattr(link, field),
        ).where(link.knowledge_point_id.in_(point_ids), model.user_id == job.user_id))
        for identifier, chapter_id in rows:
            if chapter_id in chapters:
                point_chapters[identifier].add(chapter_id)
    knowledge = [dict(
        name=kp.name, importance=kp.importance, mastery=mastery_of(kp), wrong_count=kp.wrong_count,  # Legacy display only.
        chapters=[name for identifier, name in chapters.items() if identifier in point_chapters[kp.id]],
    ) for kp in points]
    subject_docs = select(Document.id).where(
        Document.user_id == job.user_id, Document.subject_id == job.subject_id,
        Document.source_type != "archive",
    )
    linked_questions = select(KnowledgePointQuestion.question_id).where(
        KnowledgePointQuestion.knowledge_point_id.in_(point_ids),
    )
    questions = select(Question.id).where(Question.user_id == job.user_id, or_(
        Question.source_document_id.in_(subject_docs), Question.chapter_id.in_(chapters),
        Question.id.in_(linked_questions),
    ))
    return dict(
        chapters=[{"id": identifier, "name": name} for identifier, name in chapters.items()],
        knowledge_points=knowledge,
        documents=[{"id": doc.id, "title": doc.title} for doc in documents],
        stats={"doc_count": job.doc_count, "chunk_count": job.chunk_count,
               "question_count": db.scalar(select(func.count()).select_from(questions.subquery())),
               "wrong_count": db.scalar(select(func.count()).select_from(ReviewItem).where(
                   ReviewItem.user_id == job.user_id, ReviewItem.question_id.in_(questions),
                   ReviewItem.wrong_count > 0,
               ))},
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
    for attempt in range(2 if retry else 1):
        try:
            content = papers.bounded_call(lambda: llm.chat([
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ], json_mode=True, max_tokens=4000), deadline - monotonic())
            return schema.model_validate_json(content).model_dump()
        except HTTPException as exc:
            detail = {503: "归档模型执行资源繁忙，请稍后重新归档", 504: "归档处理超时，请重新归档"}
            raise HTTPException(exc.status_code, detail.get(exc.status_code, exc.detail)) from exc
        except Exception:
            if not retry or attempt == 1:
                raise


def _inline(value):
    return " ".join(str(value).splitlines()).strip()


def render_markdown(subject_name, result):
    lines = [f"# {_inline(subject_name)} · 学科归档", "", "## 一、课程总览", "",
             _inline(result["overview"]), "", "## 二、知识大纲", ""]
    for chapter in result["outline"]:
        lines.extend([f"### {_inline(chapter['chapter'])}", ""])
        lines.extend(f"- {_inline(point)}" for point in chapter["points"])
        lines.append("")
    lines.extend(["## 三、核心知识点", ""])
    if result["knowledge_points"]:
        lines.extend(["| 知识点 | 重要度 | 掌握度 | 所属章节 |", "| --- | --- | --- | --- |"])
        for kp in result["knowledge_points"]:
            cells = [kp["name"], kp["importance"], f"{kp['mastery']:g}%", "、".join(kp["chapters"]) or "未分章节"]
            lines.append("| " + " | ".join(_inline(cell).replace("\\", "\\\\").replace("|", "\\|")
                                           for cell in cells) + " |")
    else:
        lines.append("暂无知识点，建议先生成资料摘要")
    lines.extend(["", "## 四、考点分布与易错点", "", "### 高频考点", ""])
    lines.extend(f"- {_inline(point)}" for point in result["exam_focus"])
    lines.extend(["", "### 常见错误", ""])
    lines.extend(f"- {_inline(point)}" for point in result["pitfalls"])
    lines.extend(["", "## 五、复习优先级建议", ""])
    lines.extend(f"{index}. {_inline(point)}" for index, point in enumerate(result["priorities"], 1))
    stats = result["stats"]
    lines.extend(["", "## 六、资料与进度", "",
                  f"资料：{stats['doc_count']} 份；片段：{stats['chunk_count']} 个；"
                  f"题量：{stats['question_count']}；错题数：{stats['wrong_count']}。", ""])
    covered = {batch["document_id"] for batch in result["batches"]}
    for doc in result["documents"]:
        note = "已归档" if doc["id"] in covered else "未纳入摘要"
        lines.append(f"- {_inline(doc['title'])}（{note}）")
    lines.extend(["", f"归档进度：已完成 {len(result['batches'])} 批资料摘要。"])
    if result["truncated"]:
        lines.extend(["", f"> 资料批次超过上限，仅归档前 {len(result['batches'])} 批，其余资料未纳入本次摘要。"])
    return "\n".join(lines) + "\n"


def _write_document(db, job, subject_name, result, markdown):
    # Flush/index within the final job transaction: failure leaves no partial document or FTS rows.
    document = Document(
        user_id=job.user_id, subject_id=job.subject_id, title=f"{subject_name} 学科归档",
        source_type="archive", tags=["归档"], status="ready", summary_status="ready",
        summary=result["overview"], char_count=len(markdown),
    )
    db.add(document)
    db.flush()
    for piece in chunk_pages([ParsedPage(markdown, "归档正文")]):
        chunk = Chunk(id=new_id(), user_id=job.user_id, document_id=document.id,
                      ordinal=piece.ordinal, text=piece.text, heading=piece.heading, locator=piece.locator)
        db.add(chunk)
        db.execute(text(
            "INSERT INTO chunk_fts(text, heading, locator, chunk_id, document_id) "
            "VALUES (:text, :heading, :locator, :chunk_id, :document_id)"
        ), {"text": chunk.text, "heading": chunk.heading, "locator": chunk.locator,
            "chunk_id": chunk.id, "document_id": document.id})
    db.flush()
    return document


def run_job(job_id: str) -> None:
    token = new_id()
    with _keep_alive(job_id, token):
        _run_job(job_id, token)


class _BatchLimit(ValueError):
    pass


def _read_snapshot(snapshot):
    try:
        frozen = snapshot["data"]
        if snapshot["checksum"] != _digest(frozen):
            raise ValueError("checksum")
        if (frozen["snapshot_schema_version"] != SNAPSHOT_VERSION
                or frozen["hash_version"] != HASH_VERSION
                or any(frozen[key] != value for key, value in _versions().items())):
            raise ValueError("version")
        return deepcopy(frozen)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("归档输入快照损坏或版本不兼容，请重新归档") from exc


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
    old_summaries = {item["document_id"]: item for item in baseline["document_summaries"]} if baseline else {}
    old_batches = {}
    if baseline:
        for batch in baseline["batches"]:
            old_batches.setdefault(batch["document_id"], []).append(batch)
    manifest = {item["document_id"]: item for item in frozen["source_manifest"]}
    llm = None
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
            for batch in _source_batches(source):
                _checkpoint(db, job.id, progress, "② 分段摘要", result)
                if llm is None:
                    llm = get_llm()
                points = _call(llm, prompts.ARCHIVE_BATCH, batch, _BatchSummary, retry=True,
                               deadline=db.info["archive_deadline"])
                saved = {"document_id": identifier, **points}
                batches.append(saved)
                result["batches"].append(saved)
                _checkpoint(db, job.id, progress, "② 分段摘要", result)
            _checkpoint(db, job.id, progress, "③ 文档归纳", result)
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
    with database.SessionLocal() as db:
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
            frozen = _read_snapshot(job.input_snapshot)
            subject_name = frozen["subject_name"]
            result = {**deepcopy(frozen["context"]), "truncated": False,
                      "snapshot_schema_version": SNAPSHOT_VERSION, "hash_version": HASH_VERSION,
                      "summary_version": frozen["summary_version"],
                      "summary_signature": frozen["summary_signature"],
                      "source_manifest": deepcopy(frozen["source_manifest"]),
                      "context_hash": frozen["context_hash"], "batches": [], "document_summaries": []}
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
    if job.status != "ready":
        return False
    manifest = _historical_manifest(job.result)
    if not isinstance(job.result, dict) or "source_manifest" not in job.result:
        return True
    sources = db.scalars(_sources(job.user_id, job.subject_id)).all()
    if set(manifest) != {source.id for source in sources}:
        return True
    for source in sources:
        chunks = [{"ordinal": ordinal, "text": _normalize(content)} for ordinal, content in db.execute(
            select(Chunk.ordinal, Chunk.text).where(active_chunk(), Chunk.document_id == source.id, Chunk.user_id == job.user_id)
            .order_by(Chunk.ordinal, Chunk.id))]
        digest = _digest({"hash_version": HASH_VERSION, "title": _normalize(source.title), "chunks": chunks})
        if manifest[source.id].get("content_hash") != digest:
            return True
    return False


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
