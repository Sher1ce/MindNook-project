import json
import tarfile

import pytest
from sqlalchemy import select, text

from app.config import get_settings
from app.models import Chunk, Document, WordGoal
from app.routers.agent import chat
from app.services.agent import ai_tool_router, ai_tools, chat_router_helpers, research
from app.services.agent.llm import ToolCall, ToolReply
from app.services.materials import retrieval
from app.services.review import word_plan, wordbook
from scripts import pack_cloud_release


def test_english_plan_persists_without_wordbook_and_reuses_goal(client, db_session, monkeypatch):
    monkeypatch.setattr(wordbook, "load_words", dict)
    args = {"book": "CET6", "target_per_week": 75}
    result = ai_tools.call("create_english_study_plan", args, user_id="local")
    assert result["status"] == "forbidden"
    from test_agent_harness_p1 import confirmed_result
    data = confirmed_result(client, "create_english_study_plan", args)
    assert data["action_url"] == "/english"
    assert "CET6" in data["summary"] and "75" in data["summary"]
    assert confirmed_result(client, "create_english_study_plan", {}) == data
    rows = list(db_session.scalars(select(WordGoal)))
    assert [(row.id, row.user_id, row.status) for row in rows] == [(data["plan_id"], "local", "active")]
    plan = client.get("/api/words/plan", params={"date": word_plan.today()}).json()
    assert plan["goal"]["id"] == data["plan_id"]
    assert plan["groups"] == []


@pytest.mark.parametrize("url", [
    "/", "/english", "/courses", "/courses/real-course_1", "/practice", "/practice?tab=today", "/practice?tab=quiz",
    "/practice?tab=cram", "/library", "/papers", "/papers/compare", "/knowledge", "/knowledge/heatmap", "/memories",
    "/notes/archive", "/subjects", "/ocr", "/cards", "/settings",
])
def test_navigation_allowlist(url):
    result = ai_tools.call("navigate_to_page", {"url": url}, user_id="local")
    assert result["status"] == "ok", result
    assert result["data"]["url"] == url
    assert set(result["data"]) == {"url", "title", "description", "cta"}


@pytest.mark.parametrize("url", [
    "https://evil.com", "//evil.com", "/unknown", "/practice?tab=today&next=//evil.com", "/settings#fragment",
    "/courses/../settings", "/courses/%2f%2fevil.com", "/courses/a/b", "/courses\\evil.com", " /english ",
])
def test_navigation_rejects_non_allowlisted_routes(url):
    result = ai_tools.call("navigate_to_page", {"url": url}, user_id="local")
    assert result["reason_code"] == "INVALID_ARGS", result


@pytest.mark.parametrize(("stream", "question", "tool", "args", "link"), [
    (False, "帮我制定英语学习计划", "create_english_study_plan", {}, "/english"),
    (True, "打开知识点页面", "navigate_to_page", {"url": "/knowledge"}, "/knowledge"),
])
def test_main_chat_exposes_tools_and_attaches_links(client, monkeypatch, stream, question, tool, args, link):
    class Model:
        def chat_with_tools(self, messages, *, tools, **kwargs):
            assert tool in {entry["function"]["name"] for entry in tools}
            if messages[-1]["role"] == "tool":
                assert json.loads(messages[-1]["content"])["status"] == "ok"
                return ToolReply(chunks=("已准备好。",))
            return ToolReply(calls=(ToolCall("wavea1", tool, json.dumps(args)),))

    monkeypatch.setattr(chat, "get_llm", Model)
    monkeypatch.setattr(research, "get_llm", Model)
    session_id = client.post("/api/chat/sessions", json={"title": "Wave A1"}).json()["id"]
    path = f"/api/chat/sessions/{session_id}/messages"
    result = client.post(path + ("/stream" if stream else ""), json={"content": question, "web_search": "off"})
    assert result.status_code == 200, result.text
    if stream:
        assert "event: done" in result.text and "agent_tools" in result.text and tool in result.text
        assert f"]({link})" in client.get(path).json()[-1]["content"]
    else:
        from test_agent_harness_p1 import approve
        assert f"]({link})" not in result.json()["assistant_message"]["content"]
        assert approve(client, result.json()["confirmation_required"])["verification"]["result"]["action_url"] == link


def test_retrieval_expands_ranked_child_with_safe_section_context(db_session, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "cloud_embedding_api_key", "")
    monkeypatch.setattr(settings, "cloud_rerank_api_key", "")
    doc = Document(id="parent-window", title="课本", source_type="text", status="ready")
    db_session.add(doc)
    db_session.flush()
    center = "waveparentquery " + "公式。" * 200
    for ordinal, section, body in (
        (0, "1.1", "噪声" * 450 + "假设函数在闭区间连续。"),
        (1, "1.1", center),
        (2, "1.2", "其他章节内容"),
    ):
        chunk = Chunk(id=f"window-{ordinal}", document_id=doc.id, ordinal=ordinal, section_id=section,
                      heading=f"第 {section} 节", text=body, locator=f"p.{ordinal + 1}")
        db_session.add(chunk)
    db_session.execute(text("INSERT INTO chunk_fts (chunk_id, document_id, text) VALUES (:id, :doc, :text)"),
                       {"id": "window-1", "doc": doc.id, "text": center})
    db_session.commit()

    hit, = retrieval.retrieve(db_session, "waveparentquery", k=1, safe_chunks_only=True)
    source = hit.source()
    assert hit.chunk.text == center and source["locator"] == "p.2"
    assert source["parent_context"].startswith("[p.1]\n")
    assert "假设函数在闭区间连续。" in source["parent_context"]
    assert "其他章节内容" not in source["parent_context"]
    assert len(source["text"] + "\n\n" + source["parent_context"]) <= 1400
    result = ai_tools.call("search_chunks", {"query": "waveparentquery", "limit": 1}, user_id="local")
    assert result["data"]["items"][0]["parent_context"] == source["parent_context"]

    db_session.get(Chunk, "window-0").text = "答案与解析"
    db_session.commit()
    hit, = retrieval.retrieve(db_session, "waveparentquery", k=1, safe_chunks_only=True)
    assert not hit.parent_context


@pytest.mark.parametrize("style", ["auto", "concise", "detailed"])
def test_system_prompt_leaves_casual_chat_free_of_study_templates(style):
    prompt = chat_router_helpers.chat_rules(style)
    assert "寒暄、闲聊或寻求情绪支持时，直接自然、温和地回应" in prompt
    assert "无需套用知识点" in prompt
    assert "不要汇报空资料库、空记忆" in prompt
    assert "完整显示工具、耗时和引用摘录" in prompt
    assert "引用真实的资料定位或来源" in prompt


def test_short_study_request_reaches_agent_but_greeting_can_answer_directly():
    assert ai_tool_router.inherits_tool_intent([], "微积分怎么学")
    assert not ai_tool_router.inherits_tool_intent([], "你好呀")


def test_cloud_pack_includes_posix_executable_updater(tmp_path, monkeypatch):
    root = tmp_path / "source"
    updater = root / pack_cloud_release.UPDATE_SCRIPT
    updater.parent.mkdir(parents=True)
    updater.write_bytes((pack_cloud_release.ROOT / pack_cloud_release.UPDATE_SCRIPT).read_bytes()
                        .replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    monkeypatch.setattr(pack_cloud_release, "ROOT", root)
    monkeypatch.setattr(pack_cloud_release, "OUT_DIR", tmp_path / "output")
    monkeypatch.setattr(pack_cloud_release, "OUT_TAR", tmp_path / "output" / "MindNook-cloud-src.tar.gz")
    archive, count = pack_cloud_release.build_tarball()
    assert count == 1
    with tarfile.open(archive) as bundle:
        entry = bundle.getmember("scripts/update_cloud.sh")
        assert entry.mode == 0o755
        content = bundle.extractfile(entry).read()
        assert content.startswith(b"#!/usr/bin/env bash\n") and b"\r" not in content
        assert b"docker compose up -d --build\n" in content
        assert b"docker compose build --no-cache\n" in content
        assert b"docker compose ps\n" in content


def test_zero_material_course_auto_assigns_subject(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.models import Base, KnowledgePoint, Subject
    from app.services.teaching.course_bootstrap import CourseBootstrapIn, bootstrap_course

    engine = create_engine(f"sqlite:///{tmp_path / 'auto_subject.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    try:
        out = bootstrap_course(
            session,
            CourseBootstrapIn(title="Go 语言基础语法入门", goal="掌握 Go 基础语法", duration_hours=2),
            general=True,
        )
        assert out.subject_id is not None
        subject = session.get(Subject, out.subject_id)
        assert subject is not None and "Go 语言" in subject.name
        points = session.query(KnowledgePoint).all()
        assert points and all(p.subject_id == out.subject_id for p in points)
    finally:
        session.close()
        engine.dispose()
