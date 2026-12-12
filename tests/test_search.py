import builtins
from datetime import datetime

from fastapi.testclient import TestClient
import httpx
import numpy as np
import pytest
from sqlalchemy import select

from app.config import get_settings
from app.main import create_app
from app.models import Chunk, Course, Document, KnowledgePoint, LearningEvent, Question, Quiz, Subject
from app.services.materials import embeddings
from app.services.materials.retrieval import retrieve


def test_missing_tavily_uses_public_search(client, monkeypatch):
    def get(url, **kwargs):
        pages = [{"title": "城市公园", "key": "城市公园", "excerpt": "向公众开放的城市绿地。"}]
        assert kwargs["params"]["q"] == "城市公园"
        return httpx.Response(200, json={"pages": pages if url.startswith("https://zh.") else []},
                              request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    response = client.post("/api/search/web", json={"query": "城市公园"})
    assert response.status_code == 200, response.text
    (result,) = response.json()["results"]
    assert result["title"] == "城市公园"
    assert result["url"].startswith("https://zh.wikipedia.org/wiki/")


def test_tavily_payload_and_mapping(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "tavily_api_key", "测试密钥")
    summary = "材料发生弹性变形时，外力撤去后物体可以恢复到初始形状。"

    def post(url, **kwargs):
        assert url == "https://api.tavily.com/search"
        assert kwargs["json"] == {"api_key": "测试密钥", "query": "材料力学", "max_results": 2,
                                  "search_depth": "basic", "include_raw_content": True}
        assert 0 < kwargs["timeout"] <= 18.0
        return httpx.Response(200, json={"results": [
            {"title": "资料", "url": "https://example.com", "content": summary, "raw_content": summary * 30, "score": 0.9}
        ]}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    response = client.post("/api/search/web", json={"query": "材料力学", "max_results": 2})
    assert response.status_code == 200
    assert response.json() == {"results": [
        {"title": "资料", "url": "https://example.com", "snippet": summary, "score": 0.9},
    ]}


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
    health = client.get("/api/health").json()
    assert health == {"status": "ok", "db": "ok", "version": "v3.9",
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


@pytest.fixture
def searchable(db_session):
    subjects = {}
    for user in ("local", "other"):
        subject = Subject(user_id=user, name=f"{user} 数学")
        db_session.add(subject)
        db_session.flush()
        subjects[user] = subject.id
        document = Document(user_id=user, subject_id=subject.id, title="线性代数 Linear Algebra",
                            summary="向量空间与矩阵 Matrix 运算", source_type="text")
        point = KnowledgePoint(user_id=user, subject_id=subject.id, name="矩阵 Matrix",
                               summary="线性映射", detail="特征值 EigenValue 的推导", understanding_status="能跟做")
        course = Course(user_id=user, subject_id=subject.id, title="矩阵 Matrix 入门")
        db_session.add_all([document, point, course])
        db_session.flush()
        quiz = Quiz(user_id=user, title="代数自测", document_ids=[document.id])
        db_session.add(quiz)
        db_session.flush()
        question = Question(user_id=user, quiz_id=quiz.id, ordinal=1, type="short_answer",
                            stem="矩阵 Matrix 的秩是多少？", answer="2", source_document_id=document.id)
        db_session.add(question)
        for kind, day in (("note", 9), ("summary", 8), ("practice", 7)):
            db_session.add(LearningEvent(
                user_id=user, subject_id=subject.id, knowledge_point_id=point.id, kind=kind,
                created_at=datetime(2026, 11, day, 2),
                detail={"title": f"矩阵 {kind}", "content": {"text": "矩阵 Matrix 与特征值", "nested": ["中文笔记"]}},
            ))
    db_session.commit()
    return subjects


@pytest.mark.parametrize("kind,query", [
    ("documents", "linear"), ("documents", "向量空间"), ("knowledge", "矩阵"),
    ("knowledge", "线性映射"), ("knowledge", "eigenvalue"), ("quiz", "矩阵"),
    ("questions", "matrix"), ("courses", "matrix"), ("events", "中文笔记"), ("notes", "特征值"),
])
def test_search_types_and_fields(client, searchable, kind, query):
    response = client.get("/api/search", params={"q": query, "types": kind})
    assert response.status_code == 200, response.text
    rows = response.json()["results"]
    assert rows
    assert all(row["subject_id"] == searchable["local"] for row in rows)
    assert all(row["subject_name"] == "local 数学" for row in rows)
    expected_type = {"notes": "events", "questions": "quiz"}.get(kind, kind)
    assert {row["type"] for row in rows} == {expected_type}
    if expected_type == "knowledge":
        assert rows[0]["understanding_status"] == "能跟做"
    if expected_type == "quiz":
        assert rows[0]["quiz_id"]
    if expected_type == "events":
        assert all(row["created_at"].endswith("+00:00") for row in rows)
    if kind == "notes":
        assert {row["kind"] for row in rows} == {"note"}


def test_search_all_user_isolation_and_notes_deduplication(client, searchable, monkeypatch):
    for user in ("local", "other"):
        monkeypatch.setattr(get_settings(), "default_user_id", user)
        rows = client.get("/api/search", params={"q": "矩阵"}).json()["results"]
        assert len(rows) == 7
        assert {row["type"] for row in rows} == {"documents", "knowledge", "quiz", "courses", "events"}
        assert all(row["subject_id"] == searchable[user] for row in rows)
        assert len({(row["type"], row["id"]) for row in rows}) == len(rows)


@pytest.mark.parametrize("query", [None, "", "   ", "\n\t"])
def test_search_empty_query(client, query):
    assert client.get("/api/search", params={} if query is None else {"q": query}).status_code == 400


@pytest.mark.parametrize("limit", [0, -1, 101, "bad", ""])
def test_search_invalid_limit(client, limit):
    assert client.get("/api/search", params={"q": "矩阵", "limit": limit}).status_code == 422


@pytest.mark.parametrize("types", ["", "unknown", "documents,secret"])
def test_search_invalid_types(client, types):
    assert client.get("/api/search", params={"q": "矩阵", "types": types}).status_code == 400


def test_search_limit_per_type_and_relevance(client, db_session):
    for index in range(23):
        db_session.add(Document(title=f"z Matrix {index}", summary="", source_type="text"))
        db_session.add(Course(title=f"z Matrix {index}"))
    db_session.add_all([
        Document(title="Matrix", source_type="text"),
        Document(title="Matrix prefix", source_type="text"),
        Course(title="Matrix"), Course(title="Matrix prefix"),
    ])
    db_session.commit()
    rows = client.get("/api/search", params={"q": "matrix"}).json()["results"]
    assert len(rows) == 40
    assert [row["title"] for row in rows[:4]] == ["Matrix", "Matrix", "Matrix prefix", "Matrix prefix"]
    assert [row["type"] for row in rows[:4]] == ["documents", "courses", "documents", "courses"]
    limited = client.get("/api/search", params={"q": "matrix", "limit": 1}).json()["results"]
    assert len(limited) == 2
    assert all(row["title"] == "Matrix" for row in limited)


@pytest.mark.parametrize("query", ["矩阵", "MATRIX", "matrix", "mAtRiX", "中文", "笔记"])
def test_event_filters_unicode_and_case_insensitive(client, searchable, query):
    response = client.get("/api/learning/events", params={"q": query})
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 3
    assert all(row["subject_id"] == searchable["local"] for row in response.json()["items"])


def test_event_filter_combination_and_total(client, searchable, db_session):
    point = db_session.query(KnowledgePoint).filter_by(user_id="local").one()
    params = [("subject_id", searchable["local"]), ("since", "2026-11-08"), ("until", "2026-11-09"),
              ("kind", "note"), ("kind", "summary"), ("knowledge_point_id", point.id), ("q", "矩阵"), ("limit", "1")]
    response = client.get("/api/learning/events", params=params)
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 2
    assert [row["kind"] for row in response.json()["items"]] == ["note"]
    second = client.get("/api/learning/events", params=params + [("offset", "1")]).json()
    assert second["total"] == 2
    assert [row["kind"] for row in second["items"]] == ["summary"]
    assert client.get("/api/learning/events", params={"kind": "summary,practice"}).json()["total"] == 2
    for key, value in [("q", "missing"), ("subject_id", searchable["other"]), ("knowledge_point_id", "missing")]:
        assert client.get("/api/learning/events", params={key: value}).json() == {"items": [], "total": 0}


def test_event_filter_beijing_date_boundaries(client, db_session):
    stamps = [datetime(2026, 11, 7, 15, 59, 59), datetime(2026, 11, 7, 16),
              datetime(2026, 11, 8, 15, 59, 59), datetime(2026, 11, 8, 16)]
    for stamp in stamps:
        db_session.add(LearningEvent(kind="note", detail={"text": "边界"}, created_at=stamp))
    db_session.commit()
    response = client.get("/api/learning/events", params={"since": "2026-11-08", "until": "2026-11-08"}).json()
    assert response["total"] == 2
    assert {row["created_at"] for row in response["items"]} == {"2026-11-07T16:00:00+00:00", "2026-11-08T15:59:59+00:00"}


@pytest.mark.parametrize("params,status", [
    ({"since": "bad"}, 422), ({"until": "2026-02-30"}, 422),
    ({"since": "2026-11-09", "until": "2026-11-08"}, 400),
    ({"kind": "unknown"}, 400), ({"kind": ""}, 400), ({"limit": 0}, 422), ({"offset": -1}, 422),
])
def test_event_filter_validation(client, params, status):
    assert client.get("/api/learning/events", params=params).status_code == status


@pytest.mark.parametrize("query", ["100%", "a_b", "' OR 1=1 --", "Straße"])
def test_search_literal_patterns_and_unicode_casefold(client, db_session, query):
    db_session.add(Document(title=query, source_type="text"))
    db_session.add(Document(title="unrelated", source_type="text"))
    db_session.add(LearningEvent(kind="note", detail={"text": query}))
    db_session.commit()
    rows = client.get("/api/search", params={"q": query.upper()}).json()["results"]
    assert len(rows) == 2
    assert client.get("/api/learning/events", params={"q": query.upper()}).json()["total"] == 1


def test_question_fallback_subject_and_foreign_metadata(client, searchable, db_session):
    question = db_session.query(Question).filter_by(user_id="local").one()
    question.source_document_id = None
    db_session.commit()
    row = client.get("/api/search", params={"q": "matrix", "types": "quiz"}).json()["results"][0]
    assert row["subject_id"] == searchable["local"]
    document = db_session.query(Document).filter_by(user_id="local").one()
    document.subject_id = searchable["other"]
    db_session.commit()
    row = client.get("/api/search", params={"q": "linear", "types": "documents"}).json()["results"][0]
    assert row["subject_name"] is None
    assert row["subject_id"] is None
