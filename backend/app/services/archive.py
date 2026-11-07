"""Persistent archive jobs; LLM work runs outside the request session."""

import json
import logging
from contextlib import contextmanager
from datetime import timedelta
from itertools import islice
from threading import Event, Thread
from time import perf_counter

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.exc import IntegrityError

from .. import db as database
from ..llm import get_llm
from ..models import (
    ArchiveJob, Chapter, Chunk, Document, KnowledgePoint, KnowledgePointDocument,
    KnowledgePointQuestion, Question, ReviewItem, Subject, new_id, now,
)
from ..schemas import ArchiveJobOut, Nonempty
from . import prompts
from .chunking import chunk_pages
from .documents import clear_chunks
from .knowledge import mastery_of
from .parsing import ParsedPage

CONFLICT = "该学科已有归档任务在进行中"
LEASE_SECONDS = 120
HEARTBEAT_SECONDS = 20


def recover_jobs():
    with database.SessionLocal() as db:
        db.execute(update(ArchiveJob).where(
            ArchiveJob.status == "running",
            or_(ArchiveJob.lease_expires_at.is_(None), ArchiveJob.lease_expires_at <= now()),
        ).values(status="failed", stage="任务中断", error="归档任务租约已过期，请重新归档",
                 lease_token=None, lease_expires_at=None, updated_at=now()))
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


def create_job(db, user_id, subject_id, max_batches=40) -> ArchiveJob:
    _subject(db, user_id, subject_id)
    if not 1 <= max_batches <= 120:
        raise HTTPException(422, "max_batches 必须在 1–120 之间")
    if db.scalar(select(ArchiveJob.id).where(
        ArchiveJob.user_id == user_id, ArchiveJob.subject_id == subject_id,
        ArchiveJob.status.in_(("queued", "running")),
    )) is not None:
        raise HTTPException(409, CONFLICT)
    sources = _sources(user_id, subject_id).subquery()
    doc_count = db.scalar(select(func.count()).select_from(sources))
    if not doc_count:
        raise HTTPException(400, "该学科暂无可用资料")
    chunk_count = db.scalar(select(func.count()).select_from(Chunk).where(
        Chunk.user_id == user_id, Chunk.document_id.in_(select(sources.c.id)),
    ))
    job = ArchiveJob(user_id=user_id, subject_id=subject_id, max_batches=max_batches,
                     doc_count=doc_count, chunk_count=chunk_count)
    db.add(job)
    try:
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
    return ArchiveJobOut(
        **{key: getattr(job, key) for key in ArchiveJobOut.model_fields if key != "subject_name"},
        subject_name=_subject(db, job.user_id, job.subject_id).name,
    )


def _batches(db, job, documents):
    # Batches never cross document boundaries, so document reduction retains provenance.
    for document in documents:
        batch, length = [], 0
        chunks = db.scalars(select(Chunk).where(
            Chunk.document_id == document.id, Chunk.user_id == job.user_id,
        ).order_by(Chunk.ordinal, Chunk.id))
        for chunk in chunks:
            # Legacy/imported chunks may exceed the normal chunker's size limit.
            for offset in range(0, len(chunk.text), 8000):
                content = chunk.text[offset:offset + 8000]
                if batch and (len(batch) == 8 or length + len(content) > 8000):
                    yield {"document_id": document.id, "title": document.title, "chunks": batch}
                    batch, length = [], 0
                batch.append({"ordinal": chunk.ordinal, "text": content})
                length += len(content)
        if batch:
            yield {"document_id": document.id, "title": document.title, "chunks": batch}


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
        name=kp.name, importance=kp.importance, mastery=mastery_of(kp), wrong_count=kp.wrong_count,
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
    timestamp = now()
    changed = db.execute(update(ArchiveJob).where(
        *_lease_owner(job_id, db.info["archive_lease_token"]),
    ).values(progress=progress, stage=stage, result=result, updated_at=timestamp,
             heartbeat_at=timestamp, lease_expires_at=timestamp + timedelta(seconds=LEASE_SECONDS)))
    if changed.rowcount != 1:
        raise _JobDeleted()
    # Release the DB transaction before each potentially slow LLM call.
    db.commit()


def _call(llm, prompt, payload, schema, *, retry=False):
    for attempt in range(2 if retry else 1):
        try:
            content = llm.chat([
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ], json_mode=True, max_tokens=4000)
            return schema.model_validate_json(content).model_dump()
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


def _run_job(job_id: str, token: str) -> None:
    started = perf_counter()
    with database.SessionLocal() as db:
        db.info["archive_lease_token"] = token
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
            subject_name = _subject(db, job.user_id, job.subject_id).name
            documents = db.scalars(_sources(job.user_id, job.subject_id)).all()
            batches = list(islice(_batches(db, job, documents), job.max_batches + 1))
            truncated = len(batches) > job.max_batches
            batches = batches[:job.max_batches]
            if not batches:
                raise ValueError("该学科暂无可用资料片段")
            result = {**_context(db, job, documents), "truncated": truncated,
                      "batches": [], "document_summaries": []}
            _checkpoint(db, job_id, 10, f"② 分段摘要（0/{len(batches)}）", result)
            llm = get_llm()
            for index, batch in enumerate(batches, 1):
                _checkpoint(db, job_id, 10 + 60 * (index - 1) // len(batches),
                            f"② 分段摘要（{index}/{len(batches)}）", result)
                summary = _call(llm, prompts.ARCHIVE_BATCH, batch, _BatchSummary, retry=True)
                result["batches"].append({"document_id": batch["document_id"], **summary})
                _checkpoint(db, job_id, 10 + 60 * index // len(batches),
                            f"② 分段摘要（{index}/{len(batches)}）", result)
            grouped = {}
            for batch in result["batches"]:
                grouped.setdefault(batch["document_id"], []).append(batch["points"])
            for index, (document_id, points) in enumerate(grouped.items(), 1):
                _checkpoint(db, job_id, 70 + 15 * (index - 1) // len(grouped),
                            f"③ 文档归纳（{index}/{len(grouped)}）", result)
                title = next(doc["title"] for doc in result["documents"] if doc["id"] == document_id)
                summary = _call(llm, prompts.ARCHIVE_DOC,
                                {"title": title, "batches": points}, _DocumentSummary)
                result["document_summaries"].append({"document_id": document_id, "title": title, **summary})
                _checkpoint(db, job_id, 70 + 15 * index // len(grouped),
                            f"③ 文档归纳（{index}/{len(grouped)}）", result)
            _checkpoint(db, job_id, 85, "④ 学科归纳", result)
            summary = _call(llm, prompts.ARCHIVE_SUBJECT, {
                "subject_name": subject_name, "documents": result["document_summaries"],
                "knowledge_points": result["knowledge_points"], "stats": result["stats"],
                "truncated": truncated,
            }, _SubjectSummary)
            result.update(summary)
            _checkpoint(db, job_id, 95, "⑤ 渲染归档", result)
            markdown = render_markdown(subject_name, result)
            result["markdown"] = markdown
            document = _write_document(db, job, subject_name, result, markdown)
            changed = db.execute(update(ArchiveJob).where(
                *_lease_owner(job_id, token),
            ).values(status="ready", progress=100, stage="归档完成", document_id=document.id,
                     result=result, elapsed_ms=round((perf_counter() - started) * 1000), updated_at=now(),
                     lease_token=None, lease_expires_at=None))
            if changed.rowcount != 1:
                raise _JobDeleted()
            db.commit()
        except _JobDeleted:
            db.rollback()
        except Exception as exc:
            db.rollback()
            db.execute(update(ArchiveJob).where(
                *_lease_owner(job_id, token),
            ).values(status="failed", stage="归档失败", error=(str(exc) or type(exc).__name__)[:500],
                     elapsed_ms=round((perf_counter() - started) * 1000), updated_at=now(),
                     lease_token=None, lease_expires_at=None))
            db.commit()


def markdown_of(db, job):
    if job.status != "ready":
        raise HTTPException(409, "归档尚未完成")
    if not job.result or not job.result.get("markdown"):
        raise HTTPException(404, "归档正文不存在")
    return job.result["markdown"]


def delete_job(db, job):
    if job.document_id:
        document = db.get(Document, job.document_id)
        if document and document.user_id == job.user_id and document.source_type == "archive":
            clear_chunks(db, document.id)
            db.delete(document)
    db.delete(job)
    db.commit()
