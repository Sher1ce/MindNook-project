"""Find related materials and fold them without rewriting their source or index."""
import re
import unicodedata
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from hashlib import sha256
from itertools import combinations
from threading import Lock

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models.curation_models import active_chunk
from ...llm import LLMError
from ...models import Chunk, Document
from ...schemas import (
    AutoOrganizeApplyIn, AutoOrganizeApplyItem, AutoOrganizeApplyOut,
    AutoOrganizeDocSuggestion, AutoOrganizePreviewIn, AutoOrganizePreviewOut, DocumentAssistantApplyIn,
)
from ...schemas.content import ErrataPatch
from . import curation_changes, document_assistant
from .documents import document_write, is_answer_document, owned_document, preserve_answer_role

GRAM_SIZE = 5
FORMAT_MARKERS = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+", re.M)
FULLWIDTH_ASCII = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}
GENERIC_TITLE = re.compile(
    r"(?:未命名(?:资料|文档|笔记)?|新建文档|资料|文档|讲义|上传文件|扫描件|"
    r"untitled|document|scan|image|ocr)(?:[\s_-]*\d+)?", re.I,
)
GARBLED_TITLE = re.compile(r"[\ufffd\u0080-\u009f]|锟斤拷|[ÃÂ][\u0080-\u00bf]|â€")
MAX_AUTO_MODEL_CALLS = 2
MAX_CACHED_PREVIEWS = 128
_preview_errata: OrderedDict[tuple[str, str, str], tuple[ErrataPatch, ...]] = OrderedDict()
_preview_lock = Lock()


def _normalize(value: str) -> str:
    # Keep math symbols, superscripts, and case. Only remove formatting and whitespace.
    value = unicodedata.normalize("NFC", value).translate(FULLWIDTH_ASCII)
    return "".join(FORMAT_MARKERS.sub("", value).split())


@dataclass
class Fingerprint:
    length: int
    digest: bytes
    sequence: list[str]
    grams: set[str]

    @classmethod
    def from_text(cls, value: str):
        normalized = _normalize(value)
        size = len(normalized)
        # Sample across the entire document for approximate comparisons.
        parts = [normalized] if size <= 12_000 else [
            normalized[start:start + 2400]
            for start in (i * (size - 2400) // 4 for i in range(5))
        ]
        sequence = [part[i:i + GRAM_SIZE] for part in parts for i in range(len(part) - GRAM_SIZE + 1)]
        return cls(size, sha256(normalized.encode("utf-8")).digest(), sequence, set(sequence))


def _active_documents(user_id: str, subject_id: str | None):
    query = select(Document).where(Document.user_id == user_id, Document.status == "ready",
                                   Document.superseded_by.is_(None))
    if subject_id is not None:
        query = query.where(Document.subject_id == subject_id)
    return query


def duplicate_candidates(db: Session, user_id: str, subject_id: str | None = None) -> dict:
    query = _active_documents(user_id, subject_id)
    documents = db.scalars(query.order_by(Document.created_at, Document.id)).all()
    legacy = [doc.id for doc in documents if not doc.content_clean]
    chunk_text = defaultdict(list)
    for start in range(0, len(legacy), 500):
        for doc_id, value in db.execute(select(Chunk.document_id, Chunk.text).where(
                Chunk.user_id == user_id, Chunk.document_id.in_(legacy[start:start + 500]), active_chunk()
        ).order_by(Chunk.document_id, Chunk.ordinal, Chunk.id)):
            chunk_text[doc_id].append(value)

    fingerprints = {}
    partitions = defaultdict(list)
    for document in documents:
        value = document.content_clean or "\n\n".join(chunk_text[document.id])
        fingerprint = Fingerprint.from_text(value)
        if fingerprint.length:
            fingerprints[document.id] = fingerprint
            partitions[document.subject_id, is_answer_document(document)].append(document.id)

    def preferred(ids):
        return max(ids, key=lambda identifier: (fingerprints[identifier].length, identifier))

    pairs = []
    neighbors = defaultdict(set)
    for partition in partitions.values():
        for left_id, right_id in combinations(partition, 2):
            metrics = _similarity(fingerprints[left_id], fingerprints[right_id])
            if metrics is None:
                continue
            pairs.append({"left_id": left_id, "right_id": right_id, **metrics,
                          "recommended_primary_id": preferred((left_id, right_id))})
            neighbors[left_id].add(right_id)
            neighbors[right_id].add(left_id)

    clusters = []
    visited = set()
    for identifier in neighbors:
        if identifier in visited:
            continue
        pending = [identifier]
        members = {identifier}
        while pending:
            for neighbor in neighbors[pending.pop()] - members:
                members.add(neighbor)
                pending.append(neighbor)
        visited.update(members)
        ordered = sorted(members)
        clusters.append({"document_ids": ordered, "recommended_primary_id": preferred(ordered)})
    return {"pairs": pairs, "clusters": clusters}


def _similarity(left: Fingerprint, right: Fingerprint) -> dict | None:
    exact = left.digest == right.digest
    if exact:
        jaccard = left_coverage = right_coverage = sequence = 1.0
    else:
        shared = len(left.grams & right.grams)
        if not shared:
            return None
        jaccard = shared / (len(left.grams) + len(right.grams) - shared)
        left_coverage, right_coverage = shared / len(left.grams), shared / len(right.grams)
        if jaccard < 0.55 and max(left_coverage, right_coverage) < 0.90:
            return None
        sequence = SequenceMatcher(None, left.sequence, right.sequence).ratio()
        if not ((jaccard >= 0.62 and sequence >= 0.70)
                or (jaccard >= 0.30 and max(left_coverage, right_coverage) >= 0.90)):
            return None
    return {"exact_match": exact, "jaccard_similarity": round(jaccard, 4),
            "sequence_similarity": round(sequence, 4),
            "left_coverage": round(left_coverage, 4), "right_coverage": round(right_coverage, 4)}


def merge_documents(db: Session, user_id: str, primary_id: str, duplicate_ids: list[str],
                    new_title: str | None = None) -> Document:
    duplicate_ids = list(dict.fromkeys(duplicate_ids))
    if primary_id in duplicate_ids or not duplicate_ids:
        raise HTTPException(422, "请选择不同于主文档的待折叠资料")
    if new_title is not None and not new_title.strip():
        raise HTTPException(422, "文档标题不能为空")

    with document_write(db):
        # A stable lock order also prevents concurrent merges from reversing the same pair.
        rows = {row.id: row for row in db.scalars(select(Document).where(
            Document.id.in_([primary_id, *duplicate_ids]), Document.user_id == user_id
        ).order_by(Document.id).with_for_update().execution_options(populate_existing=True))}
        if len(rows) != 1 + len(duplicate_ids):
            raise HTTPException(404, "未找到指定记录")
        primary = rows[primary_id]
        if primary.superseded_by is not None or any(
                row.superseded_by not in (None, primary_id) for row in rows.values()):
            raise HTTPException(409, "请先展开已折叠的资料")
        if db.scalar(select(Document.id).where(Document.superseded_by.in_(duplicate_ids)).limit(1)):
            raise HTTPException(409, "待折叠资料含有已折叠的子文档")
        if any(row.status != "ready" or row.subject_id != primary.subject_id for row in rows.values()):
            raise HTTPException(409, "只能折叠同学科且已就绪的资料")
        answers = is_answer_document(primary)
        if any(is_answer_document(row) != answers for row in rows.values()) or (
                new_title is not None and not answers and is_answer_document(primary, title=new_title)):
            raise HTTPException(409, "答案资料与其他资料不能折叠在一起")
        if new_title is not None:
            preserve_answer_role(primary)
            primary.title = new_title.strip()
        for identifier in duplicate_ids:
            rows[identifier].superseded_by = primary_id
    return primary


def unfold_document(db: Session, user_id: str, doc_id: str) -> Document:
    with document_write(db):
        document = owned_document(db, user_id, doc_id, lock=True)
        document.superseded_by = None
    return document


def _needs_review(document: Document) -> bool:
    title = unicodedata.normalize("NFKC", document.title).strip()
    return bool(document.warnings or not title or GENERIC_TITLE.fullmatch(title) or GARBLED_TITLE.search(title))


def _preview_hash(user_id: str, document_id: str, draft: dict) -> str:
    findings = draft["errata_findings"]
    base_hash = draft["base_hash"]
    if not findings:
        return base_hash
    # Bind positional selections to the displayed draft even if concurrent previews differ.
    token = f"{base_hash}.{curation_changes.digest(findings)}"
    patches = tuple(ErrataPatch(**finding) for finding in findings)
    key = (user_id, document_id, token)
    with _preview_lock:
        _preview_errata[key] = patches
        _preview_errata.move_to_end(key)
        if len(_preview_errata) > MAX_CACHED_PREVIEWS:
            _preview_errata.popitem(last=False)
    return token


def preview_auto_organize(db: Session, user_id: str, body: AutoOrganizePreviewIn) -> AutoOrganizePreviewOut:
    subject_id = (body.subject_id or "").strip() or None
    duplicates = duplicate_candidates(db, user_id, subject_id)
    query = _active_documents(user_id, subject_id).where(Document.source_type.not_in(("pack", "archive")))
    candidates = db.scalars(query.order_by(Document.created_at.desc(), Document.id)).all()
    suggestions = []
    for index, document in enumerate(sorted(candidates, key=_needs_review, reverse=True)[:body.max_analyze]):
        warnings = list(document.warnings or [])
        try:
            if index < MAX_AUTO_MODEL_CALLS:
                draft = document_assistant.assistant_analyze(db, user_id, document.id)
                if draft["degraded"]:
                    warnings.append(draft["layout_summary"])
            else:
                message = "本次预览已达到模型调用上限，请手动核对该资料。"
                base_hash = curation_changes.digest(document_assistant._snapshot(db, document))
                draft = document_assistant._degraded(base_hash, message)
                warnings.append(message)
        except HTTPException as exc:
            if exc.status_code not in (404, 409):
                raise
            continue
        except (LLMError, TimeoutError, ValueError):
            continue
        suggestions.append(AutoOrganizeDocSuggestion(
            document_id=document.id, current_title=document.title, suggested_title=draft["suggested_title"],
            suggested_role=draft["suggested_role"], base_hash=_preview_hash(user_id, document.id, draft),
            errata=draft["errata_findings"], warnings=warnings, degraded=draft["degraded"],
        ))
    return AutoOrganizePreviewOut(duplicate_groups=duplicates["clusters"], doc_suggestions=suggestions,
                                  total_candidates=len(candidates))


def _confirmed_patches(user_id: str, item: AutoOrganizeApplyItem) -> list[ErrataPatch]:
    if not item.errata_indices:
        return []
    key = (user_id, item.document_id, item.base_hash)
    with _preview_lock:
        findings = _preview_errata.get(key)
    if findings is None:
        raise HTTPException(409, "勘正预览已失效，请重新分析后再应用")
    if max(item.errata_indices) >= len(findings):
        raise HTTPException(422, "勘正序号不在预览结果中")
    patches = []
    for index in sorted(set(item.errata_indices)):
        patch = findings[index]
        if patch.original != patch.correction and patch not in patches:
            patches.append(patch)
    return patches


def apply_auto_organize(db: Session, user_id: str, body: AutoOrganizeApplyIn) -> AutoOrganizeApplyOut:
    result = AutoOrganizeApplyOut(merged_groups=0, folded_documents=0, fixed_documents=0, applied_errata_count=0)
    folded_ids = set()
    fixed_ids = set()
    for group in body.merge_groups:
        try:
            merge_documents(db, user_id, group.primary_id, group.duplicate_ids, group.new_title)
        except HTTPException as exc:
            if exc.status_code not in (404, 409, 422):
                raise
            result.skipped.append(f"{group.primary_id}: {exc.detail}")
            continue
        result.merged_groups += 1
        folded_ids.update(group.duplicate_ids)
    for item in body.doc_fixes:
        try:
            title = item.suggested_title if item.apply_title else None
            patches = _confirmed_patches(user_id, item)
            if title is None and not patches:
                continue
            applied = document_assistant.assistant_apply(db, user_id, item.document_id, DocumentAssistantApplyIn(
                base_hash=item.base_hash.partition(".")[0], title=title, errata_patches=patches,
            ))
        except HTTPException as exc:
            if exc.status_code not in (404, 409, 422):
                raise
            result.skipped.append(f"{item.document_id}: {exc.detail}")
            continue
        if applied["version_id"] is not None:
            fixed_ids.add(item.document_id)
            result.applied_errata_count += len(patches)
    result.folded_documents = len(folded_ids)
    result.fixed_documents = len(fixed_ids)
    return result
