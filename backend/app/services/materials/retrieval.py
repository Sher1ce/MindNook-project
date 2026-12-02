import re
import heapq
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
from sqlalchemy import case, func, select, text
from sqlalchemy.orm import Session

from ...models.curation_models import active_chunk
from ..platform.auth_context import current_user_id
from ...models import Chunk, Document
from . import embeddings
from .documents import ANSWER_ROLES
from ..platform.sections import normalize_section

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
    return retrieve_many(
        session, [query], document_ids, k, section_filter, user_id, subject_id,
        include_answer_keys=include_answer_keys, strict_document_scope=strict_document_scope,
        safe_chunks_only=safe_chunks_only,
    )[0]


def retrieve_many(session: Session, queries: list[str], document_ids: list[str] | None = None,
                  k: int = 8, section_filter: str | None = None,
                  user_id: str | None = None,
                  subject_id: str | None = None, *, include_answer_keys: bool = False,
                  strict_document_scope: bool = False,
                  safe_chunks_only: bool = False) -> list[list[Hit]]:
    """Return hits in query order, sharing candidate reads across the batch."""
    if not queries:
        return []
    if strict_document_scope and document_ids is not None and len(document_ids) == 0:
        return [[] for _ in queries]
    k = max(0, min(k, MAX_RETRIEVAL_K))
    if not k:
        return [[] for _ in queries]
    user_id = user_id or current_user_id()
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
            return [[] for _ in queries]
        scope.append(Chunk.section_id == section_filter)

    base = select(Chunk, Document.title).join(Document).where(*scope)
    recent_ids = []
    if any(not query.strip() for query in queries):
        recent_ids = list(session.scalars(base.with_only_columns(Chunk.id).order_by(
            Document.created_at.desc(), Chunk.ordinal,
        ).limit(k * 2 if safe_chunks_only else k)))
    tokens_by_query = {query: re.findall(r"[^\W_]+", query) for query in dict.fromkeys(queries)}
    sections = {query: section_filter or normalize_section(query)
                for query, tokens in tokens_by_query.items() if tokens}
    section_ids = _section_candidates(base, session, {section for section in sections.values() if section})
    filters, params = _lexical_scope(document_ids, section_filter, user_id, subject_id, include_answer_keys)
    lexical = {query: _lexical_candidates(session, tokens, filters, params.copy())
               for query, tokens in tokens_by_query.items() if tokens}
    vector = _vector_rankings(session, base, lexical)
    fetch_limit = min(MAX_RETRIEVAL_K, k * 3) if safe_chunks_only else k
    ranked = {}
    for query, ids in lexical.items():
        fused = _fuse_rankings(ids, vector.get(query, []))
        # Section routing precedes FTS/vector scores, whose decimal tokens are noisy.
        priority = section_ids.get(sections[query], [])
        ordered = list(dict.fromkeys(priority + sorted(fused, key=fused.get, reverse=True)))[:fetch_limit]
        ranked[query] = [(identifier, fused.get(identifier, 0.05)) for identifier in ordered]
    for query in tokens_by_query:
        if not query.strip():
            ranked[query] = [(identifier, 0) for identifier in recent_ids]

    wanted = {identifier for items in ranked.values() for identifier, _ in items}
    if not wanted:
        return [[] for _ in queries]
    rows = {chunk.id: (chunk, title) for chunk, title in session.execute(base.where(Chunk.id.in_(wanted)))
            if not safe_chunks_only or _is_safe_chunk(chunk, title)}
    return [[Hit(*rows[identifier], score) for identifier, score in ranked.get(query, [])
             if identifier in rows][:k] for query in queries]


def _section_candidates(base, session: Session, sections: set[str]) -> dict[str, list[str]]:
    if not sections:
        return {}
    order = (
        case((Document.source_type == 'archive', 1), else_=0),
        case((Document.title.contains('答案') | Document.title.contains('解答'), 0), else_=1),
        Chunk.ordinal, Chunk.id,
    )
    section_rows = base.with_only_columns(Chunk.section_id, Chunk.id).where(Chunk.section_id.in_(sections))
    if len(sections) == 1:
        rows = section_rows.order_by(*order).limit(MAX_RETRIEVAL_K)
    else:
        ranked = section_rows.add_columns(func.row_number().over(
            partition_by=Chunk.section_id, order_by=order,
        ).label("section_rank")).subquery()
        rows = select(ranked.c.section_id, ranked.c.id).where(
            ranked.c.section_rank <= MAX_RETRIEVAL_K,
        ).order_by(ranked.c.section_rank)
    by_section = defaultdict(list)
    for section, identifier in session.execute(rows):
        by_section[section].append(identifier)
    return by_section


def _lexical_scope(document_ids, section_filter, user_id, subject_id, include_answer_keys):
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
    return filters, params


def _lexical_candidates(session: Session, tokens: list[str], filters: str, params: dict) -> list[str]:
    cleaned = " ".join(tokens)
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
    return lexical


def _vector_rankings(session: Session, base, lexical: dict[str, list[str]]) -> dict[str, list[str]]:
    if not lexical or not embeddings.is_available():
        return {}
    encoded = embeddings.embed(list(lexical))
    if not encoded or len(encoded) != len(lexical):
        return {}
    vectors = {}
    for query, value in zip(lexical, encoded):
        vector = np.frombuffer(value, dtype=np.float32)
        norm = float(np.linalg.norm(vector))
        if norm:
            vectors[query] = (vector, norm)
    if not vectors:
        return {}

    preferred = {identifier for query in vectors for identifier in lexical[query]}
    priority = case((Chunk.id.in_(preferred), 0), else_=1)
    # Keep enough globally ordered rows after the union of all lexical matches.
    # Each query still applies its own lexical preference and candidate limit.
    pool_limit = MAX_VECTOR_CANDIDATES + (len(preferred) if len(vectors) > 1 else 0)
    candidates = base.with_only_columns(Chunk.id, Chunk.embedding, Document.created_at, Chunk.ordinal).where(
        Chunk.embedding.is_not(None),
    ).order_by(priority, Document.created_at.desc(), Chunk.ordinal, Chunk.id).limit(pool_limit)
    if len(vectors) > 1:
        bounded = candidates.subquery()
        candidates = select(bounded.c.id, bounded.c.embedding).order_by(
            bounded.c.created_at.desc(), bounded.c.ordinal, bounded.c.id,
        )
    else:
        candidates = candidates.with_only_columns(Chunk.id, Chunk.embedding)
    pool = list(session.execute(candidates))
    decoded = {}
    rankings = {}
    for query, (vector, norm) in vectors.items():
        if len(vectors) == 1:
            query_pool = pool
        else:
            matched = set(lexical[query])
            query_pool = sorted(pool, key=lambda row: row.id not in matched)
        rankings[query] = _rank_vectors(vector, norm, query_pool[:MAX_VECTOR_CANDIDATES], decoded)
    return rankings


def _rank_vectors(vector, norm, candidates, decoded) -> list[str]:
    vector_hits = []
    for identifier, encoded_candidate in candidates:
        if len(encoded_candidate) % 4:
            continue
        if identifier not in decoded:
            candidate = np.frombuffer(encoded_candidate, dtype=np.float32)
            decoded[identifier] = (candidate, float(np.linalg.norm(candidate)))
        candidate, candidate_norm = decoded[identifier]
        denominator = norm * candidate_norm
        if candidate.shape == vector.shape and denominator:
            similarity = float(np.dot(vector, candidate) / denominator)
            if np.isfinite(similarity):
                heapq.heappush(vector_hits, (similarity, identifier))
                if len(vector_hits) > 30:
                    heapq.heappop(vector_hits)
    return [identifier for _, identifier in sorted(vector_hits, reverse=True)]


def _fuse_rankings(lexical: list[str], vector: list[str]) -> dict[str, float]:
    fused = {}
    for ranking in (lexical, vector):
        for rank, identifier in enumerate(ranking, 1):
            fused[identifier] = fused.get(identifier, 0.0) + 1 / (60 + rank)
    return fused
