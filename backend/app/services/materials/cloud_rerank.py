import math
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor

import httpx

from ...config import get_settings

_TIMEOUT = 4.0
_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="cloud-rag")
_SYNONYMS = (
    (r"洛必达|罗必达|\bl['’]?\s*h[oô]pital\b|\blhopital\b", ("洛必达", "罗必达", "L'Hopital", "L’Hôpital", "LHopital")),
    (r"泰勒|\btaylor\b", ("泰勒", "Taylor")),
    (r"拉格朗日|拉格朗治|\blagrange\b", ("拉格朗日", "拉格朗治", "Lagrange")),
)


def rrf_fuse(rankings: list[list[str]], k: int = 60) -> dict[str, float]:
    """Sum reciprocal ranks, using only the first occurrence per ranking."""
    if k < 0:
        raise ValueError("k must be non-negative")
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, identifier in enumerate(dict.fromkeys(ranking), 1):
            scores[identifier] = scores.get(identifier, 0.0) + 1 / (k + rank)
    return scores


def expand_query_terms(query: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", query).casefold()
    return [
        term
        for pattern, synonyms in _SYNONYMS if re.search(pattern, normalized)
        for term in synonyms
        if not (term.casefold() in normalized if not term.isascii()
                else re.search(r"\b" + re.escape(term.casefold()) + r"\b", normalized))
    ]


def _request_json(url: httpx.URL, key: str, body: dict, deadline: float) -> dict | None:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None
    response = httpx.post(url, json=body, headers={"Authorization": f"Bearer {key}"}, timeout=remaining)
    response.raise_for_status()
    payload = response.json()
    return payload if isinstance(payload, dict) else None


def _post(base_url: str, key: str, model: str, endpoint: str, body: dict) -> dict | None:
    if not (base_url.strip() and key.strip() and model.strip()):
        return None
    deadline = time.monotonic() + _TIMEOUT
    try:
        url = httpx.URL(base_url.strip().rstrip("/") + "/" + endpoint)
    except httpx.InvalidURL:
        return None
    if url.scheme not in {"http", "https"} or not url.host:
        return None
    future = _EXECUTOR.submit(_request_json, url, key.strip(), {"model": model.strip(), **body}, deadline)
    try:
        return future.result(timeout=max(0.0, deadline - time.monotonic()))
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, TimeoutError):
        future.cancel()
        return None


def embed_with_cloud_api(texts: list[str]) -> list[list[float]] | None:
    """Return embeddings in input order from an OpenAI-compatible endpoint."""
    if not texts:
        return None
    settings = get_settings()
    payload = _post(
        settings.cloud_embedding_base_url, settings.cloud_embedding_api_key,
        settings.cloud_embedding_model, "embeddings", {"input": texts},
    )
    if payload is None:
        return None
    try:
        by_index = {item["index"]: item["embedding"] for item in payload["data"]}
        if len(by_index) != len(texts) or len(payload["data"]) != len(texts):
            return None
        vectors = [by_index[index] for index in range(len(texts))]
        size = len(vectors[0])
        if not size or not all(
            isinstance(vector, list) and len(vector) == size
            and all(type(value) in (int, float) and math.isfinite(value) for value in vector)
            for vector in vectors
        ):
            return None
        return vectors
    except (KeyError, TypeError, OverflowError):
        return None


def rerank_with_cloud_api(query: str, docs: list[str]) -> list[int] | None:
    """Return ranked indices into docs from a BGE-compatible rerank endpoint."""
    if not query.strip() or not docs:
        return None
    settings = get_settings()
    payload = _post(
        settings.cloud_rerank_base_url, settings.cloud_rerank_api_key,
        settings.cloud_rerank_model, "rerank", {"query": query, "documents": docs},
    )
    if payload is None:
        return None
    try:
        scored = [(item["index"], item["relevance_score"]) for item in payload["results"]]
        if not scored or not all(
            type(index) is int and 0 <= index < len(docs)
            and type(score) in (int, float) and math.isfinite(score)
            for index, score in scored
        ):
            return None
        if len({index for index, _ in scored}) != len(scored):
            return None
        return [index for index, _ in sorted(scored, key=lambda item: item[1], reverse=True)]
    except (KeyError, TypeError, OverflowError):
        return None
