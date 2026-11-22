import re
import heapq
from dataclasses import dataclass

import numpy as np
from sqlalchemy import case, func, select, text
from sqlalchemy.orm import Session

from ..curation_models import active_chunk
from ..config import get_settings
from ..models import Chunk, Document
from . import embeddings
from .documents import ANSWER_ROLES
from .sections import normalize_section

MAX_VECTOR_CANDIDATES = 1024
MAX_RETRIEVAL_K = 100
_UNSAFE_CHUNK_RE = re.compile(r"(答案|解答|解析|answer\s*key|solution|rubric)", re.IGNORECASE)


def _is_safe_chunk(chunk: Chunk, doc_title: str) -> bool:
    blob = f"{doc_title or ''} {chunk.heading or ''} {chunk.text or ''}"
    return not bool(_UNSAFE_CHUNK_RE.search(blob))


@dataclass
class Hit:
    chunk: Chunk
    document_title: str
    score: float = 0

    def source(self) -> dict:
        return {
            "document_id": self.chunk.document_id,
            "document_title": self.document_title,
            "locator": self.chunk.locator,
            "text": self.chunk.text,
        }


def retrieve(session: Session, query: str, document_ids: list[str] | None = None,
             k: int = 8, section_filter: str | None = None,
             user_id: str | None = None,
             subject_id: str | None = None, *, include_answer_keys: bool = False,
             strict_document_scope: bool = False,
             safe_chunks_only: bool = False) -> list[Hit]:
    """用户/学科范围必须显式传入（AI 工具层/内容搜索），缺省沿用本地用户。"""
    if strict_document_scope and document_ids is not None and len(document_ids) == 0:
        return []
    k = max(0, min(k, MAX_RETRIEVAL_K))
    if not k:
        return []
    user_id = user_id or get_settings().default_user_id
    scope = [active_chunk(), Chunk.user_id == user_id, Document.user_id == user_id,
             Document.status == "ready", Document.superseded_by.is_(None)]
    if not include_answer_keys:
        scope.append(func.coalesce(Document.doc_role, "").not_in(ANSWER_ROLES))
    if document_ids:
        scope.append(Document.id.in_(document_ids))
    if subject_id is not None:
        scope.append(Document.subject_id == subject_id)
    if section_filter is not None:
        section_filter = normalize_section(section_filter)
        if section_filter is None:
            return []
        scope.append(Chunk.section_id == section_filter)
    section = section_filter or normalize_section(query)
    base = select(Chunk, Document.title).join(Document).where(*scope)
    section_rows = []
    if section:
        section_rows = list(session.execute(base.where(Chunk.section_id == section).order_by(
            case((Document.source_type == 'archive', 1), else_=0),
            case((Document.title.contains('答案') | Document.title.contains('解答'), 0), else_=1),
            Chunk.ordinal, Chunk.id).limit(MAX_RETRIEVAL_K)))
    tokens = re.findall(r"[^\W_]+", query, flags=re.UNICODE)
    cleaned = " ".join(tokens)
    if not cleaned:
        if query.strip():
            return []
        rows = session.execute(base.order_by(Document.created_at.desc(), Chunk.ordinal).limit(k * 2 if safe_chunks_only else k))
        hits = [Hit(chunk, title) for chunk, title in rows if not safe_chunks_only or _is_safe_chunk(chunk, title)]
        return hits[:k]

    params = {"user_id": user_id}
    filters = ("NOT EXISTS (SELECT 1 FROM curation_retired_chunks rc WHERE rc.chunk_id=c.id) "
               "AND c.user_id=:user_id AND d.user_id=:user_id AND d.status='ready' AND d.superseded_by IS NULL")
    if not include_answer_keys:
        roles = {f"answer_role_{index}": role for index, role in enumerate(ANSWER_ROLES)}
        params.update(roles)
        filters += " AND COALESCE(d.doc_role, '') NOT IN (" + ", ".join(f":{name}" for name in roles) + ")"
    if document_ids:
        names = []
        for index, document_id in enumerate(document_ids):
            name = f"doc_{index}"
            names.append(":" + name)
            params[name] = document_id
        filters += " AND d.id IN (" + ",".join(names) + ")"
    if subject_id is not None:
        filters += " AND d.subject_id=:subject_id"
        params["subject_id"] = subject_id
    if section_filter:
        filters += " AND c.section_id=:section_id"
        params['section_id'] = section_filter
    if len(cleaned) < 3:
        escaped = cleaned.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params["query"] = f"%{escaped}%"
        sql = (
            "SELECT c.id FROM chunks c JOIN documents d ON c.document_id=d.id "
            f"WHERE {filters} AND (c.text LIKE :query ESCAPE '\\' "
            "OR c.heading LIKE :query ESCAPE '\\') ORDER BY c.ordinal LIMIT 30"
        )
    else:
        params["query"] = " OR ".join('"' + token + '"' for token in tokens)
        sql = (
            "SELECT c.id FROM chunk_fts JOIN chunks c ON c.id=chunk_fts.chunk_id "
            "JOIN documents d ON d.id=c.document_id "
            f"WHERE chunk_fts MATCH :query AND {filters} "
            "ORDER BY bm25(chunk_fts), c.ordinal LIMIT 30"
        )
    lexical = list(session.execute(text(sql), params).scalars())
    if not lexical and len(cleaned) >= 3:
        # 中文问题没有空白分词；完整短语未命中时，按三字片段补充召回。
        fragments = list(dict.fromkeys(
            run[index:index + 3]
            for run in re.findall(r"[\u3400-\u9fff]{4,}", cleaned)
            for index in range(len(run) - 2)
        ))[:64]
        if fragments:
            params["query"] = " OR ".join('"' + part + '"' for part in fragments)
            lexical = list(session.execute(text(sql), params).scalars())
    rankings = [lexical]
    vector_hits = []
    if embeddings.is_available():
        encoded = embeddings.embed([query])
        if encoded:
            vector = np.frombuffer(encoded[0], dtype=np.float32)
            norm = float(np.linalg.norm(vector))
            if norm:
                candidates = select(Chunk.id, Chunk.embedding).join(Document).where(
                    *scope, Chunk.embedding.is_not(None),
                ).order_by(case((Chunk.id.in_(lexical), 0), else_=1),
                           Document.created_at.desc(), Chunk.ordinal, Chunk.id).limit(MAX_VECTOR_CANDIDATES)
                for identifier, encoded_candidate in session.execute(candidates):
                    if len(encoded_candidate) % 4:
                        continue
                    candidate = np.frombuffer(encoded_candidate, dtype=np.float32)
                    denominator = norm * float(np.linalg.norm(candidate))
                    if candidate.shape == vector.shape and denominator:
                        similarity = float(np.dot(vector, candidate) / denominator)
                        if np.isfinite(similarity):
                            heapq.heappush(vector_hits, (similarity, identifier))
                            if len(vector_hits) > 30:
                                heapq.heappop(vector_hits)
        rankings.append([identifier for _, identifier in sorted(vector_hits, reverse=True)])
    fused = {}
    for ranking in rankings:
        for rank, identifier in enumerate(ranking, 1):
            fused[identifier] = fused.get(identifier, 0.0) + 1 / (60 + rank)
    # Section routing precedes FTS/vector scores, whose decimal tokens are noisy.
    priority = [chunk.id for chunk, _ in section_rows]
    fetch_limit = min(MAX_RETRIEVAL_K, k * 3) if safe_chunks_only else k
    ordered = list(dict.fromkeys(priority + sorted(fused, key=fused.get, reverse=True)))[:fetch_limit]
    if not ordered:
        return []
    rows = {chunk.id: Hit(chunk, title, fused.get(chunk.id, 0.05))
            for chunk, title in session.execute(base.where(Chunk.id.in_(ordered)))
            if not safe_chunks_only or _is_safe_chunk(chunk, title)}
    return [rows[identifier] for identifier in ordered if identifier in rows][:k]
