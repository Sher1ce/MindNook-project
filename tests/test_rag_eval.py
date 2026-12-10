"""Deterministic retrieval evaluation against a small, labeled SQLite corpus."""

import logging
from statistics import mean

import pytest
from sqlalchemy import func, select, text

from app.models import Chunk, Document
from app.services.agent import research
from app.services.materials import documents, retrieval
from app.services.materials.chunking import Chunk as ParsedChunk, expand_parent_window
from app.services.platform.auth_context import bind_user_context


# Each entry is short enough to become one chunk. Labels stay stable across new DBs.
CORPUS = {
    "taylor-definition": "泰勒展开用导数在展开点处的值构造局部多项式近似。",
    "taylor-error": "泰勒展开的余项描述截断误差，可用高阶导数给出上界。",
    "lhopital": "洛必达法则适用于满足条件的零比零或无穷比无穷未定式。",
    "formula": "公式（2．3）给出梯形积分近似：区间长度乘以两端函数值的平均值。",
    "formula-neighbor": "公式 2.30 给出复合辛普森积分表达式，涉及等距节点。",
    "section": "积分方法小节包含换元积分与分部积分的前提。",
    "section-decoy": "本页例题算出的积分结果为 2.3 平方单位。",
    "binary-search": "二分查找每轮缩小一半有序区间。循环不变量保证目标仍位于待查区间内。",
    "binary-tree": "二叉树层序遍历按层访问节点，通常通过先进先出队列实现。",
}
# The formula and section queries deliberately share a number. The final Chinese
# question has no verbatim full-string match and exercises trigram fallback.
GOLD = (
    ("Taylor 展开", {"taylor-definition", "taylor-error"}),
    ("什么时候可以用罗必达法则", {"lhopital"}),
    ("公式 2.3 是什么", {"formula"}),
    ("2.3", {"section"}),
    ("二分查找如何维持循环不变量", {"binary-search"}),
)
K = 3


def _ingest(client, title, content):
    response = client.post("/api/documents/text", json={"title": title, "text": content, "auto_classify": False})
    assert response.status_code == 200 and response.json()["status"] == "ready", response.text
    return response.json()["id"]


def _metrics(ranked, relevant):
    """Measure recall, rank-weighted context precision and reciprocal rank at K."""
    positions = [rank for rank, label in enumerate(ranked, 1) if label in relevant]
    return (
        len(set(ranked) & relevant) / len(relevant),
        mean(index / rank for index, rank in enumerate(positions, 1)) if positions else 0,
        1 / positions[0] if positions else 0,
    )


def test_rag_golden_retrieval_metrics(client, db_session, caplog, record_property):
    ids = {label: _ingest(client, label, content) for label, content in CORPUS.items()}
    section = db_session.scalar(select(Chunk).where(Chunk.document_id == ids["section"]))
    section.section_id = "2.3"
    db_session.commit()

    labels = {document_id: label for label, document_id in ids.items()}
    queries = [query for query, _ in GOLD]
    with caplog.at_level(logging.DEBUG, logger=retrieval.__name__):
        batches = retrieval.retrieve_many(db_session, queries, list(ids.values()), k=K,
                                          strict_document_scope=True, cloud_allowed=False)
    by_query = {}
    for (query, relevant), hits in zip(GOLD, batches, strict=True):
        ranked = [labels[hit.chunk.document_id] for hit in hits]
        assert len(ranked) == len(set(ranked)), (query, ranked)
        by_query[query] = _metrics(ranked, relevant)
        assert by_query[query][0] == 1.0, (query, ranked, relevant)

    recall, context_precision, mrr = map(mean, zip(*by_query.values(), strict=True))
    for name, value in (("recall_at_3", recall), ("context_precision_at_3", context_precision), ("mrr_at_3", mrr)):
        record_property(name, value)
    assert batches[2][0].chunk.document_id == ids["formula"]
    assert recall == 1.0
    assert context_precision >= 0.9 and mrr >= 0.9, by_query
    metrics = [record.retrieval_metrics for record in caplog.records if hasattr(record, "retrieval_metrics")]
    assert len(metrics) == len(GOLD)
    for row, hits in zip(metrics, batches, strict=True):
        assert row["candidates"] >= row["hits"] == len(hits)
        assert row["keyword_hits"] >= 0 and row["vector_hits"] == 0 and row["rerank"] == "skipped"
        assert row["elapsed_ms"] >= 0 and row["batch_size"] == len(GOLD)
    assert all(query not in caplog.text for query in queries)


@pytest.mark.parametrize("query", ["矩阵主元", "", "2.3", "公式 2.3"])
def test_rag_strict_scope_and_hidden_answers(db_session, query):
    specs = [
        ("allowed", {}, "矩阵主元 2.3 的定义与判定条件。"),
        ("out-of-scope", {}, "矩阵主元 2.3 的公开材料。"),
        ("foreign", {"user_id": "another"}, "矩阵主元 2.3 的其他用户内容。"),
        ("answer-role", {"doc_role": "answer_key"}, "矩阵主元 2.3 SECRET_ROLE"),
        ("answer-title", {"title": "参考答案"}, "矩阵主元 2.3 SECRET_TITLE"),
        ("answer-file", {"filename": "matrix-answer-key.txt"}, "矩阵主元 2.3 SECRET_FILE"),
        ("answer-tag", {"tags": ["答疑", "answer"]}, "矩阵主元 2.3 SECRET_TAG"),
        ("answer-block", {}, "## 参考答案：\n矩阵主元 2.3 SECRET_BLOCK"),
    ]
    for identifier, overrides, content in specs:
        data = {"id": identifier, "user_id": "local", "title": "矩阵讲义", "source_type": "text"}
        doc = Document(**(data | overrides))
        documents.save_and_index(db_session, doc, content.encode(), ".txt")
        for chunk in db_session.scalars(select(Chunk).where(Chunk.document_id == identifier)):
            chunk.section_id = "2.3"
    db_session.commit()

    opts = {"strict_document_scope": True, "cloud_allowed": False, "k": 20, "user_id": "local"}
    allowed = [identifier for identifier, _, _ in specs if identifier != "out-of-scope"]
    hidden = retrieval.retrieve(db_session, query, allowed, include_answer_keys=False, **opts)
    assert [hit.chunk.document_id for hit in hidden] == ["allowed"]
    assert all("SECRET" not in repr(hit.source()) for hit in hidden)
    revealed = retrieval.retrieve(db_session, query, allowed, include_answer_keys=True, **opts)
    assert {hit.chunk.document_id for hit in revealed} == set(allowed) - {"foreign"}
    assert not retrieval.retrieve(db_session, query, [], **opts)
    assert not retrieval.retrieve(db_session, query, None, **opts)
    assert not retrieval.retrieve(db_session, query, ["foreign"], **opts)
    assert [hit.chunk.document_id for hit in retrieval.retrieve(
        db_session, query, allowed, **(opts | {"user_id": "another"}),
    )] == ["foreign"]


def test_rag_expands_theorem_context_within_the_section_and_user_scope(db_session):
    doc = Document(id="theorem", user_id="local", title="微积分讲义", source_type="text")
    db_session.add(doc)
    db_session.flush()
    paragraphs = [
        ("4.1", "前置条件：函数在闭区间连续，在开区间可导。"),
        ("4.1", "定理：拉格朗日中值定理给出割线斜率与某点切线斜率的关系。"),
        ("4.1", "证明：构造两端取值相等的辅助函数并应用罗尔定理。"),
        ("4.1", "## 参考答案：\nSECRET_NEIGHBOR"),
        ("4.2", "下一节：积分的几何意义。"),
    ]
    pieces = [ParsedChunk(body, section, f"p.{10 + index}#{index}", index, section)
              for index, (section, body) in enumerate(paragraphs, 1)]
    content = "\n\n".join(piece.text for piece in pieces)
    prepared = documents.PreparedIndex([], pieces, [], content, {}, len(content))
    assert documents.index_document(db_session, doc, commit=False, prepared=prepared).status == "ready"
    assert expand_parent_window(pieces, ordinal=2) == pieces[:3]
    assert expand_parent_window(pieces, ordinal=4) == pieces[2:4]

    options = {"document_ids": [doc.id], "strict_document_scope": True, "cloud_allowed": False, "k": 1}
    hit, = retrieval.retrieve(db_session, "拉格朗日中值定理", **options)
    assert hit.chunk.ordinal == 2
    assert hit.source()["parent_context"] == f"[p.11#1]\n{pieces[0].text}\n\n[p.13#3]\n{pieces[2].text}"

    proof, = retrieval.retrieve(db_session, "辅助函数", **options)
    assert proof.chunk.ordinal == 3
    assert "SECRET_NEIGHBOR" not in repr(proof.source())
    visible, = retrieval.retrieve(db_session, "辅助函数", include_answer_keys=True, **options)
    assert "SECRET_NEIGHBOR" in visible.source()["parent_context"]

    # Even a neighbor linked to the right document through inconsistent legacy data must stay private.
    db_session.scalar(select(Chunk).where(Chunk.document_id == doc.id, Chunk.ordinal == 1)).user_id = "another"
    db_session.flush()
    scoped, = retrieval.retrieve(db_session, "拉格朗日中值定理", **options)
    assert scoped.source()["parent_context"] == f"[p.13#3]\n{pieces[2].text}"


def test_duplicate_ingest_and_unchanged_reindex_repair_the_index(client, db_session):
    body = "链式法则要求把外函数在内函数值处的导数与内函数导数相乘。"
    document_id = _ingest(client, "链式法则", body)
    doc = db_session.get(Document, document_id)
    doc.upload_hash = None  # Simulate an upload from before the hash migration.
    db_session.commit()
    assert _ingest(client, "再传一次", body) == document_id
    assert db_session.scalar(select(func.count()).select_from(Document)) == 1

    with bind_user_context("other"):
        foreign = documents.new_document(db_session, title="链式法则", source_type="text")
        documents.save_and_index(db_session, foreign, body.encode(), ".txt", deduplicate=True)
    assert foreign.id != document_id and foreign.user_id == "other"

    chunk = db_session.scalar(select(Chunk).where(Chunk.document_id == document_id))
    db_session.execute(text(
        "INSERT INTO chunk_fts(text,heading,locator,chunk_id,document_id) "
        "SELECT text,heading,locator,chunk_id,'stale-document' FROM chunk_fts WHERE chunk_id=:id"
    ), {"id": chunk.id})
    db_session.commit()
    for _ in range(2):
        response = client.post(f"/api/documents/{document_id}/reindex")
        assert response.status_code == 200 and response.json()["status"] == "ready", response.text
    assert list(db_session.scalars(select(Chunk.id).where(Chunk.document_id == document_id))) == [chunk.id]
    assert db_session.execute(text("SELECT document_id FROM chunk_fts WHERE chunk_id=:id"),
                              {"id": chunk.id}).scalars().all() == [document_id]


def test_research_logs_local_counts_without_query_or_excerpts(client, db_session, caplog):
    query = "离散余弦变换"
    doc_id = _ingest(client, "变换讲义", f"{query}可以将信号表示为不同频率余弦分量的加权和。")
    plan = research.Plan(session_id=None, question=query, document_ids=[doc_id], web_search="off")
    with caplog.at_level(logging.DEBUG, logger=research.__name__):
        assert list(research.run(db_session, plan))[-1]["stage"] == "generate"
    record, = [record for record in caplog.records if hasattr(record, "research_metrics")]
    assert record.research_metrics["stage"] == "local"
    assert record.research_metrics["hits"] == 1
    assert record.research_metrics["elapsed_ms"] >= 0
    assert query not in record.getMessage()
