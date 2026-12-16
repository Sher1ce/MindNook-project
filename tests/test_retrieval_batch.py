import numpy as np
import pytest
from sqlalchemy import event, text

from app.models import Chunk, Document, Subject
from app.services.materials import retrieval
from app.services.wisdom import wisdom_router
from app.models.wisdom_models import WisdomNode, WisdomNodeSkill, WisdomSubskill


def _add_chunk(session, document, identifier, ordinal, content, **options):
    chunk = Chunk(id=identifier, document_id=document.id, ordinal=ordinal, text=content, **options)
    session.add(chunk)
    session.execute(text(
        "INSERT INTO chunk_fts(text, heading, locator, chunk_id, document_id) "
        "VALUES (:content, '', '', :identifier, :document_id)"
    ), {"content": content, "identifier": identifier, "document_id": document.id})
    return chunk


def _signature(hits):
    return [(hit.chunk.id, hit.document_title, hit.score) for hit in hits]


@pytest.mark.parametrize("with_vectors", [False, True])
def test_batch_reads_candidates_once_and_preserves_query_rankings(db_session, monkeypatch, with_vectors):
    doc = Document(title="Notes", source_type="text", status="ready")
    db_session.add(doc)
    db_session.flush()
    vector = np.array([1, 0], dtype=np.float32).tobytes()
    _add_chunk(db_session, doc, "background", 1, "unmatched text", embedding=vector)
    _add_chunk(db_session, doc, "alpha", 2, "alpha topic", embedding=vector)
    _add_chunk(db_session, doc, "beta", 3, "beta topic", embedding=vector)
    _add_chunk(db_session, doc, "xy", 4, "xy topic", embedding=vector)
    db_session.commit()

    embed_calls = []

    def embed(queries):
        embed_calls.append(queries)
        return [vector] * len(queries)

    monkeypatch.setattr(retrieval.embeddings, "is_available", lambda: with_vectors)
    monkeypatch.setattr(retrieval.embeddings, "embed", embed)
    monkeypatch.setattr(retrieval, "VECTOR_BATCH_SIZE", 2)
    queries = ["alpha", "beta", "xy"]
    expected = [_signature(retrieval.retrieve(db_session, query, [doc.id])) for query in queries]
    embed_calls.clear()

    reads = []

    def trace(_conn, _cursor, sql, _params, _ctx, _many):
        reads.append(sql)

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", trace)
    try:
        hits = retrieval.retrieve_many(db_session, queries, [doc.id])
    finally:
        event.remove(engine, "before_cursor_execute", trace)

    assert [_signature(group) for group in hits] == expected
    assert [[hit.chunk.id for hit in group] for group in hits] == [
        [query] + [key for key in ("xy", "beta", "background", "alpha") if key != query]
        if with_vectors else [query] for query in queries
    ]
    assert sum(sql.startswith("SELECT chunks.document_id, chunks.ordinal, chunks.text") for sql in reads) == 1
    assert sum("chunks.embedding IS NOT NULL" in sql for sql in reads) == int(with_vectors)
    assert embed_calls == ([queries] if with_vectors else [])


def test_batch_preserves_section_priority_and_scope(db_session):
    doc = Document(title="Notes", source_type="text", status="ready")
    db_session.add(doc)
    db_session.flush()
    _add_chunk(db_session, doc, "unsafe-section", 1, "solution: secret", section_id="2.3")
    _add_chunk(db_session, doc, "first-section", 2, "first concept", section_id="2.3")
    _add_chunk(db_session, doc, "second-section", 3, "second concept", section_id="3.4")
    db_session.commit()
    queries = ["2.3", "3.4", "!!!"]
    options = dict(k=1, strict_document_scope=True, safe_chunks_only=True)
    hits = retrieval.retrieve_many(db_session, queries, [doc.id], **options)
    assert [[hit.chunk.id for hit in group] for group in hits] == [["first-section"], ["second-section"], []]
    assert [_signature(group) for group in hits] == [
        _signature(retrieval.retrieve(db_session, query, [doc.id], **options)) for query in queries
    ]
    assert retrieval.retrieve_many(db_session, queries, [], **options) == [[], [], []]
    assert retrieval.retrieve_many(db_session, queries, [doc.id], section_filter="invalid", **options) == [[], [], []]


@pytest.mark.parametrize("replace_retrieve", [False, True])
def test_wisdom_multiterm_batch_and_mock_fallback(db_session, monkeypatch, replace_retrieve):
    subject = Subject(name="Mathematics")
    db_session.add(subject)
    db_session.flush()
    allowed = Document(title="Allowed notes", subject_id=subject.id, source_type="text", status="ready")
    excluded = Document(title="Excluded notes", subject_id=subject.id, source_type="text", status="ready")
    answer_key = Document(title="Private material", subject_id=subject.id, source_type="text",
                          status="ready", doc_role="answer_key")
    node = WisdomNode(subject_id=subject.id, node_key="matrix", title="matrix")
    skill = WisdomSubskill(subject_id=subject.id, operation="rank", canonical_key="matrix:rank",
                           title="Rank", condition_desc="pivot")
    db_session.add_all([allowed, excluded, answer_key, node, skill])
    db_session.flush()
    db_session.add(WisdomNodeSkill(node_id=node.id, sub_skill_id=skill.id))
    _add_chunk(db_session, allowed, "allowed", 1, "matrix pivot")
    _add_chunk(db_session, allowed, "unsafe", 2, "solution matrix pivot")
    _add_chunk(db_session, excluded, "outside", 1, "matrix pivot")
    _add_chunk(db_session, answer_key, "answer-key", 1, "matrix pivot")
    db_session.commit()

    calls = []

    def batch(db, queries, scope, **options):
        assert not replace_retrieve
        calls.append(queries)
        assert set(scope) == {allowed.id, answer_key.id}
        assert options["strict_document_scope"] and options["safe_chunks_only"]
        return retrieval.retrieve_many(db, queries, scope, **options)

    def single(db, query, scope, **options):
        calls.append(query)
        assert options["strict_document_scope"] and options["safe_chunks_only"]
        return retrieval.retrieve(db, query, scope, **options)

    monkeypatch.setattr(wisdom_router, "retrieve_many", batch)
    if replace_retrieve:
        monkeypatch.setattr(wisdom_router, "retrieve", single)
    queries = ["matrix examples", "matrix", "pivot"]
    result = wisdom_router.route_wisdom(
        db_session, "local", queries[0], subject_id=subject.id, is_assessment_locked=True,
        explicit_doc_ids=[allowed.id, answer_key.id], allow_answer_reveal=True,
    )
    assert calls == (queries if replace_retrieve else [queries])
    assert result.scope_kind == "restricted"
    assert [hit.chunk.id for hit in result.hits] == ["allowed"]
