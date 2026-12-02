"""资料正文级搜索 `GET /api/documents/search` 测试（FTS5 优先，LIKE 降级）。"""
import pytest
from sqlalchemy import text

from app.models import Chunk, Document, Subject
from app.services.materials import content_search


def add_document(client, title, body, subject_id=None):
    response = client.post("/api/documents/text", json={
        "title": title, "text": body, "subject_id": subject_id,
    })
    assert response.status_code == 200, response.text
    document = response.json()
    assert document["status"] == "ready", document
    return document


def search(client, **params):
    response = client.get("/api/documents/search", params=params)
    return response


def make_subject(db, name="材料力学", user_id="local"):
    row = Subject(user_id=user_id, name=name)
    db.add(row)
    db.commit()
    return row


def test_chinese_and_english_content_search(client, db_session):
    subject = make_subject(db_session, "材料力学")
    document = add_document(client, "材料力学讲义",
                            "# 应力集中\n" + "应力集中是局部应力增大的现象，弹性材料遵循胡克定律。" * 60,
                            subject_id=subject.id)
    data = search(client, q="应力集中").json()
    assert isinstance(data, list) and data
    item = next(row for row in data if row["document_id"] == document["id"])
    assert set(item) == {"document_id", "title", "subject", "snippets",
                         "score", "engine"}
    assert (item["title"], item["subject"]) == ("材料力学讲义", "材料力学")
    assert item["snippets"] and set(item["snippets"][0]) == {"text", "locator"}
    assert "应力集中" in item["snippets"][0]["text"]
    assert item["snippets"][0]["locator"]
    assert item["score"] > 0 and item["engine"] == "fts"

    english = add_document(client, "Elasticity note",
                           "Elasticity describes how a material deforms under stress. "
                           "Hooke's law relates stress and strain." * 10)
    rows = search(client, q="elasticity").json()
    matched = next(row for row in rows if row["document_id"] == english["id"])
    assert "lasticity" in matched["snippets"][0]["text"]
    assert matched["score"] > 0


def test_formula_fragment_search(client):
    document = add_document(client, "公式速查",
                            "动量守恒定律：p=mv；质能关系 E=mc^2。"
                            + "公式关系用于推导。" * 20)
    rows = search(client, q="p=mv").json()
    matched = next(row for row in rows if row["document_id"] == document["id"])
    assert "p=mv" in matched["snippets"][0]["text"]


def test_no_results_and_empty_query(client):
    assert search(client, q="不存在的主题xyz").json() == []
    assert search(client, q="").status_code == 422
    assert search(client, q="   ").status_code == 422


def test_limit_boundaries(client):
    for index in range(3):
        add_document(client, f"同源资料{index}",
                     "同源标记词用于正文级检索验证。" * 40)
    assert len(search(client, q="同源标记词", limit=2).json()) == 2
    assert len(search(client, q="同源标记词").json()) == 3
    assert search(client, q="同源标记词", limit=21).status_code == 422
    assert search(client, q="同源标记词", limit=0).status_code == 422


def test_subject_filter_and_isolation(client, db_session):
    first = make_subject(db_session, "力学")
    second = make_subject(db_session, "热学")
    first_document = add_document(client, "力学资料", "覆盖范围专属词 力学。" * 30,
                                  subject_id=first.id)
    second_document = add_document(client, "热学资料", "覆盖范围专属词 热学。" * 30,
                                   subject_id=second.id)
    rows = search(client, q="覆盖范围专属词", subject_id=first.id).json()
    assert [row["document_id"] for row in rows] == [first_document["id"]]
    assert rows[0]["subject"] == "力学"
    assert search(client, q="覆盖范围专属词").json()
    assert {row["document_id"] for row in search(client, q="覆盖范围专属词").json()} == \
        {first_document["id"], second_document["id"]}

    foreign_subject = make_subject(db_session, "别人学科", user_id="other")
    assert search(client, q="覆盖范围专属词",
                  subject_id=foreign_subject.id).status_code == 404
    foreign_document = Document(user_id="other", subject_id=foreign_subject.id,
                                title="别人的资料", source_type="text", status="ready")
    db_session.add(foreign_document)
    db_session.flush()
    db_session.add(Chunk(document_id=foreign_document.id, ordinal=1,
                         text="外国专属词只属于别人", locator="第1页#1"))
    db_session.commit()
    rows = search(client, q="外国专属词").json()
    assert all(row["document_id"] != foreign_document.id for row in rows)
    assert second_document["id"] in {row["document_id"]
                                     for row in search(client, q="覆盖范围专属词").json()}


def test_missing_fts_falls_back_to_like(client, db_session):
    document = add_document(client, "无索引降级",
                            "降级标记词出现在正文里，用于验证 LIKE 回退。" * 30)
    db_session.execute(text("DROP TABLE IF EXISTS chunk_fts"))
    db_session.commit()
    assert content_search.fts_ready(db_session) is False
    rows = search(client, q="降级标记词").json()
    matched = next(row for row in rows if row["document_id"] == document["id"])
    assert matched["engine"] == "like"
    assert matched["snippets"] and matched["score"] > 0


def test_two_char_query_and_snippet_cap(client):
    document = add_document(client, "短查询资料",
                            "应力集中是局部应力增大的现象。" * 80)
    rows = search(client, q="应力").json()
    matched = next(row for row in rows if row["document_id"] == document["id"])
    assert matched["engine"] == "like"
    assert 1 <= len(matched["snippets"]) <= content_search.MAX_SNIPPETS
    assert all(len(snippet["text"]) <= content_search.SNIPPET_CHARS
               and snippet["locator"] for snippet in matched["snippets"])
