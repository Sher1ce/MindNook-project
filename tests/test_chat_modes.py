"""T31 双模式后端测试：auto 判定、tutor 结构、material 原文话术与 mode_used。"""
import json
import re

import pytest

from app.routers.agent import chat as router_chat
from app.config import get_settings
from app.services.platform import prompts
from app.services.agent import research, websearch
from app.services.agent.chat_router_helpers import chat_rules

TUTOR_HEADINGS = (
    "## 考查要点", "## 解题思路", "## 关键点", "## 步骤1",
    "## 方法总结", "## 答案", "## 易错点", "## 理解检查",
)
TUTOR_ANSWER = r"""## 考查要点
本题主要考查导数的定义与幂函数求导，需要掌握先求导函数再代入的算法。
知识点归类：导数定义、幂函数求导

## 解题思路
1. 明确函数表达式与所求点。
2. 求出导函数。
3. 代入求出导数值。

## 关键点
先求导函数，再代入 $x=1$。

## 步骤1：确定函数表达式
我们来看 $f(x)=x^2$，所求为 $f'(1)$。

## 步骤2：求导函数
由幂函数求导公式得 $f'(x)=2x$。

## 步骤3：代入求值
我们把指定点代入导函数。
$$
\begin{aligned}
f'(1)&=2\times 1\\
&=2
\end{aligned}
$$

## 方法总结
对于幂函数，你可以先求导函数，再代入指定点。

## 答案
$$
\boxed{f'(1)=2}
$$

## 易错点
注意，求导时不要漏掉系数 $2$。

## 理解检查
请你求出 $g(x)=x^3$ 的导函数。
"""
MATERIAL_ANSWER = "应力集中是局部应力增大的现象[1]。"


class ChatStub:
    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def chat(self, messages, **kwargs):
        self.calls.append(messages)
        return self.answer

    def chat_stream(self, messages, **kwargs):
        self.calls.append(messages)
        for index in range(0, len(self.answer), 5):
            yield self.answer[index:index + 5]


class SearchStub:
    def __init__(self):
        self.calls = []
        self.results = []

    def __call__(self, query, max_results=5, timeout=8.0):
        self.calls.append({"query": query, "max_results": max_results, "timeout": timeout})
        return [dict(item) for item in self.results]


class FetchStub:
    def __init__(self):
        self.calls = []

    def __call__(self, url, timeout=8.0):
        self.calls.append(url)
        return {
            "url": url, "title": "网页标题", "text": "网页正文讲的是解题方法与步骤，可用于参考。",
            "fetched_at": "2026-11-08T00:00:00+00:00",
        }


def parse_events(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    events = []
    for block in response.text.split("\n\n"):
        if not block.strip():
            continue
        name, payload = None, []
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[len("event: "):]
            elif line.startswith("data: "):
                payload.append(line[len("data: "):])
        assert name is not None
        events.append((name, json.loads("\n".join(payload))))
    return events


def deltas(events):
    return "".join(data["text"] for name, data in events if name == "delta")


def single(events, name):
    values = [data for event, data in events if event == name]
    assert len(values) == 1, (name, values)
    return values[0]


@pytest.fixture
def stream_path(client):
    response = client.post("/api/chat/sessions", json={})
    assert response.status_code == 200, response.text
    return f"/api/chat/sessions/{response.json()['id']}/messages/stream"


@pytest.fixture
def messages_path(stream_path):
    return stream_path.removesuffix("/stream")


@pytest.fixture
def stream_llm(monkeypatch):
    def install(answer):
        stub = ChatStub(answer)
        monkeypatch.setattr(research, "get_llm", lambda: stub)
        return stub
    return install


@pytest.fixture
def chat_llm(monkeypatch):
    def install(answer):
        stub = ChatStub(answer)
        monkeypatch.setattr(router_chat, "get_llm", lambda: stub)
        return stub
    return install


# ---------- auto 判定 ----------

@pytest.mark.parametrize("requested,documents,expected", [
    ("auto", ["doc-1"], "material"),
    ("auto", [], "tutor"),
    ("auto", None, "tutor"),
    ("material", [], "material"),
    ("material", ["doc-1"], "material"),
    ("tutor", [], "tutor"),
    ("tutor", ["doc-1"], "tutor"),
])
def test_resolve_mode(requested, documents, expected):
    assert research.resolve_mode(requested, documents) == expected


def test_stream_auto_with_documents_uses_material(client, document, stream_path, stream_llm):
    stub = stream_llm(MATERIAL_ANSWER)
    events = parse_events(client.post(stream_path, json={
        "content": "应力集中是什么？", "document_ids": [document["id"]], "web_search": "off",
    }))
    meta = single(events, "meta")

    assert meta["mode_used"] == "material"
    assert deltas(events) == MATERIAL_ANSWER
    assert single(events, "citations")["citations"][0]["document_id"] == document["id"]

    system = stub.calls[0][0]["content"]
    assert system.startswith(chat_rules("auto") + prompts.MATERIAL_SYSTEM)
    assert "\n资料上下文：\n[1] " in system
    for heading in TUTOR_HEADINGS:
        assert heading not in system


def test_stream_auto_without_documents_uses_tutor(client, stream_path, stream_llm):
    stub = stream_llm(TUTOR_ANSWER)
    events = parse_events(client.post(stream_path, json={
        "content": "讲解幂函数的导数定义与例题", "web_search": "off",
    }))
    meta = single(events, "meta")

    assert meta["mode_used"] == "tutor"
    assert deltas(events) == TUTOR_ANSWER

    system = stub.calls[0][0]["content"]
    assert system.startswith(chat_rules("auto") + prompts.TUTOR_SYSTEM)
    assert prompts.TUTOR_NO_CONTEXT in system
    assert "具体习题求解或证明辅导" in system
    assert "资料中未找到" not in system
    assert "资料中没有" not in system
    assert "[通用]" not in system and "[W1]" in system


@pytest.mark.parametrize("requested,use_document", [("material", False), ("tutor", True)])
def test_stream_explicit_mode_overrides_auto(
    client, document, stream_path, stream_llm, requested, use_document,
):
    stream_llm(TUTOR_ANSWER if requested == "tutor" else MATERIAL_ANSWER)
    body = {"content": "应力集中是什么？", "web_search": "off", "mode": requested}
    if use_document:
        body["document_ids"] = [document["id"]]
    meta = single(parse_events(client.post(stream_path, json=body)), "meta")
    assert meta["mode_used"] == requested


def test_auto_uses_inherited_session_documents(client, document, stream_llm):
    session = client.post("/api/chat/sessions", json={"document_ids": [document["id"]]}).json()
    stream_llm(MATERIAL_ANSWER)
    path = f"/api/chat/sessions/{session['id']}/messages/stream"
    meta = single(parse_events(client.post(path, json={
        "content": "应力集中是什么？", "web_search": "off",
    })), "meta")
    assert meta["mode_used"] == "material"


# ---------- tutor 仍走研究助理联网编排 ----------

def test_tutor_mode_still_researches_web(client, document, stream_path, stream_llm, monkeypatch):
    monkeypatch.setattr(get_settings(), "tavily_api_key", "test-key")
    search, fetch = SearchStub(), FetchStub()
    search.results = [{
        "title": "求导方法", "url": "https://example.com/derivative",
        "snippet": "幂函数求导方法", "score": 0.9,
    }]
    monkeypatch.setattr(websearch, "search_for_chat", search)
    monkeypatch.setattr(websearch, "fetch_page", fetch)
    monkeypatch.setattr(research, "rewrite_queries", lambda question, llm=None: ["求导方法"])

    answer = TUTOR_ANSWER.replace("3. 代入求出导数值。",
                                  "网页给出了求导方法[W1]，再代入求值。")
    stub = stream_llm(answer)
    events = parse_events(client.post(stream_path, json={
        "content": "资料外的数学教学方法", "web_search": "fallback", "document_ids": [document["id"]], "mode": "tutor",
    }))
    meta = single(events, "meta")

    assert meta["mode_used"] == "tutor"
    assert meta["web_search_used"] is True
    assert len(search.calls) == 1 and fetch.calls
    assert [item["index"] for item in single(events, "citations")["web_citations"]] == [1]
    assert deltas(events) == answer

    system = stub.calls[0][0]["content"]
    assert system.startswith(chat_rules("auto") + prompts.TUTOR_SYSTEM)
    assert prompts.TUTOR_WEB in system
    assert "具体习题求解或证明辅导" in system


# ---------- 非流式 ----------

def test_non_stream_auto_with_documents_uses_material(client, document, messages_path, chat_llm):
    stub = chat_llm(MATERIAL_ANSWER)
    result = client.post(messages_path, json={
        "content": "应力集中是什么？", "document_ids": [document["id"]],
    }).json()

    assert result["mode_used"] == "material"
    assert result["assistant_message"]["content"] == MATERIAL_ANSWER
    assert result["assistant_message"]["citations"][0]["index"] == 1
    system = stub.calls[0][0]["content"]
    assert system.startswith(chat_rules("auto") + prompts.MATERIAL_SYSTEM)
    assert "## 审题" not in system


def test_non_stream_auto_without_documents_uses_tutor(client, messages_path, chat_llm):
    stub = chat_llm(TUTOR_ANSWER)
    result = client.post(messages_path, json={"content": "讲解幂函数的导数定义与例题"}).json()

    assert result["mode_used"] == "tutor"
    assert result["assistant_message"]["content"] == TUTOR_ANSWER
    system = stub.calls[0][0]["content"]
    assert system.startswith(chat_rules("auto") + prompts.TUTOR_SYSTEM)
    assert "具体习题求解或证明辅导" in system


def test_legacy_non_stream_request_without_mode_keeps_material_prompt(
    client, document, messages_path, chat_llm,
):
    stub = chat_llm("旧回答[1]")
    body = {"content": "应力集中是什么？", "document_ids": [document["id"]]}
    assert "mode" not in body
    result = client.post(messages_path, json=body).json()

    assert result["mode_used"] == "material"
    assert result["assistant_message"]["content"] == "旧回答[1]"
    assert result["assistant_message"]["citations"][0]["index"] == 1
    system = stub.calls[0][0]["content"]
    # 旧请求（无 mode 字段、带资料）与双模式前的 material 提示词逐字一致。
    assert system.startswith(chat_rules("auto") + prompts.CHAT + "\n资料上下文：\n[1] ")


def test_non_stream_rejects_invalid_mode(client, messages_path):
    response = client.post(messages_path, json={"content": "问题", "mode": "weird"})
    assert response.status_code == 422
    assert client.get(messages_path).json() == []


# ---------- 提示词隔离 ----------

def test_material_prompt_never_uses_tutor_structure_or_refusal_conflict():
    for heading in TUTOR_HEADINGS:
        assert heading not in prompts.MATERIAL_SYSTEM
    assert "资料中未找到" in prompts.MATERIAL_SYSTEM
    assert "[1][2]" in prompts.MATERIAL_SYSTEM
    assert "[通用知识]" in prompts.MATERIAL_SYSTEM

    assert "资料中未找到" not in prompts.TUTOR_SYSTEM
    assert "资料中没有" not in prompts.TUTOR_SYSTEM
    assert "[通用]" not in prompts.TUTOR_SYSTEM
    assert "[W1]" in prompts.TUTOR_SYSTEM


# ---------- 权威参考的教学结构与原则 ----------

def test_tutor_prompt_adapts_structure_to_user_intent():
    system = prompts.TUTOR_SYSTEM
    assert "核心直觉 → 关键机制 → 具体示例或交互图解" in system
    assert "明确已知条件 → 关键思路与逐步演算 → 易错提醒" in system
    assert "闲聊、问候或情绪交流" in system and "不套用教学标题" in system
    assert "推导步骤须连续" in system
    assert "LaTeX" in system and "$...$" in system and "$$...$$" in system
    assert "[1][2]" in system and "[通用]" not in system and "[W1]" in system
    assert "不得编造" in system
    assert "不可信内容" in system


def test_tutor_v2_requires_dialogue_and_adaptive_explanations():
    system = prompts.TUTOR_SYSTEM
    for phrase in ("我们", "你", "鼓励", "注意", "现在问题来了", "我们来看",
                   "一次只检查一个关键点", "不连续抛多个问题", "没看懂", "必须换一种讲法",
                   "推导步骤须连续", "变量替换", "约分", "移项", "系数变化", "适用条件"):
        assert phrase in system
    assert "把唯一的检查题或小任务留在最后" in system
    assert "提出一个任务，留待学生作答" in system


def test_tutor_requires_latex_and_checks_the_derivative_definition():
    system = prompts.TUTOR_SYSTEM
    for command in (r"\begin{aligned}", r"\end{aligned}", "cases", r"\boxed{}", r"\frac{分子}{分母}"):
        assert command in system
    assert not any(ord(char) < 32 and char not in "\n\r\t" for char in system)
    assert "重要结论可标注依据" in system
    assert "分段题用 cases 重写题设" in system and "差商代入" in system
    assert "不得编造原文" in system
    assert "不能仅凭去心邻域内分支导函数的极限判定该点导数" in system
    assert "差商极限存在且有限，足以直接证明可导" in system


@pytest.mark.parametrize("phrases", [
    ("一次只讲一个知识点", "只训练一道题", "避免过度拓展", "不把未学内容当默认基础", "不猜测教材章节"),
    ("先给正确答案", "定位错误原因", "对比正误思路", "等学生再次回答后"),
    ("理解", "能模仿", "能独立完成", "借助提示的程度", "独立变式表现", "不能据此认定熟练"),
    ("限定适用条件", "不能仅凭去心邻域", "核实该点连续性", "回到导数定义核验"),
], ids=["scope", "mistake-feedback", "mastery-evidence", "theorem-conditions"])
def test_tutor_reference_teaching_requirements(phrases):
    assert all(phrase in prompts.TUTOR_SYSTEM for phrase in phrases)


def test_tutor_verifies_uncertain_conditions_before_full_solution():
    system = prompts.TUTOR_SYSTEM
    assert "优先核实题目，暂停完整解题结构" in system
    assert "只询问一个关键条件并等待确认" in system
    assert "不补造条件或强行证明错误命题" in system


def test_tutor_management_respects_available_capabilities_and_privacy():
    management = prompts.TUTOR_SYSTEM.split("学习管理（限当前实际能力）：", 1)[1].split("解题推导参考示例", 1)[0]
    for phrase in ("档案隐私", "不复述内部档案", "针对性变式", "等学生作答后再评估",
                   "现有测验、复习提交更新", "建议收录", "经典方法题", "综合技巧题", "易错陷阱题",
                   "不能声称“已收录”或编造编号", "历史错题复习", "现有复习入口",
                   "不能声称已设置定时提醒", "视频或动态演示", "不编造视频链接"):
        assert phrase in management
    assert "理解检查仍是最后一节" in management


def test_tutor_embeds_one_short_reference_example():
    system = prompts.TUTOR_SYSTEM
    assert system.count("<tutor_example>") == system.count("</tutor_example>") == 1
    example = system.split("<tutor_example>\n", 1)[1].split("\n</tutor_example>", 1)[0]
    assert len(example) <= 250
    positions = [example.index(heading) for heading in ("## 答案", "## 易错点", "## 理解检查")]
    assert positions == sorted(positions)
    assert r"|f(x)|\le|x|^3" in example and r"h^2\sin\frac1h" in example
    assert r"\begin{aligned}" in example and r"\end{aligned}" in example
    assert r"\boxed{f'(0)=0}" in example
    check = example.split("## 理解检查\n", 1)[1]
    assert "你" in check and "答案" not in check and r"\boxed" not in check


def test_tutor_answer_carries_full_structure(client, stream_path, stream_llm):
    stub = stream_llm(TUTOR_ANSWER)
    events = parse_events(client.post(stream_path, json={
        "content": "讲解幂函数的导数定义与例题", "web_search": "off",
    }))
    answer = deltas(events)
    positions = [answer.index(heading) for heading in TUTOR_HEADINGS]
    assert positions == sorted(positions)
    assert "知识点归类" in answer
    assert "## 步骤2" in answer and "## 步骤3" in answer
    assert "\\times" in answer
    assert r"\boxed{" in answer
    system = stub.calls[0][0]["content"]
    assert system.startswith(chat_rules("auto") + prompts.TUTOR_SYSTEM)


@pytest.mark.parametrize("streaming", [False, True], ids=["messages", "stream"])
def test_fake_tutor_v2_structure_through_chat_endpoints(client, stream_path, streaming):
    path = stream_path if streaming else stream_path.removesuffix("/stream")
    response = client.post(path, json={
        "content": "讲解幂函数的导数定义与例题", "mode": "tutor", "web_search": "off",
    })
    if streaming:
        events = parse_events(response)
        single(events, "done")
        assert single(events, "meta")["mode_used"] == "tutor"
        answer = deltas(events)
    else:
        assert response.status_code == 200, response.text
        assert response.json()["mode_used"] == "tutor"
        answer = response.json()["assistant_message"]["content"]

    headings = re.findall(r"^## .+$", answer, re.MULTILINE)
    assert headings == [
        "## 考查要点", "## 解题思路", "## 关键点",
        "## 步骤1：确定函数表达式", "## 步骤2：求导函数", "## 步骤3：代入求值",
        "## 方法总结", "## 答案", "## 易错点", "## 理解检查",
    ]
    assert "知识点归类" in answer
    assert re.search(r"^1\. .+\n2\. .+\n3\. ", answer, re.MULTILINE)
    assert r"\begin{aligned}" in answer and r"\end{aligned}" in answer
    assert "我们" in answer and "你" in answer and "[通用]" not in answer
    final_answer = answer.split("## 答案\n", 1)[1].split("## 易错点", 1)[0]
    assert "$$\n" in final_answer and r"\boxed{f'(1)=2}" in final_answer
    check = answer.split("## 理解检查\n", 1)[1].strip()
    assert check == "轮到你思考，请求出 $g(x)=x^3$ 的导函数。"
    assert "我们先" in answer and "独立完成下一道同类题" in answer
    assert "[1]" not in answer and "[W1]" not in answer
    messages = client.get(stream_path.removesuffix("/stream")).json()
    assert messages[-1]["content"] == answer
