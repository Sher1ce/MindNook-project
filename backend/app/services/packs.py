"""Load the bundled catalog lazily and install it through the text ingestion pipeline."""

import logging
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..models import Document, Subject
from . import documents
from .parsing import parse_text

logger = logging.getLogger(__name__)
PACKS_DIR = Path(__file__).resolve().parents[2] / "data" / "packs"
PACK_IDS = ("cet4-writing", "cet4-translation", "gaoshu-formula", "se-intro")


class PackDocument(BaseModel):
    title: str = Field(min_length=1)
    content: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)

    @field_validator("title", "content")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("文档标题和正文不能为空")
        return value


class Pack(BaseModel):
    id: str
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    subject_hint: str = Field(min_length=1)
    tags: list[str]
    documents: list[PackDocument] = Field(min_length=2, max_length=4)

    @model_validator(mode="after")
    def unique_titles(self):
        titles = [item.title for item in self.documents]
        if len(set(titles)) != len(titles):
            raise ValueError("包内文档标题不能重复")
        return self


def _load_pack(pack_id: str) -> dict | None:
    try:
        pack = Pack.model_validate_json((PACKS_DIR / f"{pack_id}.json").read_text(encoding="utf-8"))
        if pack.id != pack_id:
            raise ValueError("知识包 ID 与文件名不一致")
        return pack.model_dump()
    except (OSError, UnicodeError, ValidationError, ValueError):
        logger.warning("跳过缺失或损坏的公共知识包 %s", pack_id, exc_info=True)
        return None


def get_pack(pack_id: str) -> dict:
    # Only catalog IDs reach the filesystem, including when called outside the router.
    pack = _load_pack(pack_id) if pack_id in PACK_IDS else None
    if pack is None:
        raise HTTPException(404, "公共知识包不存在或暂不可用")
    return pack


def list_packs(db: Session | None = None, user_id: str | None = None) -> list[dict]:
    installed_titles = set()
    if db is not None and user_id is not None:
        installed_titles = set(db.scalars(select(Document.title).where(
            Document.user_id == user_id, Document.source_type == "pack", Document.status == "ready",
        )))
    result = []
    for pack_id in PACK_IDS:
        pack = _load_pack(pack_id)
        if pack is not None:
            result.append({
                **{key: pack[key] for key in ("id", "name", "description", "subject_hint")},
                "doc_count": len(pack["documents"]),
                "installed": all(item["title"] in installed_titles for item in pack["documents"]),
            })
    return result


def install_pack(db: Session, user_id: str, pack_id: str, subject_id: str | None = None) -> dict:
    pack = get_pack(pack_id)
    if subject_id is not None and db.scalar(select(Subject.id).where(
        Subject.id == subject_id, Subject.user_id == user_id,
    )) is None:
        raise HTTPException(400, "学科不存在")
    ready_titles = set(db.scalars(select(Document.title).where(
        Document.user_id == user_id, Document.source_type == "pack", Document.status == "ready",
    )))
    db.commit()
    # Parsing and embedding can download/initialize models. No writer lock is held here.
    prepared = {item["title"]: documents.prepare_index(parse_text(item["content"]))
                for item in pack["documents"] if item["title"] not in ready_titles}
    created = skipped = 0
    result = []
    raw_backups = []
    try:
        # SQLite is the application's FTS database. Acquire its writer lock before
        # the deduplication read so separate requests/processes cannot both insert.
        # Ingestion defers commits so documents, chunks and FTS form one transaction.
        db.execute(text("BEGIN IMMEDIATE"))
        if subject_id is not None:
            subject = db.scalar(select(Subject).where(Subject.id == subject_id, Subject.user_id == user_id))
            if subject is None:
                raise HTTPException(400, "学科不存在")
        else:
            subject_id = db.scalar(select(Subject.id).where(
                Subject.user_id == user_id, Subject.name == pack["subject_hint"],
            ))
        for item in pack["documents"]:
            document = db.scalar(select(Document).where(
                Document.user_id == user_id, Document.title == item["title"], Document.source_type == "pack",
            ).order_by(Document.created_at, Document.id))
            if document is not None and document.status == "ready":
                skipped += 1
            else:
                if item["title"] not in prepared:
                    raise HTTPException(409, "知识包资料已变更，请重试安装")
                if document is None:
                    document = Document(user_id=user_id, title=item["title"], source_type="pack",
                                        subject_id=subject_id)
                    db.add(document)
                    db.flush()
                document.tags = list(dict.fromkeys([*(document.tags or []), *pack["tags"], *item["tags"]]))
                path = documents.STORAGE_ROOT / "data" / "uploads" / f"{document.id}.txt"
                raw_backups.append((path, path.read_bytes() if path.exists() else None))
                documents.save_and_index(db, document, item["content"].encode("utf-8"), ".txt", commit=False,
                                         prepared=prepared[item["title"]])
                created += 1
            result.append(documents.document_out(db, document))
        db.commit()
    except Exception:
        # Restore raw files while the writer lock still excludes another install.
        for path, previous_content in raw_backups:
            try:
                if previous_content is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(previous_content)
            except OSError:
                logger.warning("清理知识包临时正文失败 %s", path, exc_info=True)
        db.rollback()
        raise
    return {"created": created, "skipped": skipped, "documents": result}
