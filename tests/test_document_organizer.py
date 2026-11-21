import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import NoSuchTableError

from app import db
from app.models import Chunk, Document, KnowledgePoint, KnowledgePointDocument, Subject
from app.services.retrieval import retrieve


def test_migrate_legacy_library_twice_with_fk(tmp_path):
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    with pytest.raises(NoSuchTableError):
        db.ensure_smart_library_columns(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE documents (id VARCHAR(36) PRIMARY KEY, title TEXT)")
        connection.exec_driver_sql("INSERT INTO documents VALUES ('a', 'original'), ('b', 'copy')")
    db.ensure_smart_library_columns(engine)
    db.ensure_smart_library_columns(engine)
    schema = inspect(engine)
    cols = {column["name"]: column for column in schema.get_columns("documents")}
    assert cols["doc_role"]["nullable"] and cols["doc_role"]["type"].length == 24
    assert any(key["referred_table"] == "documents" and key["constrained_columns"] == ["superseded_by"]
               for key in schema.get_foreign_keys("documents"))
    assert [index["column_names"] for index in schema.get_indexes("documents")] == [["superseded_by"]]
    with engine.begin() as connection:
        connection.exec_driver_sql("UPDATE documents SET superseded_by='a' WHERE id='b'")
        connection.exec_driver_sql("DELETE FROM documents WHERE id='a'")
        assert connection.exec_driver_sql("SELECT title, doc_role, superseded_by FROM documents").all() == [
            ("copy", None, None),
        ]
    engine.dispose()


def ingest(client, title, body, subject=None):
    response = client.post("/api/documents/text", json={"title": title, "text": body, "subject_id": subject})
    assert response.status_code == 200
    return response.json()["id"]


def merge(client, primary, *copies, **extra):
    return client.post("/api/documents/merge", json={
        "primary_id": primary, "duplicate_ids": copies, **extra,
    })


def test_cross_format_candidates_and_subject_isolation(client, db_session):
    subject = Subject(name="统计学")
    db_session.add(subject)
    db_session.commit()
    body = "# Sampling\n\nThe sample mean is an unbiased estimator under independent sampling."
    original = client.post("/api/documents/upload", files={"file": ("Notes.md", body.encode())},
                           data={"subject_id": subject.id})
    assert original.status_code == 200
    left = original.json()["id"]
    right = ingest(client, "Handout", body.replace("# ", ""), subject.id)
    near = ingest(client, "Revision", body.replace("unbiased", "consistent"), subject.id)
    foreign = Document(user_id="other", title="Other account", subject_id=subject.id,
                       source_type="pdf", status="ready", content_clean=body)
    db_session.add(foreign)
    db_session.commit()
    rows = client.get("/api/documents/duplicates/candidates", params={"subject_id": subject.id}).json()
    exact = next(row for row in rows["pairs"] if {row["left_id"], row["right_id"]} == {left, right})
    assert exact["exact_match"] and exact["left_coverage"] == exact["right_coverage"] == 1
    approximate = next(row for row in rows["pairs"] if {row["left_id"], row["right_id"]} == {left, near})
    assert not approximate["exact_match"] and 0.55 < approximate["jaccard_similarity"] < 1
    assert 0 < approximate["sequence_similarity"] < 1
    assert set(rows["clusters"][0]["document_ids"]) == {left, right, near}


def test_fold_hides_collections_and_unfold_preserves_links_and_fts(client, db_session):
    subject = Subject(name="信号处理")
    db_session.add(subject)
    db_session.commit()
    primary = ingest(client, "Syllabus", "Primary material stays visible.", subject.id)
    duplicate = ingest(client, "Handout", "专属指纹和 exclusivefoldword 保持可追溯。", subject.id)
    point = KnowledgePoint(name="采样", subject_id=subject.id)
    db_session.add(point)
    db_session.flush()
    db_session.add(KnowledgePointDocument(document_id=duplicate, knowledge_point_id=point.id))
    db_session.commit()
    chunk_ids = db_session.scalars(select(Chunk.id).where(Chunk.document_id == duplicate)).all()
    assert chunk_ids and retrieve(db_session, "exclusivefoldword", [duplicate])
    folded = merge(client, primary, duplicate, new_title="Syllabus archive")
    assert folded.status_code == 200
    assert folded.json()["primary"]["folded_count"] == 1
    assert folded.json()["primary"]["title"] == "Syllabus archive"
    assert merge(client, primary, duplicate).status_code == 200

    assert [row["id"] for row in client.get("/api/documents").json()] == [primary]
    all_rows = client.get("/api/documents", params={"include_superseded": True}).json()
    assert {row["id"] for row in all_rows} == {primary, duplicate}
    assert client.get(f"/api/documents/{duplicate}").json()["superseded_by"] == primary
    assert client.patch(f"/api/documents/{duplicate}", json={"subject_id": None}).status_code == 409
    assert client.get("/api/documents/scopes", params={"limit": 1}).json()[0]["document_id"] == primary
    for term in ("专属", "exclusivefoldword"):
        assert client.get("/api/documents/search", params={"q": term}).json() == []
        assert retrieve(db_session, term, [duplicate]) == []
    assert db_session.execute(text(
        "SELECT chunk_id FROM chunk_fts WHERE document_id=:id"), {"id": duplicate}).scalars().all() == chunk_ids
    assert db_session.scalar(select(KnowledgePointDocument.document_id).where(
        KnowledgePointDocument.document_id == duplicate)) == duplicate

    unfolded = client.post(f"/api/documents/{duplicate}/unfold")
    assert unfolded.status_code == 200 and unfolded.json()["superseded_by"] is None
    assert client.get("/api/documents/search", params={"q": "专属"}).json()[0]["document_id"] == duplicate
    assert [hit.chunk.id for hit in retrieve(db_session, "exclusivefoldword", [duplicate])] == chunk_ids
    assert client.get(f"/api/documents/{primary}").json()["folded_count"] == 0


def test_merge_rejects_chains_answer_mixing_cross_subject_and_cross_user(client, db_session):
    subject = Subject(name="另一个课程")
    db_session.add(subject)
    db_session.commit()
    a = ingest(client, "A", "First.")
    b = ingest(client, "B", "Second.")
    c = ingest(client, "C", "Third.")
    answer = ingest(client, "习题参考答案", "Fourth.")
    incompatible = ingest(client, "Independent", "Fifth.", subject.id)
    foreign = Document(user_id="other", title="Private", source_type="text", status="ready")
    db_session.add(foreign)
    db_session.commit()
    assert merge(client, a, a).status_code == 422
    assert merge(client, a, answer).status_code == 409
    assert merge(client, a, b, new_title="答案").status_code == 409
    assert merge(client, a, incompatible).status_code == 409
    assert merge(client, a, foreign.id).status_code == 404
    assert merge(client, a, b).status_code == 200
    assert merge(client, b, c).status_code == 409
    assert merge(client, c, a).status_code == 409
    assert merge(client, c, b).status_code == 409
    assert client.get(f"/api/documents/{c}").json()["superseded_by"] is None
