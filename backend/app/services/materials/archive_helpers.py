"""Source snapshots, cached summaries and document rendering for archive jobs."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from sqlalchemy import func, or_, select

from ...config import get_settings
from ...models.curation_models import active_chunk
from ...models import (
    ArchiveJob, Chapter, Chunk, Document, KnowledgePoint, KnowledgePointDocument,
    KnowledgePointQuestion, Question, ReviewItem, Subject,
)
from ...schemas import Nonempty
from ..platform import prompts
from ..knowledge.knowledge import mastery_of
from .parsing import ParsedPage

SNAPSHOT_VERSION = 1
HASH_VERSION = "archive-input-v1"
SUMMARY_VERSION = "archive-summary-v1"
BATCH_CHARS = 8000
BATCH_CHUNKS = 8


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


def _prepare_job(db, user_id, subject, documents, baseline, max_batches, incremental, *,
                 context_for, normalize, source_batches, versions_for, digest, cache_valid,
                 historical_manifest, snapshot_version, hash_version):
    sources = {doc.id: {"document_id": doc.id, "title": normalize(doc.title), "chunks": []}
               for doc in documents}
    chunks = db.execute(select(Chunk.document_id, Chunk.ordinal, Chunk.text).where(active_chunk(),
        Chunk.user_id == user_id, Chunk.document_id.in_(sources),
    ).order_by(Chunk.ordinal, Chunk.id))
    for document_id, ordinal, content in chunks:
        sources[document_id]["chunks"].append({"ordinal": ordinal, "text": normalize(content)})
    manifest = []
    for source in sources.values():
        manifest.append({"document_id": source["document_id"], "title": source["title"],
                         "content_hash": digest({"hash_version": hash_version,
                                                  "title": source["title"], "chunks": source["chunks"]}),
                         "chunk_count": len(source["chunks"]),
                         "batch_count": sum(1 for _ in source_batches(source)), "complete": True})
    chunk_count = sum(item["chunk_count"] for item in manifest)
    job = ArchiveJob(user_id=user_id, subject_id=subject.id, max_batches=max_batches,
                     doc_count=len(documents), chunk_count=chunk_count, incremental=incremental,
                     base_job_id=baseline.id if baseline else None)
    context = context_for(db, job, documents)
    # Use the same normalized title in hashes, model payloads and rendered source lists.
    context["documents"] = [{"id": source["document_id"], "title": source["title"]}
                            for source in sources.values()]
    versions = versions_for()
    context_hash = digest({"subject_name": subject.name, "context": context,
                            "subject_version": versions["subject_version"]})
    previous = deepcopy(baseline.result) if baseline else None
    valid = cache_valid(previous, versions)
    old_manifest = historical_manifest(previous)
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
    frozen = {"snapshot_schema_version": snapshot_version, **versions,
              "hash_version": hash_version, "subject_name": subject.name, "context": context,
              "sources": list(sources.values()), "source_manifest": manifest,
              "context_hash": context_hash, "unchanged_ids": sorted(unchanged),
              "baseline_result": previous if valid and incremental else None}
    job.input_snapshot = {"data": frozen, "checksum": digest(frozen)}
    return job, previous, valid, context_hash


def _inline(value):
    return " ".join(str(value).splitlines()).strip()


def _render_markdown(subject_name, result, *, inline):
    lines = [f"# {inline(subject_name)} · 学科归档", "", "## 一、课程总览", "",
             inline(result["overview"]), "", "## 二、知识大纲", ""]
    for chapter in result["outline"]:
        lines.extend([f"### {inline(chapter['chapter'])}", ""])
        lines.extend(f"- {inline(point)}" for point in chapter["points"])
        lines.append("")
    lines.extend(["## 三、核心知识点", ""])
    if result["knowledge_points"]:
        lines.extend(["| 知识点 | 重要度 | 掌握度 | 所属章节 |", "| --- | --- | --- | --- |"])
        for kp in result["knowledge_points"]:
            cells = [kp["name"], kp["importance"], f"{kp['mastery']:g}%", "、".join(kp["chapters"]) or "未分章节"]
            lines.append("| " + " | ".join(inline(cell).replace("\\", "\\\\").replace("|", "\\|")
                                           for cell in cells) + " |")
    else:
        lines.append("暂无知识点，建议先生成资料摘要")
    lines.extend(["", "## 四、考点分布与易错点", "", "### 高频考点", ""])
    lines.extend(f"- {inline(point)}" for point in result["exam_focus"])
    lines.extend(["", "### 常见错误", ""])
    lines.extend(f"- {inline(point)}" for point in result["pitfalls"])
    lines.extend(["", "## 五、复习优先级建议", ""])
    lines.extend(f"{index}. {inline(point)}" for index, point in enumerate(result["priorities"], 1))
    stats = result["stats"]
    lines.extend(["", "## 六、资料与进度", "",
                  f"资料：{stats['doc_count']} 份；片段：{stats['chunk_count']} 个；"
                  f"题量：{stats['question_count']}；错题数：{stats['wrong_count']}。", ""])
    covered = {batch["document_id"] for batch in result["batches"]}
    for doc in result["documents"]:
        note = "已归档" if doc["id"] in covered else "未纳入摘要"
        lines.append(f"- {inline(doc['title'])}（{note}）")
    lines.extend(["", f"归档进度：已完成 {len(result['batches'])} 批资料摘要。"])
    if result["truncated"]:
        lines.extend(["", f"> 资料批次超过上限，仅归档前 {len(result['batches'])} 批，其余资料未纳入本次摘要。"])
    return "\n".join(lines) + "\n"


def _index_archive(db, job, subject_name, result, markdown, *, prepare, index):
    # 与普通导入同一清洗+索引链路（Q4 遗留补齐）：prepare_index 先净化再切片，
    # index_document 把 content_clean/clean_stats 与片段同事务落库。
    # commit=False 保持最终任务事务原子性：失败时整份归档回滚，不留半成品。
    document = Document(
        user_id=job.user_id, subject_id=job.subject_id, title=f"{subject_name} 学科归档",
        source_type="archive", tags=["归档"], status="ready", summary_status="ready",
        summary=result["overview"], char_count=len(markdown),
    )
    db.add(document)
    db.flush()
    prepared = prepare([ParsedPage(markdown, "归档正文")])
    index(db, document, commit=False, prepared=prepared)
    return document


def _cached_summaries(baseline):
    old_summaries = {item["document_id"]: item for item in baseline["document_summaries"]} if baseline else {}
    old_batches = {}
    if baseline:
        for batch in baseline["batches"]:
            old_batches.setdefault(batch["document_id"], []).append(batch)
    return old_summaries, old_batches


def _initial_result(frozen, *, snapshot_version, hash_version):
    return {**deepcopy(frozen["context"]), "truncated": False,
              "snapshot_schema_version": snapshot_version, "hash_version": hash_version,
              "summary_version": frozen["summary_version"],
              "summary_signature": frozen["summary_signature"],
              "source_manifest": deepcopy(frozen["source_manifest"]),
              "context_hash": frozen["context_hash"], "batches": [], "document_summaries": []}


def _sources_changed(db, job, *, sources_for, historical_manifest, normalize, digest, hash_version):
    if job.status != "ready":
        return False
    manifest = historical_manifest(job.result)
    if not isinstance(job.result, dict) or "source_manifest" not in job.result:
        return True
    sources = db.scalars(sources_for(job.user_id, job.subject_id)).all()
    if set(manifest) != {source.id for source in sources}:
        return True
    for source in sources:
        chunks = [{"ordinal": ordinal, "text": normalize(content)} for ordinal, content in db.execute(
            select(Chunk.ordinal, Chunk.text).where(active_chunk(), Chunk.document_id == source.id, Chunk.user_id == job.user_id)
            .order_by(Chunk.ordinal, Chunk.id))]
        content_hash = digest({"hash_version": hash_version, "title": normalize(source.title), "chunks": chunks})
        if manifest[source.id].get("content_hash") != content_hash:
            return True
    return False


@contextmanager
def _ordered_summaries(inputs, llm, deadline, *, slots, summarize, prompt, schema, clock):
    def summarize_one(payload):
        wait = max(0.0, deadline - clock())
        if not slots.acquire(timeout=wait):
            raise HTTPException(504, "归档处理超时，请重新归档")
        try:
            return summarize(llm, prompt, payload, schema, retry=True, deadline=deadline)
        finally:
            slots.release()

    if len(inputs) < 2:
        yield map(summarize_one, inputs)
        return
    pool = ThreadPoolExecutor(max_workers=min(3, len(inputs)))
    try:
        yield pool.map(summarize_one, inputs)
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def _request_summary(llm, prompt, payload, schema, *, retry, deadline, bounded_call, clock):
    for attempt in range(2 if retry else 1):
        try:
            content = bounded_call(lambda: llm.chat([
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ], json_mode=True, max_tokens=4000), deadline - clock())
            return schema.model_validate_json(content).model_dump()
        except HTTPException as exc:
            detail = {503: "归档模型执行资源繁忙，请稍后重新归档", 504: "归档处理超时，请重新归档"}
            raise HTTPException(exc.status_code, detail.get(exc.status_code, exc.detail)) from exc
        except Exception:
            if not retry or attempt == 1:
                raise


def _has_active_job(db, user_id, subject_id):
    return db.scalar(select(ArchiveJob.id).where(
        ArchiveJob.user_id == user_id, ArchiveJob.subject_id == subject_id,
        ArchiveJob.status.in_(("queued", "running")),
    )) is not None
