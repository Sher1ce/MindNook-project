import heapq
import logging
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from time import perf_counter

import numpy as np
from sqlalchemy import String, case, cast, column, func, literal_column, or_, select, table, tuple_
from sqlalchemy.orm import Session

from ...config import get_settings
from ...models.curation_models import active_chunk
from ..platform.auth_context import current_user_id
from ...models import Chunk, Document
from . import embeddings
from .chunking import expand_parent_window, with_semantic_anchor
from .cloud_rerank import embed_with_cloud_api, expand_query_terms, rerank_with_cloud_api, rrf_fuse
from .documents import ANSWER_HEADING, ANSWER_NAME, ANSWER_ROLES
from ..platform.sections import normalize_section

MAX_VECTOR_CANDIDATES = 1024
MAX_RETRIEVAL_K = 100
PARENT_WINDOW_CHARS = 1400
_MAX_CLOUD_CANDIDATES = 24
_UNSAFE_CHUNK_RE = re.compile(r"(答案|解答|解析|answer\s*key|solution|rubric)", re.IGNORECASE)
_ANSWER_TITLE_PATTERN = "(?i)" + ANSWER_NAME.pattern
_ANSWER_BLOCK_PATTERN = "(?im)" + ANSWER_HEADING.pattern
_FORMULA_LABEL = re.compile(r"(?:公式|等式|式|\beq(?:uation)?\.?)\s*\(?\s*(\d+[.-]\d+)(?![\d.-])", re.I)
_CHUNK_FTS = table("chunk_fts", column("chunk_id"))
_FTS_NAME = literal_column("chunk_fts")
logger = logging.getLogger(__name__)


def _is_safe_chunk(chunk: Chunk, doc_title: str) -> bool:
    blob = f"{doc_title or ''} {chunk.heading or ''} {chunk.text or ''}"
    return not bool(_UNSAFE_CHUNK_RE.search(blob))


@dataclass
class Hit:
    chunk: Chunk
    document_title: str
    score: float = 0
    parent_context: str = ""

    def source(self) -> dict:
        source = {
            "document_id": self.chunk.document_id,
            "document_title": self.document_title,
            "locator": self.chunk.locator,
            "text": with_semantic_anchor(self.chunk.text, self.chunk.heading, self.chunk.locator or ""),
        }
        if self.parent_context:
            source["parent_context"] = self.parent_context
        return source


def retrieve(session: Session, query: str, document_ids: list[str] | None = None,
             k: int = 8, section_filter: str | None = None,
             user_id: str | None = None,
             subject_id: str | None = None, *, include_answer_keys: bool = False,
             strict_document_scope: bool = False,
             safe_chunks_only: bool = False, cloud_allowed: bool = True) -> list[Hit]:
    """用户/学科范围必须显式传入（AI 工具层/内容搜索），缺省沿用本地用户。"""
    return retrieve_many(
        session, [query], document_ids, k, section_filter, user_id, subject_id,
        include_answer_keys=include_answer_keys, strict_document_scope=strict_document_scope,
        safe_chunks_only=safe_chunks_only, cloud_allowed=cloud_allowed,
    )[0]


def retrieve_many(session: Session, queries: list[str], document_ids: list[str] | None = None,
                  k: int = 8, section_filter: str | None = None,
                  user_id: str | None = None,
                  subject_id: str | None = None, *, include_answer_keys: bool = False,
                  strict_document_scope: bool = False,
                  safe_chunks_only: bool = False, cloud_allowed: bool = True) -> list[list[Hit]]:
    """Return hits in query order, sharing candidate reads across the batch."""
    started = perf_counter()
    if not queries:
        return []
    if strict_document_scope and not document_ids:
        return _no_hits(queries, started, "empty_scope")
    k = max(0, min(k, MAX_RETRIEVAL_K))
    if not k:
        return _no_hits(queries, started, "zero_limit")
    user_id = user_id or current_user_id()
    base = _scoped_chunks(user_id, include_answer_keys=include_answer_keys)
    if document_ids:
        base = base.where(Document.id.in_(document_ids))
    if subject_id is not None:
        base = base.where(Document.subject_id == subject_id)
    if section_filter is not None:
        section_filter = normalize_section(section_filter)
        if section_filter is None:
            return _no_hits(queries, started, "invalid_section")
        base = base.where(Chunk.section_id == section_filter)

    recent_ids = []
    if any(not query.strip() for query in queries):
        recent_ids = list(session.scalars(base.with_only_columns(Chunk.id).order_by(
            Document.created_at.desc(), Chunk.ordinal, Chunk.id,
        ).limit(k * 2 if safe_chunks_only else k)))
    tokens_by_query = {query: re.findall(r"[^\W_]+", query) for query in dict.fromkeys(queries)}
    formulas = {query: _FORMULA_LABEL.search(unicodedata.normalize("NFKC", query))
                for query, tokens in tokens_by_query.items() if tokens}
    sections = {query: section_filter or (normalize_section(query) if formula is None else None)
                for query, formula in formulas.items()}
    section_ids = _section_candidates(base, session, {section for section in sections.values() if section})
    scoped_ids = base.with_only_columns(Chunk.id)
    fts = scoped_ids.join(_CHUNK_FTS, _CHUNK_FTS.c.chunk_id == Chunk.id).order_by(
        func.bm25(_FTS_NAME), Chunk.ordinal, Chunk.id,
    ).limit(30)
    formula_ids = {query: _formula_candidates(session, fts, match[1])
                   for query, match in formulas.items() if match}
    lexical = {query: _lexical_candidates(session, scoped_ids, fts, tokens)
               for query, tokens in tokens_by_query.items() if tokens}
    expanded = {
        query: list(dict.fromkeys(
            identifier for term in expand_query_terms(query)
            for identifier in _lexical_candidates(session, scoped_ids, fts, [term])
        ))
        for query in lexical
    }
    vector = _vector_rankings(session, base, lexical)
    settings = get_settings()
    cloud_embed = cloud_allowed and not include_answer_keys and bool(
        settings.cloud_embedding_api_key.strip() and settings.cloud_embedding_base_url.strip()
    )
    cloud_rerank = cloud_allowed and not include_answer_keys and bool(
        settings.cloud_rerank_api_key.strip() and settings.cloud_rerank_base_url.strip()
    )
    fetch_limit = min(MAX_RETRIEVAL_K, k * 3) if safe_chunks_only else k
    candidate_limit = max(fetch_limit, _MAX_CLOUD_CANDIDATES) if cloud_embed or cloud_rerank else fetch_limit
    ranked, priorities, candidate_counts = {}, {}, {}
    for query, ids in lexical.items():
        fused = rrf_fuse([ids, vector.get(query, []), expanded[query]])
        # Section routing precedes FTS/vector scores, whose decimal tokens are noisy.
        priority = formula_ids.get(query, []) + section_ids.get(sections[query], [])
        priorities[query] = priority
        ordered = list(dict.fromkeys(priority + sorted(fused, key=fused.get, reverse=True)))
        candidate_counts[query] = len(ordered)
        ranked[query] = [(identifier, fused.get(identifier, 0.05)) for identifier in ordered[:candidate_limit]]
    for query in tokens_by_query:
        if not query.strip():
            ranked[query] = [(identifier, 0) for identifier in recent_ids]
            candidate_counts[query] = len(recent_ids)

    semantic_seeds = []
    if cloud_embed and any(not ranked[query] for query in lexical):
        semantic_seeds = list(session.scalars(base.with_only_columns(Chunk.id).order_by(
            Document.created_at.desc(), Chunk.ordinal, Chunk.id,
        ).limit(_MAX_CLOUD_CANDIDATES)))
    wanted = {identifier for items in ranked.values() for identifier, _ in items} | set(semantic_seeds)
    rows = {chunk.id: (chunk, title) for chunk, title in session.execute(base.where(Chunk.id.in_(wanted)))
            if not safe_chunks_only or _is_safe_chunk(chunk, title)} if wanted else {}
    hits_by_query, rerank_by_query = {}, {}
    for query, candidates in ranked.items():
        baseline = candidates[:fetch_limit]
        if query in lexical and (cloud_embed or cloud_rerank):
            baseline, rerank_by_query[query] = _cloud_order(
                query, candidates, baseline, priorities[query], semantic_seeds, rows, cloud_embed, cloud_rerank,
            )
        hits_by_query[query] = [Hit(*rows[identifier], score) for identifier, score in baseline
                                if identifier in rows][:k]
    _expand_hits(session, base, hits_by_query, filter_unsafe=safe_chunks_only or not include_answer_keys)
    elapsed_ms = round((perf_counter() - started) * 1000, 2)
    if logger.isEnabledFor(logging.DEBUG):
        for query in queries:
            metrics = {
                "candidates": candidate_counts.get(query, 0) or (
                    len(semantic_seeds) if query in lexical else 0),
                "keyword_hits": len(set(lexical.get(query, ())) | set(expanded.get(query, ()))
                                    | set(formula_ids.get(query, ()))),
                "vector_hits": len(vector.get(query, ())),
                "rerank": rerank_by_query.get(query, "skipped"),
                "hits": len(hits_by_query.get(query, ())),
                "batch_size": len(queries), "elapsed_ms": elapsed_ms,
            }
            _log_retrieval(metrics)
    return [list(hits_by_query.get(query, ())) for query in queries]


def _scoped_chunks(user_id: str, *, include_answer_keys: bool = False):
    base = select(Chunk, Document.title).join(Document).where(
        active_chunk(), Chunk.user_id == user_id, Document.user_id == user_id,
        Document.status == "ready", Document.superseded_by.is_(None),
    )
    if include_answer_keys:
        return base
    tags = func.json_each(Document.tags).table_valued("value")
    return base.where(
        func.coalesce(Document.doc_role, "").not_in(ANSWER_ROLES),
        ~or_(Document.title.in_(ANSWER_ROLES), Document.title.regexp_match(_ANSWER_TITLE_PATTERN)),
        ~or_(func.coalesce(Document.filename, "").in_(ANSWER_ROLES),
             func.coalesce(Document.filename, "").regexp_match(_ANSWER_TITLE_PATTERN)),
        ~select(1).select_from(tags).where(
            tags.c.value.in_(ANSWER_ROLES) | cast(tags.c.value, String).regexp_match(_ANSWER_TITLE_PATTERN),
        ).exists(),
        ~func.coalesce(Chunk.heading, "").regexp_match(_ANSWER_BLOCK_PATTERN),
        ~Chunk.text.regexp_match(_ANSWER_BLOCK_PATTERN),
    )


def scoped_course_chunks(session: Session, user_id: str, document_ids: list[str]) -> list[Hit]:
    """Read a bounded, balanced sample in document order for syllabus coverage."""
    limit = max(3, min(72, 360 // max(1, len(document_ids))))
    base = _scoped_chunks(user_id).order_by(Chunk.ordinal, Chunk.id).limit(limit)
    return [Hit(chunk, title) for doc_id in document_ids
            for chunk, title in session.execute(base.where(Document.id == doc_id))
            if chunk.locator and _is_safe_chunk(chunk, title)]


def adjacent_course_chunks(session: Session, user_id: str, centers: list[Hit]) -> dict[str, list[Hit]]:
    """Resolve immediate section neighbors to independent, attributable excerpts."""
    keys = {(hit.chunk.document_id, hit.chunk.ordinal + offset) for hit in centers for offset in (-1, 1)}
    if not keys:
        return {}
    rows = _scoped_chunks(user_id).where(tuple_(Chunk.document_id, Chunk.ordinal).in_(keys)).order_by(Chunk.id)
    neighbors = {}
    for chunk, title in session.execute(rows):
        if chunk.locator and _is_safe_chunk(chunk, title):
            neighbors.setdefault((chunk.document_id, chunk.ordinal), Hit(chunk, title))
    result = {}
    for hit in centers:
        center = hit.chunk
        result[center.id] = []
        for offset in (-1, 1):
            neighbor = neighbors.get((center.document_id, center.ordinal + offset))
            if neighbor is None:
                continue
            chunk = neighbor.chunk
            if center.section_id or chunk.section_id:
                same_section = center.section_id == chunk.section_id and not (
                    center.heading and chunk.heading and center.heading != chunk.heading
                )
            else:
                same_section = bool(center.heading and center.heading == chunk.heading)
            if same_section:
                result[center.id].append(neighbor)
    return result


def _log_retrieval(metrics: dict) -> None:
    logger.debug("rag_retrieval %s", metrics, extra={"retrieval_metrics": metrics})


def _no_hits(queries: list[str], started: float, reason: str) -> list[list[Hit]]:
    metrics = {"candidates": 0, "keyword_hits": 0, "vector_hits": 0, "rerank": "skipped", "hits": 0,
               "batch_size": len(queries), "elapsed_ms": round((perf_counter() - started) * 1000, 2),
               "reason": reason}
    for _ in queries:
        _log_retrieval(metrics)
    return [[] for _ in queries]


def _expand_hits(session: Session, base, hits_by_query: dict, *, filter_unsafe: bool) -> None:
    centers = {
        hit.chunk.id: hit.chunk
        for hits in hits_by_query.values() for hit in hits
        if hit.chunk.section_id is not None or hit.chunk.heading
    }
    keys = sorted({(chunk.document_id, chunk.ordinal + offset) for chunk in centers.values() for offset in (-1, 1)})
    neighbors = {}
    for start in range(0, len(keys), 250):
        for chunk, title in session.execute(base.where(
            tuple_(Chunk.document_id, Chunk.ordinal).in_(keys[start:start + 250]),
        ).order_by(Chunk.id)):
            key = (chunk.document_id, chunk.ordinal)
            if key not in neighbors and chunk.locator and (not filter_unsafe or _is_safe_chunk(chunk, title)):
                neighbors[key] = chunk
    contexts = {identifier: _parent_context(chunk, neighbors) for identifier, chunk in centers.items()}
    for hits in hits_by_query.values():
        for hit in hits:
            hit.parent_context = contexts.get(hit.chunk.id, "")


def _parent_context(center: Chunk, neighbors: dict[tuple[str, int], Chunk]) -> str:
    chunks = []
    for ordinal in range(center.ordinal - 1, center.ordinal + 2):
        candidate = center if ordinal == center.ordinal else neighbors.get((center.document_id, ordinal))
        if candidate is not None and (
            candidate is center or center.section_id is not None
            or (center.heading and candidate.heading == center.heading)
        ):
            chunks.append(candidate)
    window = [chunk for chunk in expand_parent_window(chunks, center.ordinal) if chunk is not center]
    remaining = PARENT_WINDOW_CHARS - 2 - len(with_semantic_anchor(center.text, center.heading, center.locator or ""))
    parts = []
    for index, chunk in enumerate(window):
        prefix = f"[{chunk.locator[:120]}]\n"
        size = remaining // (len(window) - index) - len(prefix) - 2
        if size <= 0:
            continue
        excerpt = chunk.text[-size:] if chunk.ordinal < center.ordinal else chunk.text[:size]
        parts.append(prefix + excerpt)
        remaining -= len(parts[-1]) + 2
    return "\n\n".join(parts)


def _cloud_order(query: str, candidates: list[tuple[str, float]], baseline: list[tuple[str, float]],
                 priority: list[str], seeds: list[str], rows: dict,
                 use_embedding: bool, use_rerank: bool) -> tuple[list[tuple[str, float]], str]:
    local_ids = [identifier for identifier, _ in candidates if identifier in rows]
    eligible = [identifier for identifier in local_ids or seeds
                if identifier in rows and _is_safe_chunk(*rows[identifier])][:_MAX_CLOUD_CANDIDATES]
    if not eligible:
        return baseline, "skipped"
    docs = [with_semantic_anchor(chunk.text, chunk.heading, chunk.locator)
            for chunk, _title in (rows[identifier] for identifier in eligible)]
    query = query[:1000]
    semantic = _cloud_vector_ranking(query, eligible, docs) if use_embedding else []
    reranked = rerank_with_cloud_api(query, docs) if use_rerank else None
    rerank_status = "applied" if reranked else "no_result" if use_rerank else "skipped"
    if not semantic and not reranked:
        return baseline, rerank_status
    cloud_ids = [eligible[index] for index in reranked or []]
    fused = rrf_fuse([cloud_ids, semantic, local_ids])
    ordered = dict.fromkeys(priority + sorted(fused, key=fused.get, reverse=True))
    return [(identifier, fused.get(identifier, 0.05)) for identifier in ordered], rerank_status


def _cloud_vector_ranking(query: str, ids: list[str], docs: list[str]) -> list[str]:
    vectors = embed_with_cloud_api([query, *docs])
    if not vectors:
        return []
    # Scale before calculating cosine to avoid overflow from large provider values.
    matrix = np.asarray(vectors, dtype=np.float64)
    scales = np.max(np.abs(matrix), axis=1, keepdims=True)
    matrix = np.divide(matrix, scales, out=np.zeros_like(matrix), where=scales != 0)
    norms = np.linalg.norm(matrix, axis=1)
    if not norms[0]:
        return []
    scored = [(identifier, float(np.dot(matrix[0], vector) / (norms[0] * norm)))
              for identifier, vector, norm in zip(ids, matrix[1:], norms[1:]) if norm]
    return [identifier for identifier, _ in sorted(scored, key=lambda item: item[1], reverse=True)]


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


def _formula_candidates(session: Session, fts, label: str) -> list[str]:
    # Trigram FTS prefilters by punctuation; regex excludes e.g. 12.3 and 2.30 for 2.3.
    labels = [label, label.translate(str.maketrans(".-", "．－"))]
    boundary = r"(?<![\d.．－-])(?:" + "|".join(map(re.escape, labels)) + r")(?![\d.．－-])"
    return list(session.scalars(fts.where(
        _FTS_NAME.match(_fts_query(labels)),
        or_(Chunk.text.regexp_match(boundary), Chunk.heading.regexp_match(boundary),
            Chunk.locator.regexp_match(boundary)),
    )))


def _fts_query(terms: list[str]) -> str:
    return " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)


def _lexical_candidates(session: Session, scoped_ids, fts, tokens: list[str]) -> list[str]:
    cleaned = " ".join(tokens)
    if len(cleaned) < 3:
        return list(session.scalars(scoped_ids.where(or_(
            Chunk.text.contains(cleaned, autoescape=True), Chunk.heading.contains(cleaned, autoescape=True),
        )).order_by(Chunk.ordinal, Chunk.id).limit(30)))
    lexical = list(session.scalars(fts.where(_FTS_NAME.match(_fts_query(tokens)))))
    if not lexical:
        # 中文问题没有空白分词；完整短语未命中时，按三字片段补充召回。
        fragments = list(dict.fromkeys(
            run[index:index + 3]
            for run in re.findall(r"[\u3400-\u9fff]{4,}", cleaned)
            for index in range(len(run) - 2)
        ))[:64]
        if fragments:
            lexical = list(session.scalars(fts.where(_FTS_NAME.match(_fts_query(fragments)))))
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
