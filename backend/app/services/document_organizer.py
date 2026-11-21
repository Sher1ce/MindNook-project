"""Find related materials and fold them without rewriting their source or index."""
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from hashlib import sha256
from itertools import combinations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..curation_models import active_chunk
from ..models import Chunk, Document
from .documents import document_write, is_answer_document, owned_document, preserve_answer_role

GRAM_SIZE = 5
FORMAT_MARKERS = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+", re.M)
FULLWIDTH_ASCII = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}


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


def duplicate_candidates(db: Session, user_id: str, subject_id: str | None = None) -> dict:
    query = select(Document).where(Document.user_id == user_id, Document.status == "ready",
                                   Document.superseded_by.is_(None))
    if subject_id is not None:
        query = query.where(Document.subject_id == subject_id)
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
