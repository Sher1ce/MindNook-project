import base64
import json
from io import BytesIO

import httpx
import pytest
from PIL import Image
from sqlalchemy import func, select
from starlette.responses import Response

from app.config import get_settings
from app.models import ChatMessage, Document, Subject
from app.models.auth_models import AuthAccount, AuthDailyUsage, UserFeedback
from app.routers.agent import chat
from app.routers.system import feedback
from app.services.agent import agent_engine, ai_tools, chat_images, research, websearch
from app.services.agent.llm import ToolCall, ToolReply
from app.services.materials import documents
from app.services.materials.parsing import ParseError
from app.services.platform import auth_service
from app.services.platform.user_llm_secrets import save_user_secret


class CaptureLLM:
    def __init__(self, response):
        self.response = response
        self.requests = []

    def chat(self, messages, **kwargs):
        self.requests.append(messages)
        return self.response

    def chat_stream(self, messages, **kwargs):
        answer = self.chat(messages, **kwargs)
        yield answer[:1]
        yield answer[1:]


@pytest.fixture
def cloud(db_session, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "auth_secret_key", "wave-a-test-signing-material")
    monkeypatch.setattr(settings, "allow_shared_llm_fallback", True)
    monkeypatch.setattr(settings, "tavily_api_key", "test-shared-tavily")
    headers = {}
    for uid, role in [("owner", "member"), ("other", "member"), ("admin", "admin")]:
        account = AuthAccount(
            user_id=uid, username=f"user-{uid}", display_name=uid, password_hash="unused",
            role=role, daily_web_limit=2,
        )
        db_session.add(account)
        db_session.flush()
        response = Response()
        auth_service.set_session_cookie(response, account)
        headers[uid] = {"Cookie": response.headers["set-cookie"].split(";", 1)[0],
                        "Origin": "http://testserver"}
    db_session.commit()
    return headers


@pytest.fixture
def png():
    with BytesIO() as output, Image.new("RGB", (16, 16), "white") as image:
        image.save(output, format="PNG")
        raw = output.getvalue()
    return raw, "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def create_session(client, headers=None):
    response = client.post("/api/chat/sessions", json={"title": "泰勒公式讨论"}, headers=headers)
    assert response.status_code == 200, response.text
    return f"/api/chat/sessions/{response.json()['id']}/messages"


def test_context_retains_twenty_turns_and_prioritizes_review(db_session, client, monkeypatch):
    path = create_session(client)
    session_id = path.split("/")[-2]
    first = "本会话统一用拉格朗日余项，将中间点记作 ξ。"
    derivation = ("由于 $f(x)=x^2+2x+1$，从而 $f'(x)=2x+2$。\n" * 24).strip()
    for index in range(20):
        db_session.add_all([
            ChatMessage(session_id=session_id, role="user", content=first if index == 0 else f"第 {index} 步"),
            ChatMessage(session_id=session_id, role="assistant", content=f"{index}\n{derivation}"),
        ])
    db_session.add(ChatMessage(session_id=session_id, user_id="other", role="user", content="PRIVATE"))
    db_session.commit()

    model = CaptureLLM("第二步成立，但需要二阶可导。")
    monkeypatch.setattr(chat, "get_llm", lambda: model)
    monkeypatch.setattr(research, "get_llm", lambda: model)
    request = {"content": "我的证明成立吗？", "web_search": "off"}
    assert client.post(path, json=request).status_code == 200
    for messages in model.requests:
        assert messages[1]["content"] == first
        assert messages[2]["content"] == f"0\n{derivation}"
        assert len(messages) == 42
        assert "先直接判断其正确性" in messages[0]["content"]
        assert "真实 document_id" in messages[0]["content"]
        assert "PRIVATE" not in str(messages)
    base = agent_engine._base_messages(model.requests[0], None)
    assert base[1]["content"] == first
    assert agent_engine.MAX_CONTEXT_BYTES == 96 * 1024
    assert agent_engine._BASE_BYTES == 96 * 1024 - 12288
    clipped = agent_engine._base_messages([
        {"role": "system", "content": "a" * 50_000}, {"role": "user", "content": "题"},
    ], None)
    assert 23 * 1024 < agent_engine._size(clipped[0]["content"]) <= 24 * 1024
    streamed = client.post(f"{path}/stream", json=request)
    assert "event: done" in streamed.text
    assert model.requests[-1][1]["content"] == first
    assert model.requests[-1][3]["content"] == "第 1 步"


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(("style", "directive"), [("concise", "不妨设"), ("detailed", "逐步推导时只用 [1]")])
def test_styles_and_attachment_limits(client, monkeypatch, tmp_path, png, stream, style, directive):
    model = CaptureLLM("[1] 中值定理。由 [1] 可知结论。[L99]")
    monkeypatch.setattr(chat, "get_llm", lambda: model)
    monkeypatch.setattr(research, "get_llm", lambda: model)
    monkeypatch.setattr(chat_images, "ROOT_DIR", tmp_path)
    path = create_session(client)
    endpoint = f"{path}/stream" if stream else path
    payload = {"content": "请分析九张图片", "response_style": style, "images": [png[1]] * 9, "web_search": "off"}
    result = client.post(endpoint, json=payload)
    assert result.status_code == 200, result.text
    assert directive in model.requests[-1][0]["content"]
    assert len(model.requests[-1][-1]["content"]) == 10
    messages = client.get(path).json()
    assert len(messages[0]["images"]) == 9
    assert "[L99]" not in messages[1]["content"]
    assert messages[1]["content"].count("[1]") == (2 if style == "detailed" else 0)
    assert not messages[1]["citations"]
    assert client.get(messages[0]["images"][8]).content == png[0]
    assert client.post(endpoint, json={**payload, "images": [png[1]] * 10}).status_code == 422
    assert client.post(endpoint, json={**payload, "response_style": "brief"}).status_code == 422


def test_detailed_style_preserves_valid_source_separately_from_theorem(client, document, monkeypatch):
    model = CaptureLLM("[1] 胡克定律。[2] 应力集中。根据 [1] 可知…… [L1][L99]")
    monkeypatch.setattr(chat, "get_llm", lambda: model)
    response = client.post(create_session(client), json={
        "content": "应力集中与胡克定律有什么关系？",
        "response_style": "detailed", "document_ids": [document["id"]],
    })
    assert response.status_code == 200, response.text
    answer = response.json()["assistant_message"]
    assert "[1]" in answer["content"] and "[2]" in answer["content"]
    assert "[L1]" in answer["content"] and "[L99]" not in answer["content"]
    assert [citation["document_id"] for citation in answer["citations"]] == [document["id"]]


def test_agent_saves_and_indexes_real_owned_document(client, db_session, monkeypatch, cloud):
    headers = cloud["owner"]
    path = create_session(client, headers)
    db_session.add_all([
        Subject(id="math-owner", user_id="owner", name="高等数学"),
        Subject(id="math-other", user_id="other", name="高等数学"),
    ])
    db_session.commit()
    title = "拉格朗日余项笔记"
    text = "PeanoMemoWaveA 给定可导条件后，拉格朗日余项中的中间点位于两个端点之间。"
    received = []

    class SavingLLM:
        def chat_with_tools(self, messages, *, tools, **kwargs):
            assert "save_text_to_library" in {tool["function"]["name"] for tool in tools}
            if messages[-1]["role"] != "tool":
                arguments = json.dumps({"title": title, "content": text, "tags": ["微积分"], "subject_id": "math-owner"})
                return ToolReply(calls=(ToolCall("save-1", "save_text_to_library", arguments),))
            received.append(json.loads(messages[-1]["content"])["data"])
            return ToolReply(chunks=(f"已保存，资料 ID 为 {received[-1]['document_id']}。",))

    monkeypatch.setattr(chat, "get_llm", SavingLLM)
    result = client.post(path, json={"content": "把拉格朗日余项笔记存到资料库"}, headers=headers)
    assert result.status_code == 200, result.text
    assert not received
    pending = result.json()["confirmation_required"]
    receipt = client.post(f"/api/agent/runs/{pending['run_id']}/confirm", headers=headers, json={
        "confirmation_id": pending["confirmation_id"], "decision": "approve",
    }).json()["verification"]
    assert receipt["verified"]
    info = receipt["result"]
    assert info["title"] == title and info["chunk_count"] >= 1
    assert info["document_id"] not in result.json()["assistant_message"]["content"]
    document = db_session.get(Document, info["document_id"])
    assert (document.user_id, document.subject_id, document.tags) == ("owner", "math-owner", ["微积分"])
    query_path = "/api/documents/search?q=PeanoMemoWaveA"
    results = client.get(query_path, headers=headers).json()
    assert results[0]["document_id"] == document.id and results[0]["engine"] == "fts"
    assert client.get(query_path, headers=cloud["other"]).json() == []
    invalid = ai_tools.call("save_text_to_library", {"title": title, "content": text, "subject_id": "math-other"},
                            user_id="owner")
    assert invalid["status"] != "ok"
    assert db_session.scalar(select(func.count()).select_from(Document)) == 1


def test_library_save_rolls_back_file_and_row_when_indexing_fails(db_session, monkeypatch, tmp_path):
    def failed_index(*args, **kwargs):
        raise ParseError("未提取到有效文字")

    monkeypatch.setattr(documents, "index_document", failed_index)
    result = ai_tools.call("save_text_to_library", {"title": "空白", "content": "无法索引的内容"}, user_id="local")
    assert result["status"] != "ok"
    assert db_session.scalar(select(func.count()).select_from(Document)) == 0
    assert list((tmp_path / "data" / "uploads").glob("*.txt")) == []


def test_cloud_usage_matches_chat_and_personal_key_policy(client, db_session, monkeypatch, cloud):
    model = CaptureLLM("已依据搜索摘要回答。")
    monkeypatch.setattr(chat, "get_llm", lambda: model)
    monkeypatch.setattr(websearch, "search_for_chat",
                        lambda *args: [{"url": "https://example.org/paper", "title": "论文", "snippet": "摘要"}])
    usage_path = "/api/research/web-usage"
    path = create_session(client, cloud["owner"])
    body = {"content": "搜索最新论文", "web_search": "fallback"}
    assert client.get(usage_path).status_code == 401
    assert client.get(usage_path, headers=cloud["owner"]).json() == {
        "usage_today": 0, "usage_limit": 2, "tavily_configured": True, "personal_key_configured": False,
    }
    for count in [1, 2]:
        response = client.post(path, json=body, headers=cloud["owner"])
        assert response.status_code == 200 and response.json()["web_search_used"]
        assert client.get(usage_path, headers=cloud["owner"]).json()["usage_today"] == count
    limited = client.post(path, json=body, headers=cloud["owner"]).json()
    assert limited["web_search_skipped_reason"] == "budget_exceeded"
    assert client.get(usage_path, headers=cloud["other"]).json()["usage_today"] == 0
    assert client.get(usage_path, headers=cloud["admin"]).json()["usage_limit"] is None
    assert db_session.scalar(select(AuthDailyUsage.count).where(AuthDailyUsage.kind == "web")) == 2

    save_user_secret(db_session, "owner", tavily_api_key="test-personal-tavily")
    db_session.commit()
    assert client.post(path, json=body, headers=cloud["owner"]).json()["web_search_used"]
    assert client.get(usage_path, headers=cloud["owner"]).json() == {
        "usage_today": 2, "usage_limit": None, "tavily_configured": True, "personal_key_configured": True,
    }


@pytest.mark.parametrize(("status", "html"), [
    (403, "<title>Forbidden</title>"),
    (405, "<title>405 Not Allowed</title>"),
    (200, '<title>Just a moment...</title><script src="/cdn-cgi/challenge-platform/test"></script>'),
    (200, "<title>405 Not Allowed</title><h1>Aliyun WAF</h1>"),
])
def test_research_uses_snippet_when_publisher_blocks_fetch(client, monkeypatch, status, html):
    model = CaptureLLM("据搜索摘要可知。 [W1]")
    monkeypatch.setattr(get_settings(), "tavily_api_key", "offline-test-key")
    monkeypatch.setattr(research, "get_llm", lambda: model)
    monkeypatch.setattr(research, "rewrite_queries", lambda *args, **kwargs: ["教材"])
    monkeypatch.setattr(websearch, "search_for_chat", lambda *args: [
        {"url": "https://www.hep.com.cn/book", "title": "教材", "snippet": "高等数学教材目录"},
    ])
    monkeypatch.setattr(websearch.downloads, "resolve_target", lambda url, **kwargs: (httpx.URL(url), ["8.8.8.8"]))
    monkeypatch.setattr(websearch, "_request_page", lambda *args: (
        status, {"content-type": "text/html"}, f"{html}<p>BLOCK_PAGE_ONLY</p>".encode(),
    ))
    monkeypatch.setattr(websearch, "extract_waf_pages", lambda *args: {})
    response = client.post(f"{create_session(client)}/stream", json={"content": "搜索教材", "web_search": "fallback"})
    assert response.status_code == 200, response.text
    assert websearch.WAF_FALLBACK_NOTE in response.text
    assert '"pages_read": 0' in response.text
    assert "[W1]" in response.text and "event: done" in response.text
    assert "高等数学教材目录" in str(model.requests[-1])
    assert "BLOCK_PAGE_ONLY" not in str(model.requests)
    assert "已阅读该页正文" not in response.text


def test_feedback_images_and_admin_review(client, db_session, monkeypatch, tmp_path, png, cloud):
    monkeypatch.setattr(feedback, "ROOT_DIR", tmp_path)
    path = "/api/feedback"
    owner, other, admin = [cloud[role] for role in ("owner", "other", "admin")]
    payload = {"category": "bug", "content": "页面显示异常", "page_path": "/library", "images": [png[1]] * 5}
    assert client.post(path, json=payload, headers={"Origin": "http://testserver"}).status_code == 401
    assert client.get(path, headers=owner).status_code == 403
    assert client.post(path, json={**payload, "images": [png[1]] * 6}, headers=owner).status_code == 422
    invalid_images = [png[1], png[1].replace("image/png", "image/jpeg")]
    assert client.post(path, json={**payload, "images": invalid_images}, headers=owner).status_code == 422
    assert not (tmp_path / "data").exists()
    created = client.post(path, json=payload, headers=owner)
    assert created.status_code == 200, created.text
    record = created.json()
    assert (record["username"], record["user_id"], record["status"]) == ("user-owner", "owner", "open")
    assert len(record["images"]) == 5
    assert db_session.get(UserFeedback, record["id"]).images_json == record["images"]
    image_path = record["images"][0]
    assert client.get(image_path).status_code == 401
    assert client.get(image_path, headers=other).status_code == 403
    for headers in [owner, admin]:
        image = client.get(image_path, headers=headers)
        assert image.content == png[0]
        assert image.headers["cache-control"] == "private, no-store"
    assert client.get(f"{path}/images/owner/wrong.png", headers=admin).status_code == 404
    newer = client.post(path, json={**payload, "images": []}, headers=other).json()
    feedback_ids = [row["id"] for row in client.get(path, headers=admin).json()]
    assert feedback_ids == [newer["id"], record["id"]]
    record_path = f"{path}/{record['id']}"
    assert client.patch(record_path, json={"status": "resolved"}, headers=owner).status_code == 403
    assert client.patch(record_path, json={"status": "unknown"}, headers=admin).status_code == 422
    for status in ["resolved", "open"]:
        assert client.patch(record_path, json={"status": status}, headers=admin).json()["status"] == status
    assert client.patch(f"{path}/missing", json={"status": "resolved"}, headers=admin).status_code == 404
