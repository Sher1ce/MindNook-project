"""课程练习的提示词与引用校验必须使用同一组允许来源。"""
import json

from orchestrator_test_helpers import approve_review

import pytest
from sqlalchemy import func, select

from app import db
from app.llm import FakeLLM
from app.models import Chunk, Quiz
from app.services.teaching import courses
from test_courses import document as document
from test_courses import generate_course


LECTURE = "# 函数的求导法则\n\n复合函数求导时，应先求外层函数的导数，再乘以内层函数的导数。"
QUOTE = "复合函数求导时，应先求外层函数的导数，再乘以内层函数的导数。"


@pytest.mark.parametrize("fallback", [False, True])
@pytest.mark.parametrize("source_kind", ["lecture", "retrieval"])
def test_exercise_accepts_lecture_and_retrieved_quotes(
    client, document, monkeypatch, fallback, source_kind,
):
    data = generate_course(client, document)
    lesson = data["lessons"][1]
    path = f"/api/courses/{data['id']}/lessons/{lesson['id']}"
    assert client.patch(path, json={"content_md": LECTURE}).status_code == 200
    original_retrieve = courses.retrieve
    monkeypatch.setattr(courses, "retrieve", lambda session, query, *args, **kwargs:
                        [] if fallback and query else original_retrieve(session, "", *args, **kwargs))
    with db.SessionLocal() as session:
        chunk_count = session.scalar(select(func.count()).select_from(Chunk))
    original_chat = FakeLLM.chat
    calls = []

    @approve_review
    def quote_source(self, messages, **kwargs):
        payload = json.loads(messages[1]["content"])
        calls.append(payload)
        sources = payload["sources"]
        assert sources[-1]["text"] == LECTURE
        assert sources[-1]["document_title"].startswith("课时讲义")
        assert "第 2 课时讲义" in sources[-1]["locator"]
        assert all(QUOTE not in source["text"] for source in sources[:-1])
        source_index = len(sources) if source_kind == "lecture" else 1
        source = sources[source_index - 1]
        questions = json.loads(original_chat(self, messages, **kwargs))
        for item in questions:
            item.update(source_document_id=source["document_id"],
                        source_quote=QUOTE if source_kind == "lecture" else source["text"][:80],
                        explanation=f"依据 [{source_index}]。")
        return json.dumps(questions, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", quote_source)
    response = client.post(f"{path}/exercise")
    assert response.status_code == 200, response.text
    questions = response.json()["quiz"]["questions"]
    assert len(questions) == 4
    assert all(item["source_document_id"] == document["id"] for item in questions)
    if source_kind == "lecture":
        assert all(item["source_quote"] == QUOTE for item in questions)
    assert len(calls) == 1  # 讲义引用直接通过，无需格式重试。
    assert calls[0]["retrieval_fallback"] is fallback
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Chunk)) == chunk_count
        assert session.scalar(select(func.count()).select_from(Quiz)) == 1


@pytest.mark.parametrize("invalid", ["fabricated", "foreign_document", "other_lesson", "objectives_only"])
def test_exercise_rejects_quotes_outside_allowed_sources(client, document, monkeypatch, invalid):
    data = generate_course(client, document)
    base = f"/api/courses/{data['id']}/lessons"
    path = f"{base}/{data['lessons'][1]['id']}"
    objective = "目标独有句子，不是本课讲义中的原文。"
    other_lecture = "另一课独有的原文，不能作为当前课时的引用来源。"
    assert client.patch(path, json={"content_md": LECTURE, "objectives": [objective]}).status_code == 200
    assert client.patch(f"{base}/{data['lessons'][0]['id']}", json={
        "content_md": other_lecture,
    }).status_code == 200
    original_chat = FakeLLM.chat
    calls = []

    @approve_review
    def invalid_quote(self, messages, **kwargs):
        calls.append(1)
        questions = json.loads(original_chat(self, messages, **kwargs))
        for item in questions:
            item["source_quote"] = {
                "fabricated": "本轮所有允许来源均未包含这条凭空编造的引用。",
                "foreign_document": QUOTE,
                "other_lesson": other_lecture,
                "objectives_only": objective,
            }[invalid]
            if invalid == "foreign_document":
                item["source_document_id"] = "not-a-course-document"
        return json.dumps(questions, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", invalid_quote)
    response = client.post(f"{path}/exercise")
    assert response.status_code == 502
    assert "原文引用不正确" in response.json()["detail"]
    assert len(calls) == 2
    assert client.get(f"/api/courses/{data['id']}").json()["lessons"][1]["quiz_id"] is None
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Quiz)) == 0


def test_exercise_still_rechecks_real_sources_after_lecture_quote(client, document, monkeypatch):
    data = generate_course(client, document)
    path = f"/api/courses/{data['id']}/lessons/{data['lessons'][1]['id']}"
    assert client.patch(path, json={"content_md": LECTURE}).status_code == 200
    original_chat = FakeLLM.chat

    @approve_review
    def changed_source(self, messages, **kwargs):
        questions = json.loads(original_chat(self, messages, **kwargs))
        for item in questions:
            item["source_quote"] = QUOTE
        with db.SessionLocal() as session:
            chunk = session.scalar(select(Chunk).where(Chunk.document_id == document["id"]))
            chunk.text += "生成期间资料发生变化。"
            session.commit()
        return json.dumps(questions, ensure_ascii=False)

    monkeypatch.setattr(FakeLLM, "chat", changed_source)
    response = client.post(f"{path}/exercise")
    assert response.status_code == 409
    with db.SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Quiz)) == 0
