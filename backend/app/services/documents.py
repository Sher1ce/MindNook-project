import logging
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from ..curation_models import CurationRetiredChunk, active_chunk
from ..config import ROOT_DIR, get_settings
from ..models import ArchiveJob, Chapter, Chunk, Document, PaperComparison, Subject, new_id, now
from ..schemas import DocumentOut
from . import embeddings, text_clean
from .limits import check_bytes
from .chunking import chunk_pages
from .parsing import ParsedPage, ParseError, parse_file

STORAGE_ROOT = ROOT_DIR

logger = logging.getLogger(__name__)


@dataclass
class PreparedIndex:
    """清洗层准备好的索引原料：片段/向量来自净化后的分页正文。

    ``content_clean`` 与 ``clean_stats`` 随同一次解析落库，保证切片、检索与详情页
    读的是同一份清洗结果；``source_chars`` 保留原始层字符数（document.char_count
    语义不变）。
    """

    pages: list[ParsedPage]
    pieces: list
    vectors: list
    content_clean: str
    clean_stats: dict
    source_chars: int


def owned(session: Session, model, identifier: str):
    result = session.scalar(select(model).where(
        model.id == identifier, model.user_id == get_settings().default_user_id
    ))
    if result is None:
        raise HTTPException(404, "未找到指定记录")
    return result


def validate_documents(session: Session, identifiers: list[str]) -> None:
    for identifier in set(identifiers):
        owned(session, Document, identifier)


def document_out(session: Session, document: Document) -> DocumentOut:
    return documents_out(session, [document])[0]


def history_state(session, document):
    if document.source_type == "text":
        comparison = session.scalar(select(PaperComparison).where(
            PaperComparison.note_document_id == document.id, PaperComparison.user_id == document.user_id))
        if comparison:
            from .paper_compare import comparison_out
            result = comparison_out(session, comparison)
            return {"stale": any(ref["stale"] for ref in result["papers"]),
                    "warnings": [warning for warning in result["warnings"] if "stale：" in warning]}
    if document.source_type != "archive":
        return {}
    from .archive import STALE_WARNING, is_stale
    job = session.scalar(select(ArchiveJob).where(
        ArchiveJob.document_id == document.id, ArchiveJob.user_id == document.user_id,
        ArchiveJob.status == "ready"))
    stale = job is None or is_stale(session, job)
    return {"stale": stale, "warnings": [STALE_WARNING] if stale else []}


def documents_out(session: Session, documents) -> list[DocumentOut]:
    if not documents:
        return []
    identifiers = [document.id for document in documents]
    # Identify saved comparison notes in the existing chunk-count query so regular
    # document lists retain their fixed query count, including notes without chunks.
    chunk_counts = session.execute(select(
        Document.id, func.count(Chunk.id.distinct()), func.max(PaperComparison.id),
    ).select_from(Document).outerjoin(Chunk, (Chunk.document_id == Document.id) & (Chunk.user_id == Document.user_id) & active_chunk())
        .outerjoin(PaperComparison, (PaperComparison.note_document_id == Document.id)
                   & (PaperComparison.user_id == Document.user_id))
        .where(Document.id.in_(identifiers), Document.user_id == documents[0].user_id)
        .group_by(Document.id)).all()
    counts = {identifier: count for identifier, count, _ in chunk_counts}
    comparison_notes = {identifier for identifier, _, comparison_id in chunk_counts if comparison_id}
    subjects = dict(session.execute(select(Subject.id, Subject.name).where(
        Subject.id.in_({doc.subject_id for doc in documents}), Subject.user_id == documents[0].user_id,
    )).all())
    chapters = dict(session.execute(select(Chapter.id, Chapter.name).where(
        Chapter.id.in_({doc.chapter_id for doc in documents}), Chapter.user_id == documents[0].user_id,
    )).all())
    states = {document.id: history_state(session, document)
              if document.source_type == "archive" or document.id in comparison_notes else {}
              for document in documents}
    return [DocumentOut(
        **{key: getattr(document, key) for key in DocumentOut.model_fields
           if key not in {"chunk_count", "subject_name", "raw_available", "chapter_name", "classification", "stale", "warnings"}},
        **{**states[document.id],
           "warnings": list(dict.fromkeys((document.warnings or []) +
               states[document.id].get("warnings", [])))},
        chapter_name=chapters.get(document.chapter_id),
        raw_available=raw_path(document) is not None,
        subject_name=subjects.get(document.subject_id), chunk_count=counts.get(document.id, 0),
    ) for document in documents]


def raw_path(document: Document) -> Path | None:
    if document.source_type in {"text", "url"} or not document.file_path:
        return None
    path = STORAGE_ROOT / document.file_path
    return path if path.is_file() else None


def clear_chunks(session: Session, document_id: str) -> None:
    session.execute(text("DELETE FROM chunk_fts WHERE document_id=:id"), {"id": document_id})
    session.execute(delete(Chunk).where(Chunk.document_id == document_id))


def raw_pages(session: Session, document: Document) -> list[ParsedPage]:
    """读取原始层（永久保留）：归档正文或原件；清洗层缺失时索引回退到这里。"""
    if document.source_type == "archive":
        result = session.scalar(select(ArchiveJob.result).where(
            ArchiveJob.document_id == document.id, ArchiveJob.user_id == document.user_id,
            ArchiveJob.status == "ready",
        ))
        if not result or not result.get("markdown"):
            raise ParseError("归档正文不存在")
        return [ParsedPage(result["markdown"], "归档正文")]
    return parse_file(STORAGE_ROOT / document.file_path, document.source_type)


def prepare_index(pages: list[ParsedPage]) -> PreparedIndex:
    """原始层分页 → 清洗层 → 切片/向量；索引只基于清洗后的正文。"""
    source_chars = sum(len(page.text) for page in pages)
    pages, clean_stats = text_clean.clean_pages(pages)
    pieces = chunk_pages(pages)
    if not pieces:
        raise ParseError("未提取到有效文字")
    vectors = embeddings.embed([piece.text for piece in pieces])
    if vectors and len(vectors) != len(pieces):
        raise ParseError("向量数量与文档片段不匹配")
    content_clean = "\n\n".join(page.text for page in pages)
    return PreparedIndex(pages, pieces, vectors, content_clean, clean_stats, source_chars)


def index_document(session: Session, document: Document, *, commit: bool = True,
                   prepared=None, replace: bool = False) -> Document:
    """重建文档索引。

    replace=False（默认/既有行为）：旧片段退休保留（引用可回溯），活动片段替换；
    replace=True（清洗层重索引）：先硬删除该文档全部旧片段与 FTS（含历史退休行），
    再写入新片段，保证 (document_id, ordinal) 全表唯一、重复重索引不增行。
    """
    identifier = document.id
    previous_status = document.status
    try:
        if prepared is None:
            pages = raw_pages(session, document)
        prepared = prepared if prepared is not None else prepare_index(pages)
        pages, pieces, vectors = prepared.pages, prepared.pieces, prepared.vectors
        # 清洗结果与片段同事务落库：老数据 content_clean 为空时，上面的 raw_pages
        # 已回退原始层重新解析，因此升级后首次重索引即可补齐。
        document.content_clean = prepared.content_clean
        document.clean_stats = prepared.clean_stats
        from . import curation_changes
        if curation_changes.preserve_curated_reindex(session, document, pieces):
            if commit:
                session.commit()
            else:
                session.flush()
            return document
        if replace:
            # 硬替换：先删旧片段（含历史退休行）再写，避免 retired+active 同 ordinal 重复。
            # 版本快照先留存审计；chunks 无其它业务外键，chunk_fts 需手动同步删除。
            if session.scalar(select(func.count()).select_from(Chunk).where(
                    Chunk.document_id == document.id)):
                curation_changes.save_version(session, document, "reindex")
            session.execute(delete(CurationRetiredChunk).where(
                CurationRetiredChunk.chunk_id.in_(select(Chunk.id).where(
                    Chunk.document_id == document.id))))
            session.execute(delete(Chunk).where(Chunk.document_id == document.id))
        else:
            curation_changes.retire_chunks(session, document.id)
        if replace:
            session.execute(text("DELETE FROM chunk_fts WHERE document_id=:id"),
                            {"id": document.id})
        for index, piece in enumerate(pieces):
            chunk = Chunk(
                id=new_id(), user_id=document.user_id, document_id=document.id,
                ordinal=piece.ordinal, text=piece.text, heading=piece.heading, locator=piece.locator,
                embedding=vectors[index] if vectors else None,
                section_id=piece.section_id, source=piece.source,
            )
            session.add(chunk)
            session.execute(text(
                "INSERT INTO chunk_fts(text, heading, locator, chunk_id, document_id) "
                "VALUES (:text, :heading, :locator, :chunk_id, :document_id)"
            ), {"text": chunk.text, "heading": chunk.heading, "locator": chunk.locator,
                "chunk_id": chunk.id, "document_id": document.id})
        # 字符数保持原始层口径（不改现有字段语义）；清洗前后对比见 clean_stats。
        document.char_count = prepared.source_chars
        document.warnings = list(dict.fromkeys(warning for page in pages for warning in page.warnings))
        document.status = "ready"
        document.error = None
        document.updated_at = now()
        if commit:
            session.commit()
        else:
            session.flush()
    except Exception as exc:
        logger.warning("document_index_failed document_id=%s source_type=%s commit=%s error=%s",
                       identifier, document.source_type, commit, type(exc).__name__)
        if not commit:
            raise
        session.rollback()
        document = owned(session, Document, identifier)
        # 替换片段和 FTS 的事务已回滚，保留仍可用的旧索引与状态。
        document.status = previous_status if previous_status == "ready" else "failed"
        document.error = str(exc) if isinstance(exc, ParseError) else "文档索引失败，请检查文件后重试"
        document.updated_at = now()
        session.commit()
    return document


def validate_subject(session: Session, subject_id: str | None) -> None:
    if subject_id is not None and session.scalar(select(Subject.id).where(
        Subject.id == subject_id, Subject.user_id == get_settings().default_user_id
    )) is None:
        raise HTTPException(400, "学科不存在")


def new_document(session: Session, *, title: str, source_type: str,
                 filename: str | None = None, source_url: str | None = None,
                 tags: list[str] | None = None, subject_id: str | None = None,
                 chapter_id: str | None = None) -> Document:
    validate_subject(session, subject_id)
    from .chapters import validate_chapter
    chapter = validate_chapter(session, chapter_id, subject_id)
    if chapter:
        subject_id = chapter.subject_id
    document = Document(
        id=new_id(), user_id=get_settings().default_user_id,
        title=title, source_type=source_type, filename=filename,
        source_url=source_url, tags=tags or [], subject_id=subject_id, chapter_id=chapter_id,
    )
    return document


def save_and_index(session: Session, document: Document, content: bytes, suffix: str,
                   *, commit: bool = True, prepared=None) -> Document:
    check_bytes(len(content))
    relative = Path("data") / "uploads" / f"{document.id}{suffix}"
    try:
        path = STORAGE_ROOT / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        document.file_path = relative.as_posix()
        # 原始文件保存成功后再写入文档记录。
        session.add(document)
        if commit:
            session.commit()
        else:
            session.flush()
    except OSError as exc:
        logger.warning("document_save_failed document_id=%s error=%s", document.id, type(exc).__name__)
        if not commit:
            raise
        document.status = "failed"
        document.error = "文件保存失败，请检查磁盘空间与目录权限"
        session.add(document)
        session.commit()
        return document
    return index_document(session, document, commit=commit, prepared=prepared)


def ingestion_out(session, document, auto_classify=False):
    from .classify import classify, classification_out
    result = None
    if auto_classify and document.status == "ready":
        text_content = "\n".join(session.scalars(select(Chunk.text).where(
            Chunk.document_id == document.id, active_chunk()).order_by(Chunk.ordinal).limit(8)))
        result = classify(session, document.user_id, document.title + "\n" + text_content, "document")
        auto = result.get("confidence", 0) >= 0.75 and bool(result.get("subject_id"))
        auto = auto and document.subject_id in (None, result.get("subject_id"))
        auto = auto and document.chapter_id in (None, result.get("chapter_id"))
        if auto:
            document.subject_id = result["subject_id"]
            document.chapter_id = result.get("chapter_id")
            from ..models import KnowledgePoint
            from .knowledge import link_document
            for identifier in result.get("knowledge_point_ids", []):
                point = session.get(KnowledgePoint, identifier)
                if point and point.user_id == document.user_id and point.subject_id == document.subject_id:
                    link_document(point, document.id)
            session.commit()
        result = classification_out(result, auto)
    return document_out(session, document).model_copy(update={"classification": result})
