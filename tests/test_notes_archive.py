from datetime import datetime

import pytest

from app.config import get_settings
from app.models import ChatMessage, ChatSession, KnowledgeDraft, KnowledgePoint, LearningEvent, Subject


@pytest.fixture
def archive(db_session):
    mechanics = Subject(name="材料力学")
    math = Subject(name="数学")
    foreign = Subject(name="私有学科", user_id="other")
    db_session.add_all([mechanics, math, foreign])
    db_session.flush()
    chat = ChatSession(title="应力集中讨论")
    foreign_chat = ChatSession(title="私有会话", user_id="other")
    db_session.add_all([chat, foreign_chat])
    db_session.flush()
    note = LearningEvent(kind="note", subject_id=mechanics.id,
                         detail={"title": "胡克定律笔记", "text": "## 胡克定律\n\nStress 与应变成正比。\n\n完整推导。",
                                 "session_id": chat.id}, created_at=datetime(2026, 11, 10, 4))
    older = LearningEvent(kind="note", subject_id=math.id, detail={"text": "微积分：变化率与面积"},
                          created_at=datetime(2026, 11, 10, 2))
    practice = LearningEvent(kind="practice", subject_id=mechanics.id, detail={"text": "不应收录"})
    foreign_note = LearningEvent(kind="note", user_id="other", subject_id=foreign.id,
                                 detail={"text": "私有笔记", "session_id": foreign_chat.id})
    point = KnowledgePoint(name="弹性模量", summary="杨氏模量 E 衡量刚度", detail="轴向拉伸的材料性质",
                           subject_id=mechanics.id, created_at=datetime(2026, 11, 10, 3))
    hidden = KnowledgePoint(name="未确认知识", subject_id=math.id)
    foreign_point = KnowledgePoint(name="私有知识", subject_id=foreign.id, user_id="other")
    db_session.add_all([note, older, practice, foreign_note, point, hidden, foreign_point])
    db_session.flush()
    draft = KnowledgeDraft(name=point.name, subject_id=mechanics.id, status="confirmed",
                           batch_key="archive-confirmed", knowledge_point_id=point.id)
    db_session.add_all([
        draft,
        # Multiple confirmed drafts for one point must not duplicate the archive row.
        KnowledgeDraft(name=point.name, subject_id=mechanics.id, status="confirmed",
                       batch_key="archive-duplicate", knowledge_point_id=point.id),
        KnowledgeDraft(name=hidden.name, subject_id=math.id, status="draft",
                       batch_key="archive-draft", knowledge_point_id=hidden.id),
        KnowledgeDraft(name=hidden.name, subject_id=math.id, status="rejected",
                       batch_key="archive-rejected", knowledge_point_id=hidden.id),
        KnowledgeDraft(name="已删除知识点", subject_id=math.id, status="confirmed", batch_key="archive-deleted"),
        KnowledgeDraft(name=foreign_point.name, subject_id=foreign.id, status="confirmed",
                       batch_key="archive-other", knowledge_point_id=foreign_point.id, user_id="other"),
    ])
    db_session.commit()
    return dict(mechanics=mechanics, math=math, foreign=foreign, chat=chat, foreign_chat=foreign_chat,
                note=note, older=older, practice=practice, foreign_note=foreign_note,
                point=point, hidden=hidden, foreign_point=foreign_point, draft=draft)


def read(client, **params):
    response = client.get("/api/notes/archive", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_aggregates_confirmed_points_and_notes_in_time_order(client, archive):
    result = read(client)
    assert result["total"] == 3 and result["has_more"] is False
    assert [item["id"] for item in result["items"]] == [archive[key].id for key in ("note", "point", "older")]
    note, point, older = result["items"]
    assert note["type"] == "note" and note["event_id"] == archive["note"].id
    assert note["title"] == "胡克定律笔记" and note["summary"] == "Stress 与应变成正比。"
    assert "完整推导" in note["text"]
    assert note["subject_name"] == "材料力学" and note["session_id"] == archive["chat"].id
    assert note["session_title"] == "应力集中讨论" and note["source"] == "来自对话"
    assert point["type"] == "knowledge_point" and point["event_id"] is None
    assert point["title"] == "弹性模量" and point["summary"] == "杨氏模量 E 衡量刚度"
    assert point["knowledge_point_id"] == archive["point"].id and point["source"] == "来自学习小结"
    assert older["title"] == "微积分：变化率与面积" and older["source"] == "学习笔记"


def test_subject_and_type_filters_combine(client, archive):
    assert read(client, subject_id=archive["mechanics"].id)["total"] == 2
    assert read(client, subject_id=archive["math"].id)["total"] == 1
    assert read(client, type="note")["total"] == 2
    assert read(client, type="knowledge_point")["total"] == 1
    result = read(client, subject_id=archive["mechanics"].id, type="note", q="胡克")
    assert [item["id"] for item in result["items"]] == [archive["note"].id]
    assert read(client, subject_id=archive["foreign"].id)["total"] == 0
    assert read(client, subject_id="missing")["total"] == 0
    assert read(client, subject_id="", q="  ")["total"] == 3


@pytest.mark.parametrize("keyword,key", [("胡克定律笔记", "note"), ("完整推导", "note"),
    ("  sTrEsS  ", "note"), ("应力集中讨论", "note"), ("弹性模量", "point"),
    ("杨氏模量", "point"), ("轴向拉伸", "point"), ("变化率", "older")])
def test_searches_title_full_text_summary_and_source(client, archive, keyword, key):
    result = read(client, q=keyword)
    assert [item["id"] for item in result["items"]] == [archive[key].id]


@pytest.mark.parametrize("keyword", ["%", "_", "/", "' OR 1=1 --"])
def test_search_metacharacters_are_literal(client, db_session, archive, keyword):
    assert read(client, q=keyword)["total"] == 0
    archive["older"].detail = {"text": f"特殊字符 {keyword}"}
    db_session.commit()
    assert [item["id"] for item in read(client, q=keyword)["items"]] == [archive["older"].id]


def test_paginates_after_filtering_and_handles_equal_timestamps(client, db_session, archive):
    archive["older"].created_at = archive["note"].created_at
    db_session.commit()
    all_ids = [item["id"] for item in read(client)["items"]]
    pages = [read(client, limit=1, offset=index) for index in range(4)]
    assert [page["items"][0]["id"] for page in pages[:3]] == all_ids
    assert [page["has_more"] for page in pages] == [True, True, False, False]
    assert all(page["total"] == 3 for page in pages)
    assert pages[-1]["items"] == []
    assert read(client, type="note", limit=1, offset=1)["total"] == 2


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"type": "practice"}, {"q": "a" * 501}])
def test_validates_parameters(client, params):
    assert client.get("/api/notes/archive", params=params).status_code == 422


def test_empty_archive(client):
    assert read(client) == {"items": [], "total": 0, "limit": 30, "offset": 0, "has_more": False}


def test_deletes_only_owned_notes_without_deleting_point_or_chat(client, db_session, archive):
    archive["note"].knowledge_point_id = archive["point"].id
    db_session.commit()
    identifier = archive["note"].id
    response = client.delete(f"/api/notes/archive/{identifier}")
    assert response.status_code == 200 and response.json()["deleted"] is True
    db_session.expire_all()
    assert db_session.get(LearningEvent, identifier) is None
    assert db_session.get(KnowledgePoint, archive["point"].id) is not None
    assert db_session.get(ChatSession, archive["chat"].id) is not None
    assert read(client)["total"] == 2
    for key in ("practice", "foreign_note", "point"):
        assert client.delete(f"/api/notes/archive/{archive[key].id}").status_code == 404
    assert client.delete(f"/api/notes/archive/{identifier}").status_code == 404
    assert client.delete("/api/notes/archive/missing").status_code == 404
    db_session.expire_all()
    assert db_session.get(LearningEvent, archive["foreign_note"].id) is not None
    assert db_session.get(LearningEvent, archive["practice"].id) is not None


def test_user_isolation_on_both_draft_and_point_and_joined_metadata(client, db_session, archive, monkeypatch):
    db_session.add_all([
        KnowledgeDraft(name="跨用户草稿", subject_id=archive["math"].id, batch_key="cross-user",
                       knowledge_point_id=archive["foreign_point"].id, status="confirmed"),
        KnowledgeDraft(name="他人确认", subject_id=archive["math"].id, batch_key="foreign-confirm",
                       knowledge_point_id=archive["hidden"].id, status="confirmed", user_id="other"),
        LearningEvent(kind="note", subject_id=archive["foreign"].id,
                      detail={"text": "我的笔记", "session_id": archive["foreign_chat"].id}),
    ])
    db_session.commit()
    result = read(client)
    assert result["total"] == 4
    assert "私有" not in str(result) and "未确认知识" not in str(result)
    own_note = next(item for item in result["items"] if item["text"] == "我的笔记")
    assert own_note["session_id"] is None and own_note["subject_id"] is None
    assert read(client, q="私有")["total"] == 0
    monkeypatch.setattr(get_settings(), "default_user_id", "other")
    other = read(client)
    assert {item["id"] for item in other["items"]} == {archive["foreign_note"].id, archive["foreign_point"].id}
    assert client.delete(f"/api/notes/archive/{archive['note'].id}").status_code == 404


def test_saved_chat_note_and_confirmed_draft_appear_via_existing_apis(client, db_session, archive):
    message = ChatMessage(session_id=archive["chat"].id, role="assistant", content="来自真实保存接口的笔记")
    draft = KnowledgeDraft(name="截面惯性矩", essence="描述截面分布", subject_id=archive["mechanics"].id,
                           batch_key="integration")
    db_session.add_all([message, draft])
    db_session.commit()
    response = client.post(f"/api/chat/sessions/{archive['chat'].id}/messages/{message.id}/save", json={"target": "note"})
    assert response.status_code == 200, response.text
    assert read(client, q="来自真实保存接口")["items"][0]["event_id"] == response.json()["event_id"]
    response = client.post(f"/api/learning/drafts/{draft.id}/confirm")
    assert response.status_code == 200, response.text
    assert read(client, q="截面惯性矩")["items"][0]["knowledge_point_id"] == response.json()["knowledge_point_id"]


def test_missing_source_and_empty_text_remain_readable(client, db_session, archive):
    db_session.delete(archive["chat"])
    db_session.add(LearningEvent(kind="note", detail={}))
    db_session.commit()
    result = read(client)
    item = next(item for item in result["items"] if item["id"] == archive["note"].id)
    assert item["session_id"] is None and item["title"] == "胡克定律笔记"
    empty = next(item for item in result["items"] if item["title"] == "未命名笔记")
    assert empty["summary"] == "" and empty["subject_id"] is None
