import builtins

from fastapi.testclient import TestClient
import httpx
import numpy as np
import pytest
from sqlalchemy import select

from app.config import get_settings
from app.main import create_app
from app.models import Chunk
from app.services import embeddings
from app.services.retrieval import retrieve


def test_missing_tavily(client):
    response = client.post("/api/search/web", json={"query": "材料力学"})
    assert response.status_code == 503
    assert "tavily.com" in response.json()["detail"]


def test_tavily_payload_and_mapping(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "tavily_api_key", "测试密钥")

    def post(url, **kwargs):
        assert url == "https://api.tavily.com/search"
        assert kwargs == {"json": {"api_key": "测试密钥", "query": "材料力学", "max_results": 2,
                                   "search_depth": "basic"}, "timeout": 20}
        return httpx.Response(200, json={"results": [
            {"title": "资料", "url": "https://example.com", "content": "摘要", "score": 0.9}
        ]}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    response = client.post("/api/search/web", json={"query": "材料力学", "max_results": 2})
    assert response.status_code == 200
    assert response.json() == {"results": [{"title": "资料", "url": "https://example.com", "snippet": "摘要", "score": 0.9}]}


def test_arxiv_atom_parsing(client, monkeypatch):
    def get(url, **kwargs):
        assert url == "http://export.arxiv.org/api/query"
        assert kwargs["params"] == {"search_query": "all:elasticity", "start": 0, "max_results": 5}
        xml = '''<feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <id>http://arxiv.org/abs/1234.5678v1</id><title>Elasticity\n theory</title>
        <author><name>张三</name></author><author><name>李四</name></author>
        <summary>Abstract text</summary><published>2026-01-01T00:00:00Z</published>
        <link title="pdf" href="https://arxiv.org/pdf/1234.5678v1" />
        </entry></feed>'''
        return httpx.Response(200, content=xml.encode(), request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    response = client.post("/api/search/arxiv", json={"query": "elasticity"})
    assert response.status_code == 200, response.text
    result = response.json()["results"][0]
    assert result["title"] == "Elasticity theory" and result["authors"] == ["张三", "李四"]
    assert result["pdf_url"] == "https://arxiv.org/pdf/1234.5678v1"
    assert set(result) == {"title", "authors", "summary", "pdf_url", "abs_url", "published"}


def test_network_errors_become_chinese_502(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "tavily_api_key", "测试密钥")

    def fail(*args, **kwargs):
        raise httpx.ReadTimeout("模拟超时")

    monkeypatch.setattr(httpx, "get", fail)
    monkeypatch.setattr(httpx, "post", fail)
    for path in ("web", "arxiv"):
        response = client.post(f"/api/search/{path}", json={"query": "test"})
        assert response.status_code == 502 and "失败" in response.json()["detail"]


def test_health_stats_cors_and_validation(client):
    from app.main import app as fastapi_app

    health = client.get("/api/health").json()
    assert health == {"status": "ok", "version": fastapi_app.version,
                      "llm": {"configured": False, "model": "deepseek-chat"},
                      "search": {"tavily_configured": False},
                      "embeddings": {"mode": "fts5", "model": "BAAI/bge-small-zh-v1.5"}}
    assert client.get("/api/stats").json() == {"documents": 0, "chunks": 0, "quizzes": 0, "review_due": 0, "cards": 0, "subjects": 0}
    response = client.options("/api/documents", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    response = client.post("/api/quizzes/generate", json={"count": 0})
    assert response.status_code == 422 and isinstance(response.json()["detail"], str)
    assert "请求参数" in response.json()["detail"]
    assert client.get("/api/missing").json() == {"detail": "未找到指定资源"}


@pytest.mark.parametrize("query", ["应力集中", "应力", '应力集中" OR (*)', "应力集中，胡克定律", "'%;()"])
def test_fts_queries_safe_and_scoped(document, db_session, query):
    hits = retrieve(db_session, query)
    if query != "'%;()":
        assert hits and hits[0].chunk.document_id == document["id"]
        assert hits[0].document_title == document["title"]
        assert hits[0].score > 0
    assert retrieve(db_session, query, ["不存在"]) == []


def test_vector_only_and_fusion(document, db_session, monkeypatch):
    chunks = db_session.scalars(select(Chunk).order_by(Chunk.ordinal)).all()
    for index, chunk in enumerate(chunks):
        chunk.embedding = np.array([1, index / 10], dtype=np.float32).tobytes()
    db_session.commit()
    monkeypatch.setattr(embeddings, "is_available", lambda: True)
    monkeypatch.setattr(embeddings, "embed", lambda texts: [np.array([1, 0], dtype=np.float32).tobytes()])
    hits = retrieve(db_session, "没有关键词")
    assert hits[0].chunk.id == chunks[0].id and len(hits) == len(chunks)
    fused = retrieve(db_session, "应力集中")
    assert fused[0].score > 1 / 61


def test_embeddings_missing_import_is_cached(monkeypatch):
    monkeypatch.setattr(get_settings(), "embeddings", "auto")
    monkeypatch.setattr(embeddings, "_model", None)
    monkeypatch.setattr(embeddings, "_failed", False)
    original = builtins.__import__
    calls = []

    def import_module(name, *args, **kwargs):
        if name == "fastembed":
            calls.append(name)
            raise ImportError("模拟缺少依赖")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_module)
    assert not embeddings.is_available()
    assert not embeddings.is_available()
    assert embeddings.embed(["资料"]) is None
    assert calls == ["fastembed"]


def test_embedding_runtime_failure_degrades_to_fts(document, db_session, monkeypatch):
    class Broken:
        def embed(self, texts):
            raise RuntimeError("模拟模型计算失败")

    monkeypatch.setattr(get_settings(), "embeddings", "auto")
    monkeypatch.setattr(embeddings, "_model", Broken())
    monkeypatch.setattr(embeddings, "_failed", False)
    assert retrieve(db_session, "应力集中")
    assert embeddings._failed
    assert not embeddings.is_available()


def test_spa_fallback_excludes_api(client, tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>学习助手</html>", encoding="utf-8")
    (dist / "asset.js").write_text("console.log('ok')", encoding="utf-8")
    with TestClient(create_app(dist_dir=dist)) as spa:
        assert "学习助手" in spa.get("/study/documents/123").text
        assert spa.get("/asset.js").text == "console.log('ok')"
        assert spa.get("/api/no-such-route").status_code == 404
        assert spa.get("/api").status_code == 404
        assert spa.get("/api/health").status_code == 200


def test_user_isolation(client, document, monkeypatch):
    monkeypatch.setattr(get_settings(), "default_user_id", "another")
    assert client.get("/api/documents").json() == []
    assert client.get(f"/api/documents/{document['id']}").status_code == 404
    assert client.delete(f"/api/documents/{document['id']}").status_code == 404
    assert client.post("/api/chat/sessions", json={"document_ids": [document["id"]]}).status_code == 404
    assert client.get("/api/stats").json()["documents"] == 0
