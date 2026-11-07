"""研究助理 + 流式输出后端测试：全部离线，mock Tavily 与网页抓取。"""
import json
import socket

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app import router_research
from app.config import Settings, get_settings
from app.llm import LLMError, LLMNotConfigured
from app.models import WebUsage
from app.services import classify as classify_service
from app.services import downloads, research, websearch

QUESTION = "2026 年诺贝尔物理学奖颁给了谁？"
REWRITTEN = "2026 诺贝尔物理学奖"
WEB_URL = "https://www.nobelprize.org/prizes/physics/2026/"
FETCH_TEXT = (
    "2026 年诺贝尔物理学奖授予三位科学家。\n\n"
    "他们因在量子光学领域的开创性贡献获奖。\n\n"
    "评奖委员会表示，相关研究为量子计算奠定了基础。\n\n"
    "颁奖仪式将于 12 月在斯德哥尔摩举行。"
)


# ---------- 测试替身 ----------

class SearchStub:
    def __init__(self):
        self.calls = []
        self.results = []
        self.responses = []
        self.error = None

    def __call__(self, query, max_results=5, timeout=8.0):
        self.calls.append({"query": query, "max_results": max_results, "timeout": timeout})
        if self.error is not None:
            raise self.error
        if self.responses:
            return self.responses.pop(0)
        return [dict(item) for item in self.results]


def make_page(url):
    return {
        "url": url, "title": "诺贝尔物理学奖 2026", "text": FETCH_TEXT,
        "fetched_at": "2026-11-08T00:00:00+00:00",
    }


class FetchStub:
    def __init__(self):
        self.calls = []
        self.error = None
        self.overrides = {}

    def __call__(self, url, timeout=8.0):
        self.calls.append({"url": url, "timeout": timeout})
        if url in self.overrides:
            value = self.overrides[url]
            if isinstance(value, Exception):
                raise value
            return dict(value)
        if self.error is not None:
            raise self.error
        return make_page(url)


class StubLLM:
    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def chat(self, messages, json_mode=False, temperature=0.3, max_tokens=2000):
        self.calls.append(messages)
        return self.answer

    def chat_stream(self, messages, temperature=0.3, max_tokens=2000):
        self.calls.append(messages)
        # 切成小段，确保引用编号会跨增量到达。
        for index in range(0, len(self.answer), 3):
            yield self.answer[index:index + 3]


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


def event_names(events):
    return [name for name, _ in events]


def deltas(events):
    return "".join(data["text"] for name, data in events if name == "delta")


def single(events, name):
    values = [data for event, data in events if event == name]
    assert len(values) == 1, (name, event_names(events))
    return values[0]


# ---------- fixtures ----------

@pytest.fixture
def stream_path(client):
    response = client.post("/api/chat/sessions", json={})
    assert response.status_code == 200
    return f"/api/chat/sessions/{response.json()['id']}/messages/stream"


@pytest.fixture
def messages_path(stream_path):
    return stream_path.removesuffix("/stream")


@pytest.fixture
def web_config(monkeypatch):
    monkeypatch.setattr(get_settings(), "tavily_api_key", "test-key")
    monkeypatch.setattr(get_settings(), "web_usage_daily_limit", 50)


@pytest.fixture
def web_search(monkeypatch):
    stub = SearchStub()
    monkeypatch.setattr(websearch, "search_for_chat", stub)
    return stub


@pytest.fixture
def page_fetch(monkeypatch):
    stub = FetchStub()
    monkeypatch.setattr(websearch, "fetch_page", stub)
    return stub


@pytest.fixture
def llm(monkeypatch):
    def install(answer):
        stub = StubLLM(answer)
        monkeypatch.setattr(research, "get_llm", lambda: stub)
        return stub
    return install


@pytest.fixture
def rewritten(monkeypatch):
    def install(queries=None):
        values = list(queries or [REWRITTEN])
        monkeypatch.setattr(research, "rewrite_queries", lambda question, llm=None: list(values))
        return values
    return install


# ---------- 1. 事件序列 ----------

def test_stream_event_sequence_and_persistence(client, document, stream_path, messages_path, llm):
    answer = "应力集中是局部应力增大的现象[1]。"
    stub = llm(answer)
    response = client.post(stream_path, json={
        "content": "应力集中是什么？", "document_ids": [document["id"]],
    })
    events = parse_events(response)
    names = event_names(events)

    assert names[0] == "stage"
    assert events[0][1] == {"stage": "local_search", "detail": "正在检索本地资料…"}
    stages = [data["stage"] for name, data in events if name == "stage"]
    assert stages == ["local_search", "generate"]
    assert names[-3:] == ["citations", "meta", "done"]
    assert names.count("delta") > 1
    assert "error" not in names

    content = deltas(events)
    assert content == answer

    citations = single(events, "citations")
    assert citations["citations"][0]["index"] == 1
    assert citations["citations"][0]["document_id"] == document["id"]
    assert citations["web_citations"] == []

    meta = single(events, "meta")
    assert meta["web_search_used"] is False
    assert meta["web_searches"] == 0
    assert meta["pages_read"] == 0
    assert meta["coverage"] >= 0.34
    assert meta["skip_reason"] == "hit_local"
    assert meta["usage_today"] == 0
    assert meta["usage_limit"] == 50
    assert meta["suggest_ingest"] == []

    done = single(events, "done")
    history = client.get(messages_path).json()
    assert len(history) == 2
    assert history[1]["id"] == done["message_id"]
    assert history[1]["content"] == content
    assert history[1]["citations"] == citations["citations"]
    assert history[1]["web_search_skipped_reason"] == "hit_local"
    assert stub.calls and "资料上下文" in stub.calls[0][0]["content"]


# ---------- 2. off / 覆盖度足够不联网 ----------

def test_web_search_off_never_calls_network(
    client, stream_path, web_config, web_search, page_fetch, llm,
):
    llm("资料中未找到")
    web_search.error = AssertionError("off 不得调用 Tavily")
    page_fetch.error = AssertionError("off 不得抓取网页")
    response = client.post(stream_path, json={"content": QUESTION, "web_search": "off"})
    events = parse_events(response)
    meta = single(events, "meta")

    assert web_search.calls == [] and page_fetch.calls == []
    assert meta["skip_reason"] == "off"
    assert meta["web_search_used"] is False
    assert meta["web_searches"] == 0
    assert meta["pages_read"] == 0
    assert meta["usage_today"] == 0
    assert deltas(events) == "资料中未找到"
    assert "web_search" not in [data["stage"] for name, data in events if name == "stage"]


@pytest.mark.parametrize("mode", ["auto", "material", "tutor"])
def test_stream_accepts_research_modes(client, stream_path, llm, mode):
    llm("按模式回答")
    events = parse_events(client.post(
        stream_path, json={"content": "普通问题", "web_search": "off", "mode": mode},
    ))
    assert "done" in event_names(events)
    assert deltas(events) == "按模式回答"


@pytest.mark.parametrize("payload", [{"mode": "weird"}, {"web_search": "always"}])
def test_stream_rejects_invalid_options(client, stream_path, payload):
    response = client.post(stream_path, json={"content": "普通问题", **payload})
    assert response.status_code == 422
    assert client.get(stream_path.removesuffix("/stream")).json() == []


def test_sufficient_local_coverage_skips_web(
    client, document, stream_path, web_config, web_search, page_fetch, llm,
):
    llm("应力集中是局部应力增大的现象[1]。")
    web_search.error = AssertionError("覆盖度足够不得联网")
    page_fetch.error = AssertionError("覆盖度足够不得抓取")
    response = client.post(stream_path, json={"content": "应力集中是什么？"})
    meta = single(parse_events(response), "meta")

    assert web_search.calls == [] and page_fetch.calls == []
    assert meta["skip_reason"] == "hit_local"
    assert meta["coverage"] >= 0.34
    assert meta["web_search_used"] is False


# ---------- 3. 搜索 + 抓取 + 引用 ----------

def test_insufficient_coverage_searches_and_reads_page(
    client, stream_path, messages_path, web_config, rewritten, web_search, page_fetch, llm,
    db_session,
):
    rewritten()
    web_search.results = [{
        "title": "诺贝尔物理学奖 2026", "url": WEB_URL,
        "snippet": "2026 年诺贝尔物理学奖授予三位科学家", "score": 0.9,
    }]
    answer = "2026 年诺贝尔物理学奖授予三位科学家[W1][W9][9]。"
    stub = llm(answer)
    response = client.post(stream_path, json={"content": QUESTION})
    events = parse_events(response)
    meta = single(events, "meta")

    assert web_search.calls == [{"query": REWRITTEN, "max_results": 5, "timeout": 8.0}]
    assert page_fetch.calls == [{"url": WEB_URL, "timeout": 8.0}]
    assert meta["web_search_used"] is True
    assert meta["web_searches"] == 1
    assert meta["pages_read"] == 1
    assert meta["coverage"] == 0.0
    assert meta["skip_reason"] is None
    assert meta["usage_today"] == 1
    assert meta["usage_limit"] == 50
    assert [item["url"] for item in meta["suggest_ingest"]] == [WEB_URL]
    assert meta["suggest_ingest"][0]["reason"] == "已阅读该页正文，建议入库以便后续引用"

    citations = single(events, "citations")
    assert citations["citations"] == []
    assert [item["index"] for item in citations["web_citations"]] == [1]
    assert citations["web_citations"][0]["domain"] == "www.nobelprize.org"
    assert set(citations["web_citations"][0]) == {"index", "title", "url", "domain", "fetched_at"}
    # 伪造的 [W9]/[9] 被移除，正文与增量拼接一致。
    assert deltas(events) == "2026 年诺贝尔物理学奖授予三位科学家[W1]。"

    # 网页正文只进入低信任数据消息，不进入 system 提示。
    generation = stub.calls[0]
    assert generation[0]["role"] == "system"
    assert "量子光学" not in generation[0]["content"]
    external = [message for message in generation if message["content"].startswith("[外部网页正文")][0]
    assert "[W1]" in external["content"]
    assert "量子光学" in external["content"]
    assert generation[-1] == {"role": "user", "content": QUESTION}

    usage = db_session.scalar(select(WebUsage.count).where(
        WebUsage.user_id == get_settings().default_user_id,
        WebUsage.date == research.today(),
    ))
    assert usage == 1
    stored = client.get(messages_path).json()[1]
    assert stored["web_search_used"] is True
    assert stored["web_search_query"] == REWRITTEN
    assert stored["web_search_skipped_reason"] is None
    assert stored["web_citations"] == citations["web_citations"]


def test_two_searches_count_as_one_message(
    client, stream_path, web_config, rewritten, web_search, page_fetch, llm, db_session,
):
    rewritten(["查询一", "查询二"])
    web_search.responses = [
        [{"title": "一", "url": "https://one.example/a", "snippet": "摘要一", "score": 0.9}],
        [{"title": "二", "url": "https://two.example/b", "snippet": "摘要二", "score": 0.8}],
    ]
    llm("两个网页的结论[W1][W2]。")
    response = client.post(stream_path, json={"content": QUESTION})
    events = parse_events(response)
    meta = single(events, "meta")

    assert [call["query"] for call in web_search.calls] == ["查询一", "查询二"]
    assert meta["web_searches"] == 2
    assert meta["pages_read"] == 2
    assert meta["usage_today"] == 1
    assert [item["index"] for item in single(events, "citations")["web_citations"]] == [1, 2]
    usage = db_session.scalar(select(WebUsage.count).where(
        WebUsage.user_id == get_settings().default_user_id,
        WebUsage.date == research.today(),
    ))
    assert usage == 1


# ---------- 4. 额度 ----------

def test_budget_exceeded_skips_network_and_still_answers(
    client, stream_path, web_config, web_search, page_fetch, llm, db_session,
):
    db_session.add(WebUsage(user_id=get_settings().default_user_id,
                            date=research.today(), count=50))
    db_session.commit()
    llm("仅使用本地资料回答")
    web_search.error = AssertionError("额度用尽不得联网")
    page_fetch.error = AssertionError("额度用尽不得抓取")
    response = client.post(stream_path, json={"content": QUESTION})
    events = parse_events(response)
    meta = single(events, "meta")

    assert web_search.calls == [] and page_fetch.calls == []
    assert meta["skip_reason"] == "budget_exceeded"
    assert meta["usage_today"] == 50
    assert meta["usage_limit"] == 50
    assert meta["web_searches"] == 0
    assert deltas(events) == "仅使用本地资料回答"
    assert "done" in event_names(events)
    count = db_session.scalar(select(WebUsage.count).where(
        WebUsage.user_id == get_settings().default_user_id,
        WebUsage.date == research.today(),
    ))
    assert count == 50


def test_budget_limit_stops_second_message(
    client, stream_path, web_config, rewritten, web_search, page_fetch, llm, monkeypatch,
):
    monkeypatch.setattr(get_settings(), "web_usage_daily_limit", 1)
    rewritten()
    web_search.results = [{"title": "一", "url": WEB_URL, "snippet": "摘要", "score": 0.9}]
    llm("联网回答[W1]。")

    first = single(parse_events(client.post(stream_path, json={"content": QUESTION})), "meta")
    second_response = client.post(stream_path, json={"content": QUESTION})
    second_events = parse_events(second_response)
    second = single(second_events, "meta")

    assert first["usage_today"] == 1 and first["usage_limit"] == 1
    assert len(web_search.calls) == 1
    assert second["skip_reason"] == "budget_exceeded"
    assert second["usage_today"] == 1
    assert len(web_search.calls) == 1
    assert "done" in event_names(second_events)


def test_web_usage_limit_configuration(monkeypatch):
    assert Settings(_env_file=None).web_usage_daily_limit == 50
    assert Settings(_env_file=None, web_usage_daily_limit=3).web_usage_daily_limit == 3
    monkeypatch.setenv("WEB_USAGE_DAILY_LIMIT", "7")
    assert Settings(_env_file=None).web_usage_daily_limit == 7
    with pytest.raises(ValidationError):
        Settings(_env_file=None, web_usage_daily_limit=-1)


# ---------- 5. 失败降级 ----------

def test_fetch_failure_degrades_to_local_answer(
    client, stream_path, web_config, rewritten, web_search, page_fetch, llm,
):
    rewritten()
    web_search.results = [{"title": "一", "url": WEB_URL, "snippet": "摘要", "score": 0.9}]
    page_fetch.error = websearch.PageFetchError("网页抓取超时", reason="timeout")
    llm("网页抓取失败，改用本地资料。")
    response = client.post(stream_path, json={"content": QUESTION})
    events = parse_events(response)
    meta = single(events, "meta")

    assert meta["web_searches"] == 1
    assert meta["pages_read"] == 0
    assert meta["web_search_used"] is False
    assert meta["skip_reason"] == "fetch_failed"
    assert meta["usage_today"] == 1
    assert single(events, "citations")["web_citations"] == []
    assert deltas(events) == "网页抓取失败，改用本地资料。"
    assert meta["suggest_ingest"][0]["reason"] == "搜索结果与问题相关，建议入库补充本地资料"
    assert "done" in event_names(events)


@pytest.mark.parametrize("timed_out,reason", [(True, "timeout"), (False, "error")])
def test_search_failure_degrades_to_local_answer(
    client, stream_path, web_config, rewritten, web_search, page_fetch, llm,
    timed_out, reason,
):
    rewritten()
    web_search.error = websearch.WebSearchError("搜索失败", timed_out=timed_out)
    llm("搜索失败后的本地回答。")
    events = parse_events(client.post(stream_path, json={"content": QUESTION}))
    meta = single(events, "meta")

    assert meta["skip_reason"] == reason
    assert meta["web_searches"] == 0
    assert meta["pages_read"] == 0
    assert meta["web_search_used"] is False
    assert meta["usage_today"] == 1
    assert page_fetch.calls == []
    assert deltas(events) == "搜索失败后的本地回答。"
    assert "done" in event_names(events)


def test_partial_fetch_failure_uses_remaining_pages(
    client, stream_path, web_config, rewritten, web_search, page_fetch, llm,
):
    rewritten()
    urls = ["https://one.example/a", "https://two.example/b", "https://three.example/c"]
    web_search.results = [
        {"title": f"网页{index}", "url": url, "snippet": "摘要", "score": 0.9}
        for index, url in enumerate(urls, 1)
    ]
    page_fetch.overrides[urls[0]] = websearch.PageFetchError("抓取失败", reason="error")
    llm("依据后两页回答[W1][W2]。")
    events = parse_events(client.post(stream_path, json={"content": QUESTION}))
    meta = single(events, "meta")

    assert meta["pages_read"] == 2
    assert meta["web_search_used"] is True
    assert meta["skip_reason"] is None
    assert [item["index"] for item in single(events, "citations")["web_citations"]] == [1, 2]
    assert [item["url"] for item in single(events, "citations")["web_citations"]] == urls[1:]


# ---------- 6. SSRF 防护 ----------

@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://127.1.2.3/", "http://0.0.0.0/", "http://10.1.2.3/",
    "http://172.16.0.1/", "http://192.168.1.1/", "http://169.254.169.254/latest",
    "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://93.184.216.34/",
    "https://93.184.216.34/page", "ftp://example.com/a", "file:///etc/passwd",
    "https://user:pass@example.com/", "https://example.com:bad/", "//example.com/a",
])
def test_fetch_page_rejects_private_literal_and_non_http(url):
    with pytest.raises(websearch.PageFetchError) as failure:
        websearch.fetch_page(url)
    assert failure.value.reason == "blocked"


def test_fetch_page_rejects_hostname_resolving_private(monkeypatch):
    def resolve(host, port, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port))]

    monkeypatch.setattr(downloads.socket, "getaddrinfo", resolve)
    with pytest.raises(websearch.PageFetchError) as failure:
        websearch.fetch_page("http://internal.example/page")
    assert failure.value.reason == "blocked"
    assert "公网" in str(failure.value)


@pytest.mark.parametrize("location", [
    "http://127.0.0.1/secret", "http://[::1]/secret", "http://internal.test/secret",
])
def test_fetch_page_validates_each_redirect_hop(monkeypatch, location):
    requests = []

    def resolve(host, port, **kwargs):
        addresses = {"example.com": ["93.184.216.34"], "internal.test": ["192.168.1.5"]}
        values = addresses.get(host, [host])
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (value, port)) for value in values]

    def handle(self, request):
        requests.append(request.url.host)
        return httpx.Response(302, headers={"location": location}, request=request)

    monkeypatch.setattr(downloads.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    with pytest.raises(websearch.PageFetchError) as failure:
        websearch.fetch_page("https://example.com/start")
    assert failure.value.reason == "blocked"
    assert len(requests) == 1


def test_fetch_page_extracts_title_and_body(monkeypatch):
    html = (
        "<html><head><title>量子光学获奖</title></head><body><article>"
        "<p>2026 年诺贝尔物理学奖授予三位科学家。</p>"
        "<p>他们因量子光学领域的开创性贡献获奖。</p>"
        "<p>相关研究为量子计算奠定了基础。</p>"
        "<p>颁奖仪式将于 12 月在斯德哥尔摩举行。</p>"
        "</article></body></html>"
    )

    def handle(self, request):
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"},
                              text=html, request=request)

    monkeypatch.setattr(downloads.socket, "getaddrinfo", lambda host, port, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
    ])
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    result = websearch.fetch_page("https://example.com/award")
    assert result["url"] == "https://example.com/award"
    assert result["title"] == "量子光学获奖"
    assert "量子光学" in result["text"]
    assert result["fetched_at"]


# ---------- 7. 引用校验 / 改写 ----------

def test_forged_local_and_web_citations_are_removed(client, document, stream_path, llm):
    llm("结论[1][9][W1][W9]。")
    events = parse_events(client.post(stream_path, json={
        "content": "应力集中是什么？", "web_search": "off",
        "document_ids": [document["id"]],
    }))
    assert deltas(events) == "结论[1]。"
    citations = single(events, "citations")
    assert [item["index"] for item in citations["citations"]] == [1]
    assert citations["web_citations"] == []


def test_rewrite_queries_falls_back_and_limits(monkeypatch):
    class RewriteLLM:
        def __init__(self, payload):
            self.payload = payload

        def chat(self, messages, json_mode=False, **kwargs):
            if isinstance(self.payload, Exception):
                raise self.payload
            return self.payload

    monkeypatch.setattr(research, "get_llm", lambda: RewriteLLM(LLMError("模型失败")))
    assert research.rewrite_queries(QUESTION) == [QUESTION]

    monkeypatch.setattr(research, "get_llm", lambda: RewriteLLM("不是 JSON"))
    assert research.rewrite_queries(QUESTION) == [QUESTION]

    payload = json.dumps({"queries": ["甲", "甲", "乙", "丙", ""]}, ensure_ascii=False)
    monkeypatch.setattr(research, "get_llm", lambda: RewriteLLM(payload))
    assert research.rewrite_queries(QUESTION) == ["甲", "乙"]


def test_select_paragraphs_prefers_query_terms_and_caps_size():
    text = "\n".join([
        "完全无关的段落，只谈天气与交通。",
        "诺贝尔物理学奖授予量子光学研究者。",
        "其他内容同样无关。",
        "量子光学研究为量子计算奠定基础。",
    ])
    selected = research.select_paragraphs("诺贝尔 量子光学", text, limit=2)
    assert "诺贝尔物理学奖" in selected and "量子光学研究" in selected
    assert "天气" not in selected
    long_text = "\n".join(f"第{i}段 " + "内容" * 500 for i in range(20))
    assert len(research.select_paragraphs("内容", long_text)) <= research.MAX_PAGE_EXCERPT


# ---------- 8. 入库 ----------

def html_response(title="诺贝尔奖官网"):
    body = "<html><head><title>%s</title></head><body><article>%s</article></body></html>" % (
        title, "2026 年诺贝尔物理学奖授予三位科学家。" * 30,
    )
    return httpx.Response(200, text=body, request=httpx.Request("GET", "https://example.com/award"))


def test_ingest_is_idempotent_and_auto_classifies(client, monkeypatch):
    subject = client.post("/api/subjects", json={"name": "物理"}).json()
    calls = []

    def download(url):
        calls.append(url)
        return html_response()

    monkeypatch.setattr(router_research, "download", download)
    first = client.post("/api/research/ingest", json={"url": "https://example.com/award", "tags": ["诺奖"]})
    assert first.status_code == 200, first.text
    document = first.json()
    assert document["already_exists"] is False
    assert document["source_type"] == "url"
    assert document["source_url"] == "https://example.com/award"
    assert document["status"] == "ready"
    assert document["title"] == "诺贝尔奖官网"
    assert document["tags"] == ["诺奖"]
    assert document["subject_id"] == subject["id"]
    assert document["classification"]["auto"] is True
    assert document["classification"]["needs_confirmation"] is False

    second = client.post("/api/research/ingest", json={"url": "https://example.com/award"})
    assert second.status_code == 200
    assert second.json()["already_exists"] is True
    assert second.json()["id"] == document["id"]
    assert calls == ["https://example.com/award"]
    assert len(client.get("/api/documents").json()) == 1


def test_ingest_low_confidence_returns_candidates(client, monkeypatch):
    subject = client.post("/api/subjects", json={"name": "物理"}).json()
    candidates = {
        "subjects": [{"id": subject["id"], "name": "物理"}],
        "chapters": [], "knowledge_points": [],
    }

    def low_confidence(db, user_id, text, hint):
        return {
            "subject_id": subject["id"], "subject_name": "物理",
            "chapter_id": None, "chapter_name": None, "knowledge_point_ids": [],
            "confidence": 0.4, "reason": "无法确定", "needs_confirmation": True,
            "candidates": candidates,
        }

    monkeypatch.setattr(classify_service, "classify", low_confidence)
    monkeypatch.setattr(router_research, "download", lambda url: html_response())
    result = client.post("/api/research/ingest", json={"url": "https://example.com/award"}).json()
    assert result["subject_id"] is None
    assert result["classification"]["needs_confirmation"] is True
    assert result["classification"]["candidates"] == candidates
    assert result["classification"]["auto"] is False
    assert result["needs_confirmation"] is True
    assert result["candidates"] == candidates


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/a", "javascript:alert(1)"])
def test_ingest_rejects_unsafe_url_without_storing(client, url):
    response = client.post("/api/research/ingest", json={"url": url})
    assert response.status_code == 422
    assert client.get("/api/documents").json() == []


def test_ingest_download_failure_returns_failed_document(client, monkeypatch):
    def fail(url):
        raise httpx.ConnectError("连接失败")

    monkeypatch.setattr(router_research, "download", fail)
    first = client.post("/api/research/ingest", json={"url": "https://example.com/down"})
    assert first.status_code == 200, first.text
    document = first.json()
    assert document["status"] == "failed" and document["error"]
    assert document["classification"] is None

    second = client.post("/api/research/ingest", json={"url": "https://example.com/down"})
    assert second.status_code == 200
    assert second.json()["already_exists"] is True
    assert second.json()["id"] == document["id"]


# ---------- 9. 错误事件 / 非流式兼容 ----------

def test_stream_emits_error_event_when_llm_unavailable(client, stream_path, messages_path, monkeypatch):
    def unavailable():
        raise LLMNotConfigured("未配置 DEEPSEEK_API_KEY，请在 .env 中填写后重启")

    monkeypatch.setattr(research, "get_llm", unavailable)
    events = parse_events(client.post(stream_path, json={"content": "普通问题"}))
    assert event_names(events)[-1] == "error"
    assert "DEEPSEEK_API_KEY" in events[-1][1]["detail"]
    assert "done" not in event_names(events)
    assert client.get(messages_path).json() == []


def test_non_stream_endpoint_keeps_off_default(
    client, stream_path, messages_path, web_config, web_search, llm,
):
    llm("本地回答")
    response = client.post(messages_path, json={"content": "普通问题"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["web_search_skipped_reason"] == "off"
    assert result["web_search_used"] is False
    assert web_search.calls == []
    assert len(client.get(messages_path).json()) == 2
