import json
from types import SimpleNamespace

import pytest

from app.routers.agent import chat as router_chat
from app.config import get_settings
from app.llm import LLMError
from app.services.agent import agent_engine, ai_tools, chat_images, research
from app.services.platform import prompts
from app.services.agent.ai_contract import STATUS_OK, result_envelope, utc_now_iso
from app.services.agent.llm import ToolCall, ToolReply, call_chat, chat_with_tools, resolve_chat_temperature, stream_chat

PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aM1sAAAAASUVORK5CYII="
REPLY = "我们从第一步开始。"


@pytest.mark.parametrize("options,expected", [
    ({}, 0.55),
    ({"question": "你好呀"}, 0.55),
    ({"question": "怎么安排学习时间？"}, 0.55),
    ({"mode": "material", "question": "你好呀"}, 0.40),
    ({"has_images": True}, 0.40),
    ({"has_sources": True}, 0.40),
    ({"question": "继续", "assistant_preview": "```INTERACTIVE-HTML"}, 0.40),
    ({"has_tools": True, "question": "帮我画图", "has_images": True}, 0.15),
    ({"json_mode": True, "mode": "material", "has_sources": True, "assistant_preview": "interactive-html"}, 0.15),
])
def test_temperature_tiers_and_priority(options, expected):
    assert resolve_chat_temperature(**options) == expected


@pytest.mark.parametrize("intent", ["推导", "证明", "公式", "编程", "画一张图", "动画", "写个Python脚本"])
def test_precision_intent_wins_over_greeting(intent):
    assert resolve_chat_temperature(question=f"你好，能帮我{intent}吗？") == 0.40


def test_adapters_support_legacy_and_positional_only_parameters():
    class StubLLM:
        def chat(self, messages):
            return REPLY

        def chat_stream(self, messages, temperature=0.3, /):
            assert temperature == 0.3
            yield REPLY

    llm = StubLLM()
    assert call_chat(llm, [], temperature=0.55) == REPLY
    assert list(stream_chat(llm, [], temperature=0.40)) == [REPLY]


class RecordingLLM:
    def __init__(self, *, reject_images=False):
        self.requests = []
        self.reject_images = reject_images
        self.reply = REPLY

    def chat(self, messages, *, temperature, json_mode=False):
        self.requests.append((temperature, messages[-1]["content"], json_mode))
        if json_mode:
            return json.dumps({"queries": ["给我一点建议"]})
        if self.reject_images and isinstance(messages[-1]["content"], list):
            raise LLMError("vision unsupported")
        return self.reply

    def chat_stream(self, messages, **kwargs):
        yield self.chat(messages, **kwargs)


def install_llm(monkeypatch, llm):
    monkeypatch.setattr(router_chat, "get_llm", lambda: llm)
    monkeypatch.setattr(research, "get_llm", lambda: llm)


def chat_path(client, document_ids=()):
    response = client.post("/api/chat/sessions", json={"document_ids": list(document_ids)})
    assert response.status_code == 200, response.text
    return f"/api/chat/sessions/{response.json()['id']}/messages"


@pytest.mark.parametrize("case,expected", [
    ("everyday", 0.55), ("precision", 0.40), ("mode", 0.40), ("document", 0.40),
    ("web", 0.40), ("preview", 0.40), ("image", 0.40), ("ocr", 0.40),
])
def test_sync_and_stream_send_the_same_temperature(client, monkeypatch, tmp_path, request, case, expected):
    monkeypatch.setattr(chat_images, "ROOT_DIR", tmp_path)
    llm = RecordingLLM(reject_images=case == "ocr")
    install_llm(monkeypatch, llm)
    doc_ids = [request.getfixturevalue("document")["id"]] if case == "document" else []
    body = {"content": "给我一点建议", "mode": "tutor", "web_search": "off"}
    if case == "everyday":
        # Model supports tools, but both HTTP routes take the short direct-answer path.
        llm.chat_with_tools = pytest.fail
    if case == "precision":
        body["content"] = "请推导这个公式"
    if case == "mode":
        body["mode"] = "material"
    if case in {"image", "ocr"}:
        body["images"] = [PNG]
    if case == "ocr":
        monkeypatch.setattr(chat_images, "extract_text_for_image", lambda _: {"text": "OCR 转录"})
    if case == "web":
        body["web_search"] = "fallback"
        monkeypatch.setattr(get_settings(), "tavily_api_key", "test-key")
        page = {"url": "https://example.test/study", "title": "学习建议", "snippet": "从一道自己能开始做的题入手。"}
        monkeypatch.setattr(research.websearch, "search_for_chat", lambda *args: [page])
        monkeypatch.setattr(research.websearch, "fetch_page", lambda *args, **kwargs: {
            **page, "text": "学习的时候可以从一道自己能开始做的题入手。",
        })

    for stream in (False, True):
        path = chat_path(client, doc_ids)
        if case == "preview":
            llm.reply = "```interactive-html\n<canvas></canvas>\n```"
            previous = client.post(path, json={"content": "画图"})
            assert previous.status_code == 200, previous.text
            llm.reply = REPLY
        llm.requests.clear()
        response = client.post(path + ("/stream" if stream else ""), json=body)
        assert response.status_code == 200, response.text
        if stream:
            assert "event: done\n" in response.text and "event: error\n" not in response.text
        assert client.get(path).json()[-1]["content"] == REPLY
        assert [temperature for temperature, _, is_json in llm.requests if is_json] == (
            [0.15] if stream and case == "web" else []
        )
        answer_requests = [(temperature, content) for temperature, content, is_json in llm.requests if not is_json]
        assert [temperature for temperature, _ in answer_requests] == [expected] * (2 if case == "ocr" else 1)
        if case in {"ocr", "image"}:
            assert any(part["type"] == "image_url" for part in answer_requests[0][1])
        if case == "ocr":
            assert "OCR 转录" in answer_requests[1][1]


def test_agent_leaves_oversized_image_to_direct_vision(client, monkeypatch, tmp_path):
    monkeypatch.setattr(chat_images, "ROOT_DIR", tmp_path)
    llm = RecordingLLM()
    llm.chat_with_tools = pytest.fail
    install_llm(monkeypatch, llm)
    path = chat_path(client)
    body = {"content": "请看看", "images": [PNG[:-1] + "AAAA" * 1500 + "="], "web_search": "off"}
    response = client.post(path + "/stream", json=body)
    assert "event: done\n" in response.text, response.text
    (temperature, content, _), = llm.requests
    assert temperature == 0.40
    assert any(part["type"] == "image_url" for part in content)


@pytest.mark.parametrize("failure,partial", [(TypeError("business error"), False), (LLMError("interrupted"), True)])
def test_image_stream_does_not_retry_business_type_error_or_partial_output(monkeypatch, failure, partial):
    calls = []

    class BrokenLLM:
        def chat_stream(self, messages, *, temperature):
            calls.append(temperature)
            if partial:
                yield "first chunk"
            raise failure

    monkeypatch.setattr(chat_images, "extract_text_for_image", pytest.fail)
    with pytest.raises(type(failure), match=str(failure)):
        list(chat_images.stream_or_ocr_fallback(
            BrokenLLM(), [{"role": "user", "content": []}], "看看", [{"image_id": "test"}], temperature=0.40,
        ))
    assert calls == [0.40]


@pytest.mark.parametrize("forced_close,question,expected", [
    (False, "继续练习", 0.15), (True, "继续练习", 0.55), (True, "帮我证明公式", 0.40),
])
def test_agent_final_answer_preserves_collected_cards(db_session, monkeypatch, forced_close, question, expected):
    monkeypatch.setattr(get_settings(), "agent_max_steps", 1 if forced_close else 2)
    drill = {"drill_id": "drill1", "stem": "请写出下一步", "answer": "不可外泄"}
    action = {"kind": "practice", "route": "/practice?tab=review"}
    requests = []

    def tools(name, arguments, **kwargs):
        data = {"items": [drill]} if name == "pull_mistake_drill" else {"item": action}
        return result_envelope(status=STATUS_OK, data=data, as_of_utc=utc_now_iso())

    class ToolLLM:
        def chat_with_tools(self, messages, *, temperature, allow_tools, **kwargs):
            requests.append((temperature, allow_tools, messages))
            if len(requests) == 1:
                return ToolReply(calls=(
                    ToolCall("drill", "pull_mistake_drill", "{}"),
                    ToolCall("action", "suggest_workspace_actions",
                             '{"kind":"practice","tab":"review","reason_code":"dedicated_practice"}'),
                ))
            return ToolReply(chunks=(REPLY,))

    monkeypatch.setattr(ai_tools, "call", tools)
    messages = [{"role": "system", "content": "辅导"}, {"role": "user", "content": question}]
    generator = agent_engine.run_agent(db_session, ToolLLM(), messages, user_id="local")
    with pytest.raises(StopIteration) as stop:
        while True:
            next(generator)
    result = stop.value.value
    assert result.chunks == (REPLY,)
    assert result.drills == ()  # Unconfirmed writes cannot produce a drill.
    assert result.actions == (action,)
    assert [(temp, allow) for temp, allow, _ in requests] == [(0.15, True), (expected, not forced_close)]
    assert "不可外泄" not in str(requests[-1][2])


def test_legacy_tool_provider_ignores_temperature(db_session, monkeypatch):
    requests = []

    class LegacyToolLLM:
        def chat_with_tools(self, messages, *, tools, timeout, stream, allow_tools):
            requests.append(allow_tools)
            return ToolReply(calls=(ToolCall("one", "search_chunks", '{"query":"课文"}'),)) if allow_tools else ToolReply(chunks=(REPLY,))

    monkeypatch.setattr(get_settings(), "agent_max_steps", 1)
    messages = [{"role": "system", "content": "辅导"}, {"role": "user", "content": "继续"}]
    generator = agent_engine.run_agent(db_session, LegacyToolLLM(), messages, user_id="local")
    with pytest.raises(StopIteration) as stop:
        while True:
            next(generator)
    assert stop.value.value.chunks == (REPLY,)
    assert requests == [True, False]


def test_openai_tool_completions_send_the_selected_temperature():
    requests = []

    def create(**kwargs):
        requests.append((kwargs["temperature"], kwargs["tool_choice"]))
        message = SimpleNamespace(content=REPLY, tool_calls=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="stop")])

    llm = SimpleNamespace(model="test", client=SimpleNamespace(chat=SimpleNamespace(
        completions=SimpleNamespace(create=create),
    )))
    chat_with_tools(llm, [], tools=[], timeout=1)
    chat_with_tools(llm, [], tools=[], timeout=1, allow_tools=False, temperature=0.40)
    assert requests == [(0.15, "auto"), (0.40, "none")]


def test_wisdom_prompt_anchors_learning_and_preserves_boundaries():
    prompt = prompts.WISDOM_TUTOR_SYSTEM
    tone = prompt.split("\n4. ", 1)[1].split("\n5. ", 1)[0]
    assert all(part in tone for part in ("学长", "焦虑或受挫", "1–2 句", "具体卡点", "当前学习目标", "低门槛小动作",
                                          "纯寒暄", "轻松开场", "跑题闲聊", "上次进度"))
    progression = prompt.split("\n6. ", 1)[1].split("\n7. ", 1)[0]
    assert all(part in progression for part in (
        "卡住时", "pull_mistake_drill", "suggest_workspace_actions", "save_note_or_card_draft",
    ))
    assert "allow_answer_reveal" in prompt and "不得泄露原题答案" in prompt
    board = prompts.VISUAL_GUIDANCE
    assert all(part in board for part in ("interactive-html", "禁止黑底或深色背景", "外链 CDN", "</script>", "遵守第 2 条"))
