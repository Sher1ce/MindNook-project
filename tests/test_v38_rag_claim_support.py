"""Human-labeled citation checks for the calculus pilot.

These fixtures assess the evidence returned by retrieval and citation
projection. They do not estimate factual accuracy of live model responses.
"""

from sqlalchemy import select

from app.models import Chunk, Document
from app.services.agent import research
from app.services.materials import documents, retrieval
from app.services.materials.chunking import Chunk as ParsedChunk


def test_calculus_claim_citations_keep_conditions_and_reject_foreign_handles(db_session):
    document = Document(id="v38-calculus", user_id="local", title="微积分试点讲义", source_type="text")
    db_session.add(document)
    db_session.flush()
    pieces = [
        ParsedChunk("适用条件：函数在区间内可导且导数始终为正。", "单调性", "p.12#1", 1, "2.1"),
        ParsedChunk("在这些条件下，利用中值定理可得函数在该区间上严格递增。", "单调性", "p.13#2", 2, "2.1"),
        ParsedChunk("反例：仅在某一个点的导数为正，不能确定函数在整个区间上单调。", "反例", "p.14#3", 3, "2.2"),
        ParsedChunk("## 参考答案：\nPRIVATE_PILOT_ANSWER", "反例", "p.15#4", 4, "2.2"),
    ]
    body = "\n\n".join(piece.text for piece in pieces)
    prepared = documents.PreparedIndex([], pieces, [], body, {}, len(body))
    documents.index_document(db_session, document, commit=False, prepared=prepared)
    opts = {"document_ids": [document.id], "strict_document_scope": True, "cloud_allowed": False, "k": 1}

    implication, = retrieval.retrieve(db_session, "中值定理 严格递增", **opts)
    assert implication.chunk.locator == "p.13#2"
    context = implication.source()["parent_context"]
    assert "[p.12#1]" in context and "导数始终为正" in context
    assert "某一个点" not in context

    counterexample, = retrieval.retrieve(db_session, "某一个点 整个区间 单调", **opts)
    assert counterexample.chunk.locator == "p.14#3"
    assert "PRIVATE_PILOT_ANSWER" not in repr(counterexample.source())

    plan = research.Plan(session_id=None, question="两条单调性论断的证据", document_ids=[document.id],
                         web_search="off", response_style="detailed")
    plan.hits = [implication, counterexample]
    projected, _ = research.citations(plan, "区间条件支持严格递增 [L1]，单点条件不足 [L2]。[L99]")
    assert [row["locator"] for row in projected] == ["p.13#2", "p.14#3"]
    assert all(row["document_id"] == document.id for row in projected)

    # With only the counterexample available, the withheld condition page cannot be cited.
    for chunk in db_session.scalars(select(Chunk).where(
        Chunk.document_id == document.id, Chunk.ordinal.in_([1, 2]),
    )):
        chunk.user_id = "another"
    db_session.flush()
    plan.hits = retrieval.retrieve(db_session, "某一个点 整个区间 单调", **opts)
    projected, _ = research.citations(plan, "资料不足以推出全区间单调 [L1]。[L2]")
    assert [row["locator"] for row in projected] == ["p.14#3"]
