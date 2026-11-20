"""Verify subject note export through the HTTP route and a temporary SQLite DB."""
from datetime import datetime, timedelta
from urllib.parse import unquote

import pytest
import yaml
from sqlalchemy import select

from app.models import AiNote, Chunk, Document, KnowledgeEvidence, LearningEvent, Quiz, QuizAttempt, Subject, now

MERGE = "/api/notes/merge-subject"


@pytest.fixture
def subject(db_session):
    subject = Subject(name='微积分: "复习"')
    db_session.add(subject)
    db_session.commit()
    return subject


def add_note(db_session, subject, title, **overrides):
    doc = Document(title="公开讲义", source_type="text", subject_id=subject.id,
                   user_id=subject.user_id, status="ready")
    db_session.add(doc)
    db_session.flush()
    chunk = Chunk(document_id=doc.id, user_id=subject.user_id, ordinal=0, locator="第 2 页",
                  text="公开章节内容")
    db_session.add(chunk)
    db_session.flush()
    citations = [{"source": f"chunk:{chunk.id}", "locator": chunk.locator, "document_id": doc.id}]
    content = {
        "summary": "本章讨论局部变化。",
        "points": ["先确定变量", "保留原公式 $f'(x)$", "核对定义域"],
        "why_it_matters": "用来判断局部变化趋势。",
        "how_to_use": "依次计算并核查条件。",
        "pitfalls": ["谨防漏写取值条件。"],
        "example": {"question": "如何估计局部变化？", "answer": "PRIVATE_EXAMPLE_CANARY"},
        "self_check": [{"q": q, "a": "PRIVATE_SELF_CHECK_CANARY"} for q in (
            "有哪些变量？", "何时可用？", "结果需要哪些条件？",
        )],
        "citations": citations,
    }
    fields = {
        "user_id": subject.user_id, "subject_id": subject.id, "title": title, "status": "confirmed",
        "chapter_key": f"points:{chunk.id}", "citations_json": citations, "content_json": content,
        "scope_json": {"point_ids": [], "document_ids": [doc.id]},
    }
    note = AiNote(**(fields | overrides))
    db_session.add(note)
    db_session.commit()
    return note


def front_matter(markdown):
    assert markdown.startswith("---\n")
    header, body = markdown.removeprefix("---\n").split("\n---\n", 1)
    return yaml.safe_load(header), body


def test_merge_preserves_chapter_versions_and_front_matter(client, db_session, subject):
    first = add_note(db_session, subject, '第一章: "极限"\n---\n公开', version=3)
    second = add_note(db_session, subject, "第二章 导数", version=7)
    response = client.post(MERGE, json={"subject_id": subject.id, "note_ids": [second.id, first.id]})
    assert response.status_code == 200, response.text
    result = response.json()
    meta, body = front_matter(result["markdown"])

    assert meta["subject_id"] == result["subject_id"] == subject.id
    assert meta["subject_name"] == result["subject_name"] == subject.name
    assert datetime.fromisoformat(meta["merged_at"]).utcoffset() == timedelta(0)
    assert meta["chapter_count"] == result["chapter_count"] == 2
    assert meta["chapters"] == [
        {"note_id": note.id, "title": note.title, "version": note.version,
         "status": note.status, "citations": note.citations_json}
        for note in (second, first)
    ]
    assert result["chapters"] == [
        {"note_id": note.id, "title": note.title, "chapter_key": note.chapter_key, "status": note.status,
         "version": note.version, "updated_at": note.updated_at.isoformat(), "citations_count": 1}
        for note in (second, first)
    ]
    assert result["citations"] == second.citations_json + first.citations_json
    assert body.index("## 第二章") < body.index("## 第一章")
    sections = ["摘要", "要点", "为什么重要", "如何使用", "易错点", "例题", "自测", "引用"]
    for section in sections:
        assert body.count(f"### {section}\n") == 2
    for public_text in ("本章讨论局部变化。", "先确定变量", "$f'(x)$", "用来判断局部变化趋势。",
                        "依次计算并核查条件。", "谨防漏写取值条件。", "如何估计局部变化？", "何时可用？"):
        assert public_text in body
    for citation in result["citations"]:
        assert all(value in body for value in citation.values())


def test_merge_filters_drafts_generation_and_merged_artifacts(client, db_session, subject):
    confirmed = add_note(db_session, subject, "定稿")
    draft = add_note(db_session, subject, "草稿", status="draft", degraded=True)
    busy = add_note(db_session, subject, "生成中", status="draft", generation_token="worker",
                    generation_expires_at=now() + timedelta(minutes=1))
    merged = add_note(db_session, subject, "已合并", chapter_key="merged:subject")

    default = client.post(MERGE, json={"subject_id": subject.id})
    assert default.status_code == 200, default.text
    assert [chapter["note_id"] for chapter in default.json()["chapters"]] == [confirmed.id]
    inclusive = client.post(MERGE, json={"subject_id": subject.id, "include_drafts": True})
    assert inclusive.status_code == 200, inclusive.text
    assert [(chapter["note_id"], chapter["status"]) for chapter in inclusive.json()["chapters"]] == [
        (confirmed.id, "confirmed"), (draft.id, "draft"),
    ]
    assert inclusive.json()["warnings"]

    selected = client.post(MERGE, json={
        "subject_id": subject.id, "note_ids": [draft.id, confirmed.id, busy.id, merged.id, confirmed.id],
    })
    assert selected.status_code == 200, selected.text
    assert [chapter["note_id"] for chapter in selected.json()["chapters"]] == [confirmed.id]
    assert selected.json()["warnings"]
    assert client.post(MERGE, json={"subject_id": subject.id, "note_ids": [draft.id]}).status_code == 422


def test_merge_rejects_empty_selection_or_empty_note(client, db_session, subject):
    assert client.post(MERGE, json={"subject_id": subject.id}).status_code == 422
    add_note(db_session, subject, "有效章节")
    assert client.post(MERGE, json={"subject_id": subject.id, "note_ids": []}).status_code == 422
    add_note(db_session, subject, "空白章节", content_json={})
    response = client.post(MERGE, json={"subject_id": subject.id})
    assert response.status_code == 422
    assert "markdown" not in response.json()


def test_merge_rejects_foreign_subject_and_all_invalid_note_ids(client, db_session, subject):
    foreign = Subject(name="他人学科", user_id="other")
    unrelated = Subject(name="另一学科")
    db_session.add_all([foreign, unrelated])
    db_session.commit()
    own_note = add_note(db_session, subject, "本学科笔记")
    foreign_note = add_note(db_session, subject, "他人笔记", user_id="other")
    unrelated_note = add_note(db_session, unrelated, "另一学科笔记")

    assert client.post(MERGE, json={"subject_id": foreign.id}).status_code == 404
    for invalid_id in (foreign_note.id, unrelated_note.id, "missing-note"):
        response = client.post(MERGE, json={"subject_id": subject.id, "note_ids": [own_note.id, invalid_id]})
        assert response.status_code == 404
    result = client.post(MERGE, json={"subject_id": subject.id})
    assert result.status_code == 200, result.text
    assert [chapter["note_id"] for chapter in result.json()["chapters"]] == [own_note.id]


def test_export_omits_answers_and_leaves_notes_and_evidence_unchanged(client, db_session, subject):
    note = add_note(db_session, subject, "导数")
    assert note.content_json["example"]["answer"] == "PRIVATE_EXAMPLE_CANARY"
    assert note.content_json["self_check"][0]["a"] == "PRIVATE_SELF_CHECK_CANARY"

    def snapshot():
        db_session.expire_all()
        return [db_session.execute(select(model.__table__)).all()
                for model in (AiNote, KnowledgeEvidence, LearningEvent)]

    before = snapshot()
    payload = {"subject_id": subject.id}
    result = client.post(MERGE, json=payload)
    downloaded = client.post(f"{MERGE}?format=md", json=payload)
    assert result.status_code == downloaded.status_code == 200
    assert downloaded.headers["content-type"] == "text/markdown; charset=utf-8"
    assert unquote(downloaded.headers["content-disposition"]) == f"attachment; filename*=UTF-8''{result.json()['title']}.md"
    for response in (result, downloaded):
        assert "PRIVATE_EXAMPLE_CANARY" not in response.text
        assert "PRIVATE_SELF_CHECK_CANARY" not in response.text
        assert "如何估计局部变化？" in response.text
        assert "何时可用？" in response.text
    json_meta, json_body = front_matter(result.json()["markdown"])
    file_meta, file_body = front_matter(downloaded.text)
    assert file_meta["chapters"] == json_meta["chapters"]
    assert file_body == json_body
    assert snapshot() == before


def test_any_chapter_locked_by_unsubmitted_quiz_blocks_entire_merge(client, db_session, subject):
    unlocked = add_note(db_session, subject, "先读章节")
    locked = add_note(db_session, subject, "测验关联章节")
    quiz = Quiz(title="待提交测验", document_ids=locked.scope_json["document_ids"])
    db_session.add(quiz)
    db_session.commit()

    assert client.get(f"/api/notes/{unlocked.id}").status_code == 200
    payload = {"subject_id": subject.id, "note_ids": [unlocked.id, locked.id]}
    for path in (MERGE, f"{MERGE}?format=md"):
        response = client.post(path, json=payload)
        assert response.status_code == 409, response.text
        assert "markdown" not in response.json()
        assert unlocked.title not in response.text and locked.title not in response.text

    db_session.add(QuizAttempt(quiz_id=quiz.id, score=0))
    db_session.commit()
    assert client.post(MERGE, json=payload).status_code == 200
