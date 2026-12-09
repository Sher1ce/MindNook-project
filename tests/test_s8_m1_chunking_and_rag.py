from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import text

from app.config import get_settings
from app.models import Chunk, Document
from app.services.agent import websearch
from app.services.materials import cloud_rerank, retrieval
from app.services.materials.chunking import MAXIMUM, chunk_pages, expand_parent_window, with_semantic_anchor
from app.services.materials.parsing import ParsedPage


@pytest.mark.parametrize("block", [
    "$$\n" + r"\frac{x}{y} = x \cdot y^{-1};" * 17 + "\n$$",
    "\x60\x60\x60python\n# 习题9.9\n" + "    print('example')\n" * 20 + "\x60\x60\x60",
    "变量 | 说明\n:--- | ---:\n" + "\n".join(f"x{i} | 变量说明。" for i in range(24)),
    "定理 1. 保持定理段完整。\n" + "结论推导和条件。" * 60,
    "**Proof.**\n" + "The estimate follows. " * 20,
    "$$" + "x" * (MAXIMUM - 4) + "$$",
])
def test_chunk_boundaries_keep_fitting_blocks_whole(block):
    source = "习题1.2\n" + "前文。" * 165 + "\n\n" + block + "\n\n" + "后文。" * 185
    chunks = chunk_pages([ParsedPage(source, "p.7")])
    assert all(len(chunk.text) <= MAXIMUM for chunk in chunks)
    assert all(chunk.section_id == "1.2" for chunk in chunks)
    assert any(block in chunk.text for chunk in chunks)
    assert all("变量说明" not in chunk.text or block in chunk.text for chunk in chunks)
    if block.startswith("$$") or block.startswith("\x60"):
        delimiter = block[:2] if block.startswith("$$") else block[:3]
        assert all(chunk.text.count(delimiter) in (0, 2) for chunk in chunks)


def test_chunk_anchor_and_parent_window_use_source_metadata():
    chunks = chunk_pages([
        ParsedPage("习题1.2\n" + "原文。" * 400, "p.7"),
        ParsedPage("习题1.3\n新节", "第8页"),
    ])
    first = chunks[0]
    anchor = with_semantic_anchor(first.text, first.heading, first.locator)
    assert anchor == "[习题1.2 | P.7]\n" + first.text
    assert expand_parent_window(chunks, first.ordinal, radius=10) == chunks[:-1]
    assert expand_parent_window(chunks, -1) == []
    assert with_semantic_anchor("原文", None, "第1段#1") == "原文"


def test_rrf_consensus_scores_above_single_list_and_deduplicates():
    scores = cloud_rerank.rrf_fuse([["a", "b", "b"], ["c", "b"]])
    assert sorted(scores, key=scores.get, reverse=True) == ["b", "a", "c"]
    assert scores["b"] == pytest.approx(2 / 62)
    assert "Taylor" in cloud_rerank.expand_query_terms("泰勒公式")
    assert "洛必达" in cloud_rerank.expand_query_terms("L’Hôpital's rule")
    assert cloud_rerank.expand_query_terms("unrelated phrase") == []


@pytest.fixture
def cloud_config(monkeypatch):
    settings = get_settings()
    for name in ("embedding", "rerank"):
        monkeypatch.setattr(settings, f"cloud_{name}_base_url", "https://rag.example/v1/")
        monkeypatch.setattr(settings, f"cloud_{name}_api_key", "test-key")
    return settings


def _respond(method, url, **kwargs):
    payload = kwargs.pop("payload", None)
    return httpx.Response(request=httpx.Request(method, url), json=payload, **kwargs)


def test_cloud_http_uses_bounded_timeout_and_validates_order(monkeypatch, cloud_config):
    def post(url, *, json, headers, timeout):
        assert headers == {"Authorization": "Bearer test-key"}
        assert 0 < timeout <= 4.0
        if str(url).endswith("/v1/rerank"):
            assert json == {"model": cloud_config.cloud_rerank_model, "query": "query", "documents": ["a", "b"]}
            return _respond("POST", url, status_code=200, payload={
                "results": [{"index": 0, "relevance_score": 0.2}, {"index": 1, "relevance_score": 0.8}],
            })
        assert str(url).endswith("/v1/embeddings")
        assert json == {"model": cloud_config.cloud_embedding_model, "input": ["a", "b"]}
        return _respond("POST", url, status_code=200, payload={
            "data": [{"index": 1, "embedding": [1, 2]}, {"index": 0, "embedding": [3, 4]}],
        })

    monkeypatch.setattr(httpx, "post", post)
    assert cloud_rerank.rerank_with_cloud_api("query", ["a", "b"]) == [1, 0]
    assert cloud_rerank.embed_with_cloud_api(["a", "b"]) == [[3, 4], [1, 2]]


@pytest.mark.parametrize("failure", ["timeout", "http", "malformed"])
def test_cloud_http_failure_degrades(monkeypatch, cloud_config, failure):
    def post(url, **kwargs):
        if failure == "timeout":
            raise httpx.ReadTimeout("slow")
        if failure == "http":
            return _respond("POST", url, status_code=503, payload={})
        return _respond("POST", url, status_code=200, payload={"results": [{"index": 99}], "data": []})

    monkeypatch.setattr(httpx, "post", post)
    assert cloud_rerank.rerank_with_cloud_api("query", ["a"]) is None
    assert cloud_rerank.embed_with_cloud_api(["a"]) is None


def _add_material(session, identifier, title, body, user="local"):
    doc_id = f"doc-{identifier}"
    session.add(Document(
        id=doc_id, user_id=user, title=title, source_type="text", status="ready", content_clean=body,
    ))
    session.flush()
    session.add(Chunk(id=identifier, document_id=doc_id, user_id=user, ordinal=1,
                      text=body, heading="数列", locator="p.2#1"))
    session.flush()
    session.execute(text("INSERT INTO chunk_fts (chunk_id, document_id, text, heading) VALUES (:id,:doc,:text,:head)"),
                    {"id": identifier, "doc": doc_id, "text": body, "head": "数列"})


def test_fts_expands_terms_without_cloud(db_session, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "cloud_embedding_api_key", "")
    monkeypatch.setattr(settings, "cloud_rerank_api_key", "")
    monkeypatch.setattr(httpx, "post", pytest.fail)
    _add_material(db_session, "taylor", "级数", "泰勒公式描述函数近似。")
    hits = retrieval.retrieve(db_session, "Taylor approximation")
    assert [hit.chunk.id for hit in hits] == ["taylor"]
    assert hits[0].source()["text"] == "[数列 | P.2]\n泰勒公式描述函数近似。"


def test_retrieval_cloud_reorders_scoped_candidates_and_falls_back(db_session, monkeypatch, cloud_config):
    cloud_config.cloud_embedding_api_key = ""
    _add_material(db_session, "preferred", "第一份", "Taylor Taylor Taylor")
    _add_material(db_session, "other", "第二份", "A bound for Taylor expansion")
    _add_material(db_session, "private", "另一用户", "Taylor", user="someone-else")
    _add_material(db_session, "solution", "答案", "Taylor solution")
    monkeypatch.setattr(cloud_config, "cloud_rerank_api_key", "")
    baseline = retrieval.retrieve(db_session, "Taylor", k=1, safe_chunks_only=True)
    assert [hit.chunk.id for hit in baseline] == ["preferred"]

    def post(url, *, json, **kwargs):
        assert len(json["documents"]) == 2
        assert "solution" not in " ".join(json["documents"])
        winner = next(i for i, doc in enumerate(json["documents"]) if "bound" in doc)
        return _respond("POST", url, status_code=200, payload={
            "results": [{"index": winner, "relevance_score": 1}, {"index": 1 - winner, "relevance_score": 0}],
        })

    monkeypatch.setattr(cloud_config, "cloud_rerank_api_key", "test-key")
    monkeypatch.setattr(httpx, "post", post)
    assert [hit.chunk.id for hit in retrieval.retrieve(
        db_session, "Taylor", k=1, safe_chunks_only=True,
    )] == ["other"]

    def timeout(*args, **kwargs):
        raise httpx.ConnectTimeout("slow")

    monkeypatch.setattr(httpx, "post", timeout)
    after_failure = retrieval.retrieve(db_session, "Taylor", k=1, safe_chunks_only=True)
    assert [(hit.chunk.id, hit.score) for hit in after_failure] == [(hit.chunk.id, hit.score) for hit in baseline]


def test_cloud_embedding_seeds_search_without_lexical_matches(db_session, monkeypatch, cloud_config):
    monkeypatch.setattr(cloud_config, "cloud_rerank_api_key", "")
    _add_material(db_session, "basic", "基础", "基础内容。")
    _add_material(db_session, "calculus", "微积分", "函数求导的微积分内容。")

    def post(url, *, json, **kwargs):
        return _respond("POST", url, status_code=200, payload={"data": [
            {"index": i, "embedding": [1, 0] if i == 0 or "微积分" in value else [0, 1]}
            for i, value in enumerate(json["input"])
        ]})

    monkeypatch.setattr(httpx, "post", post)
    assert [hit.chunk.id for hit in retrieval.retrieve(db_session, "derivative", k=1)] == ["calculus"]


@pytest.fixture
def without_tavily(monkeypatch):
    monkeypatch.setattr(websearch, "resolve_effective_llm_config",
                        lambda: SimpleNamespace(tavily_api_key=""))


def test_zero_key_wikipedia_and_arxiv(monkeypatch, without_tavily):
    calls = []

    def get(url, *, params, timeout, **kwargs):
        calls.append(url)
        assert 0 < timeout <= 1
        if url.startswith("https://zh.wikipedia"):
            assert params["q"] == "傅里叶 Fourier"
            return _respond("GET", url, status_code=200, payload={"pages": [
                {"key": "傅里叶变换", "title": "傅里叶变换", "excerpt": "<span>Fourier</span> transform"},
            ]})
        if url.startswith("https://en.wikipedia"):
            raise httpx.ConnectError("unavailable")
        assert url == "https://export.arxiv.org/api/query"
        assert 'all:"Fourier"' in params["search_query"]
        return httpx.Response(200, request=httpx.Request("GET", url), content=b"""
            <feed xmlns="http://www.w3.org/2005/Atom">
              <entry><id>http://arxiv.org/abs/2401.12345</id><title>Fourier methods</title>
              <summary>A useful abstract.</summary></entry>
            </feed>
        """)

    monkeypatch.setattr(httpx, "get", get)
    results = websearch.search_for_chat("傅里叶 Fourier", max_results=2, timeout=1)
    assert len(calls) == 3
    assert [item["title"] for item in results] == ["傅里叶变换", "Fourier methods"]
    assert all(set(item) == {"title", "url", "snippet", "score"} for item in results)
    assert results[0]["snippet"] == "Fourier transform"
    assert results[1]["url"] == "https://arxiv.org/abs/2401.12345"


def test_zero_key_crossref_and_total_provider_failure(monkeypatch, without_tavily):
    def get(url, **kwargs):
        if not url.startswith("https://api.crossref"):
            raise httpx.ConnectError("unavailable")
        return _respond("GET", url, status_code=200, payload={"message": {"items": [
            {"DOI": "10.1234/example", "title": ["Public source"]},
        ]}})

    monkeypatch.setattr(httpx, "get", get)
    assert websearch.search_web("query")[0]["url"] == "https://doi.org/10.1234/example"

    def timeout(*args, **kwargs):
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(httpx, "get", timeout)
    with pytest.raises(websearch.WebSearchError) as failure:
        websearch.search_for_chat("query")
    assert failure.value.timed_out
    assert isinstance(failure.value.__cause__, websearch.SearchError)


def test_zero_key_search_reaches_public_web_endpoint(client, monkeypatch, without_tavily):
    def get(url, **kwargs):
        assert ".wikipedia.org/" in url
        pages = [{"key": "Mandarin_orange", "title": "Mandarin orange", "excerpt": "A citrus fruit."}]
        return _respond("GET", url, status_code=200, payload={
            "pages": pages if url.startswith("https://en.") else [],
        })

    monkeypatch.setattr(httpx, "get", get)
    response = client.post("/api/search/web", json={"query": "mandarin orange", "max_results": 2})
    assert response.status_code == 200
    assert response.json() == {"results": [{
        "title": "Mandarin orange", "url": "https://en.wikipedia.org/wiki/Mandarin_orange",
        "snippet": "A citrus fruit.", "score": 1.0,
    }]}
