"""Offline coverage for hybrid search and WAF fallback."""
import json
import socket
from threading import Barrier, Event
from time import monotonic
from types import SimpleNamespace

import httpx
import pytest

from app.config import get_settings
from app.services.agent import research_web, web_search_sources, websearch
from app.services.materials import downloads

ARTICLE = "线性代数中，特征向量的方向在矩阵变换下保持不变。"


@pytest.fixture
def public_dns(monkeypatch):
    monkeypatch.setattr(downloads.socket, "getaddrinfo", lambda host, port, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
    ])


@pytest.fixture
def set_page_transport(monkeypatch):
    real_client = httpx.Client

    def install(handler):
        def mock_client(**kwargs):
            return real_client(transport=httpx.MockTransport(handler), **kwargs)

        monkeypatch.setattr(httpx, "Client", mock_client)

    return install


def test_fetch_page_uses_browser_headers_and_language(public_dns, set_page_transport):
    captured = {}

    def handle(request):
        captured["user-agent"] = request.headers.get("user-agent", "")
        captured["accept-language"] = request.headers.get("accept-language", "")
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text="<html><head><title>文档</title></head><body><p>正文内容足够长以供提取。</p></body></html>",
            request=request,
        )

    set_page_transport(handle)
    page = websearch.fetch_page("https://example.com/doc")
    assert page["title"] == "文档"
    assert "AI-learner" not in captured["user-agent"]
    assert "zh-CN" in captured["accept-language"]


@pytest.mark.parametrize("status,headers", [
    (401, {}),
    (406, {}),
    (429, {}),
    (503, {"server": "cloudflare"}),
])
def test_fetch_page_treats_waf_statuses_as_waf(public_dns, set_page_transport, status, headers):
    set_page_transport(lambda req: httpx.Response(status, headers=headers, request=req))
    with pytest.raises(websearch.PageFetchError) as exc:
        websearch.fetch_page("https://example.com/blocked")
    assert exc.value.reason == "waf"


@pytest.mark.parametrize("body", [
    "<html><title>Just a moment...</title><body>请开启JavaScript后继续访问</body></html>",
    "<html><title>安全验证</title><body>Verify you are human</body></html>",
])
def test_fetch_page_treats_challenge_html_as_waf(public_dns, set_page_transport, body):
    set_page_transport(
        lambda req: httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=body, request=req),
    )
    with pytest.raises(websearch.PageFetchError) as exc:
        websearch.fetch_page("https://example.com/challenge")
    assert exc.value.reason == "waf"


def test_search_and_fetch_tries_extra_results_when_top_three_hit_waf(monkeypatch):
    results = [
        {"title": f"站点{i}", "url": f"https://example.com/{i}", "snippet": f"摘要{i}：线性代数特征值"}
        for i in range(1, 6)
    ]
    monkeypatch.setattr(websearch, "search_for_chat", lambda *args, **kwargs: results)

    def fake_fetch(url, timeout=8.0):
        if url.endswith(("/1", "/2", "/3")):
            raise websearch.PageFetchError(websearch.WAF_FALLBACK_NOTE, reason="waf")
        return {
            "url": url,
            "title": f"可读正文 {url[-1]}",
            "text": "线性代数特征值与特征向量的完整推导过程说明。",
            "fetched_at": "2026-12-10T00:00:00+00:00",
        }

    monkeypatch.setattr(websearch, "fetch_page", fake_fetch)
    plan, _ = _run_research("线性代数特征值")
    assert plan.pages_read == 2
    assert plan.skip_reason is None
    assert plan.sources[0]["url"] == "https://example.com/4"
    assert plan.sources[1]["url"] == "https://example.com/5"


def _run_research(question):
    plan = SimpleNamespace(
        question=question,
        skip_reason=None,
        usage_today=0,
        web_searches=0,
        pages_read=0,
        fetch_note=None,
        results=[],
        sources=[],
    )
    events = list(research_web.search_and_fetch(plan, [question], lambda: True, lambda: 1))
    return plan, events


@pytest.mark.parametrize("query", ["Taylor theorem", "官方资料"])
def test_tavily_and_public_search_overlap_and_fuse_by_url(monkeypatch, query):
    monkeypatch.setattr(get_settings(), "tavily_api_key", "offline-key")
    overlap = Barrier(2, timeout=1)
    wiki_url = "https://en.wikipedia.org/wiki/Taylor_series"
    tavily = [{"url": f"https://example.com/{i}", "title": str(i), "content": ARTICLE} for i in range(5)]
    tavily[1] = {"url": f"{wiki_url}#Definition", "title": "Tavily copy"}

    def post(url, **kwargs):
        overlap.wait()
        return httpx.Response(200, json={"results": tavily}, request=httpx.Request("POST", url))

    def get(url, **kwargs):
        if url.startswith("https://en.wikipedia.org/"):
            overlap.wait()
            assert 0 < kwargs["timeout"] <= 1.5
            return httpx.Response(200, json={"pages": [
                {"key": "Taylor_series", "title": "Duplicate Wikipedia result"},
                {"key": "Taylor_theorem", "title": "Public result"},
            ]}, request=httpx.Request("GET", url))
        raise httpx.ConnectError("unavailable")

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(httpx, "get", get)
    results = websearch.search_for_chat(query, max_results=5)
    assert [result["title"] for result in results] == ["0", "Public result", "Tavily copy", "2", "3"]


@pytest.mark.parametrize("failure", [httpx.ReadTimeout("slow"), 429, 503, "hard-timeout"])
def test_tavily_failure_falls_back_to_free_search(monkeypatch, failure):
    monkeypatch.setattr(get_settings(), "tavily_api_key", "offline-key")
    release, started = Event(), Event()

    def post(url, **kwargs):
        started.set()
        if isinstance(failure, Exception):
            raise failure
        if failure == "hard-timeout":
            release.wait(2)
            return httpx.Response(200, json={"results": []}, request=httpx.Request("POST", url))
        return httpx.Response(failure, request=httpx.Request("POST", url))

    def get(url, **kwargs):
        assert started.is_set()
        return httpx.Response(200, json={"pages": [{"key": "Literature", "title": "Public source"}]},
                              request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(httpx, "get", get)
    try:
        results = websearch.search_for_chat("literature", max_results=1, timeout=1.0)
        assert results[0]["url"] == "https://en.wikipedia.org/wiki/Literature"
    finally:
        release.set()


def test_public_search_keeps_results_that_arrive_during_crossref_fallback(monkeypatch):
    crossref_started = Event()

    def get(url, **kwargs):
        if url.startswith("https://api.crossref.org/"):
            crossref_started.set()
            raise httpx.ConnectError("Crossref down")
        if url.startswith("https://en.wikipedia.org/"):
            assert crossref_started.wait(1)
            return httpx.Response(200, json={"pages": [{"key": "Literature", "title": "Public source"}]},
                                  request=httpx.Request("GET", url))
        raise httpx.ConnectError("Wikipedia down")

    monkeypatch.setattr(httpx, "get", get)
    assert websearch.search_for_chat("literature", timeout=1.0)[0]["title"] == "Public source"


def test_public_fallback_timeout_preserves_tavily_error_kind(monkeypatch):
    monkeypatch.setattr(get_settings(), "tavily_api_key", "offline-key")

    def post(url, **kwargs):
        return httpx.Response(503, request=httpx.Request("POST", url))

    def get(*args, **kwargs):
        raise httpx.ReadTimeout("Slow public provider")

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(httpx, "get", get)
    with pytest.raises(websearch.WebSearchError) as failure:
        websearch.search_for_chat("literature")
    assert failure.value.timed_out is False


def test_slow_public_supplement_does_not_delay_tavily_past_its_budget(monkeypatch):
    monkeypatch.setattr(get_settings(), "tavily_api_key", "offline-key")
    monkeypatch.setattr(web_search_sources, "_SUPPLEMENT_TIMEOUT", 0.1)
    release, started = Event(), Event()

    def public(*args):
        started.set()
        release.wait(2)
        return []

    def post(url, **kwargs):
        assert started.wait(1)
        results = [{"title": "Tavily hit", "url": "https://example.com/article", "content": ARTICLE}]
        return httpx.Response(200, json={"results": results}, request=httpx.Request("POST", url))

    monkeypatch.setattr(web_search_sources, "_search_free", public)
    monkeypatch.setattr(httpx, "post", post)
    try:
        start = monotonic()
        assert websearch.search_for_chat("Taylor theorem")[0]["title"] == "Tavily hit"
        assert monotonic() - start < 0.8
    finally:
        release.set()


def test_research_fetch_prioritizes_public_domains_and_preserves_search_order(monkeypatch):
    urls = ["https://wikipedia.org.example.com/", "https://example.com/", "https://en.wikipedia.org/wiki/Taylor_series",
            "https://arxiv.org/abs/2401.12345", "https://www.nasa.gov/learn"]
    monkeypatch.setattr(websearch, "search_for_chat", lambda *args: [{"url": url} for url in urls])
    fetched = []

    def fetch(url, timeout):
        fetched.append(url)
        return {"text": "Visible research text for a legitimate public source."}

    monkeypatch.setattr(websearch, "fetch_page", fetch)
    plan, _ = _run_research("Taylor series")
    assert sorted(fetched) == sorted(urls[2:])
    assert [result["url"] for result in plan.results] == urls
    assert [source["url"] for source in plan.sources] == urls[2:]


@pytest.mark.parametrize("scenario", [
    "success", "failure", "no-key", "no-time", "private-redirect", "login", "challenge-header", "captcha",
])
def test_research_uses_tavily_extract_only_for_eligible_waf_urls(monkeypatch, public_dns, set_page_transport, scenario):
    monkeypatch.setattr(get_settings(), "tavily_api_key", "" if scenario == "no-key" else "offline-key")
    if scenario == "no-time":
        monkeypatch.setattr(research_web, "FETCH_TIMEOUT", 0.5)
    start_url = "https://example.com/start"
    final_url = "https://publisher.example/article"
    monkeypatch.setattr(websearch, "search_for_chat", lambda *args: [
        {"title": "文章标题", "url": start_url, "snippet": "这是检索摘要。"},
    ])
    requests = []

    def handle(request):
        requests.append(request)
        if request.method == "POST":
            assert str(request.url) == "https://api.tavily.com/extract"
            assert request.headers["Authorization"] == "Bearer offline-key"
            assert request.headers["Accept-Encoding"] == "identity"
            payload = json.loads(request.content)
            assert payload["urls"] == [final_url]
            assert payload["extract_depth"] == "advanced"
            assert 1 <= payload["timeout"] < 5
            results = [
                {"url": "https://unrequested.example/article", "raw_content": "Unexpected result."},
                {"url": final_url, "raw_content": "这是 Tavily 提取的公开正文，包含可引用的完整段落。"},
            ]
            if scenario == "failure":
                results[1]["raw_content"] = "Access denied"
            return httpx.Response(200, json={"results": results}, request=request)
        if request.url.host == "r.jina.ai":
            assert str(request.url) == f"https://r.jina.ai/{final_url}"
            return httpx.Response(401, request=request)
        if request.url.path == "/start":
            target = "http://127.0.0.1/private" if scenario == "private-redirect" else f"{final_url}#section"
            return httpx.Response(302, headers={"location": target}, request=request)
        if scenario == "captcha":
            return httpx.Response(200, text="<h1>安全验证</h1><p>Verify you are human</p>", request=request)
        if scenario == "challenge-header":
            return httpx.Response(403, headers={"cf-mitigated": "challenge"}, request=request)
        return httpx.Response(401 if scenario == "login" else 403, request=request)

    set_page_transport(handle)
    plan, _ = _run_research("文章内容")
    expected = ["GET"] if scenario == "private-redirect" else ["GET", "GET"]
    if scenario in {"success", "failure"}:
        expected.append("POST")
    if scenario in {"failure", "no-key"}:
        expected.append("GET")
    assert [request.method for request in requests] == expected
    assert plan.pages_read == int(scenario == "success")
    if scenario == "success":
        assert plan.sources[0]["url"] == final_url
        assert "公开正文" in plan.sources[0]["excerpt"]
        assert plan.fetch_note is None
    elif scenario == "private-redirect":
        assert plan.sources == []
        assert plan.skip_reason == "fetch_failed"
    else:
        assert plan.fetch_note == websearch.WAF_FALLBACK_NOTE
        assert "检索摘要" in plan.sources[0]["excerpt"]


@pytest.mark.parametrize("raw,reused", [("正文" * 150, True), ("短" * 299, False), ("# Access denied\n" + ARTICLE * 20, False)])
def test_research_reuses_only_readable_tavily_raw_content(monkeypatch, raw, reused):
    monkeypatch.setattr(get_settings(), "tavily_api_key", "offline-key")
    url = "https://example.com/article"

    def post(endpoint, **kwargs):
        assert kwargs["json"]["include_raw_content"] is True
        return httpx.Response(200, json={"results": [
            {"title": "公开文章", "url": url, "content": ARTICLE, "raw_content": raw},
        ]}, request=httpx.Request("POST", endpoint))

    fetched = []
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(websearch, "fetch_page", lambda url, timeout: fetched.append(url) or {"text": ARTICLE})
    plan, _ = _run_research("特征向量")
    assert fetched == ([] if reused else [url])
    assert plan.pages_read == 1
    assert plan.sources[0]["excerpt"] == (raw if reused else ARTICLE)
    assert "raw_content" not in plan.results[0]


@pytest.mark.parametrize("host", ["www.zhihu.com", "blog.csdn.net", "mp.weixin.qq.com"])
def test_research_uses_extract_without_a_direct_request_for_known_domains(monkeypatch, host):
    url = f"https://{host}/article"
    lookalike = f"https://{host}.example.org/article"
    monkeypatch.setattr(websearch, "search_for_chat", lambda *args: [{"url": url}, {"url": lookalike}])
    direct, extracts = [], []
    monkeypatch.setattr(websearch, "fetch_page", lambda url, timeout: direct.append(url) or {"text": ARTICLE})

    def extract(urls, deadline):
        extracts.extend(urls)
        return {url: {"text": ARTICLE}}

    monkeypatch.setattr(websearch, "extract_waf_pages", extract)
    plan, _ = _run_research("特征向量")
    assert direct == [lookalike]
    assert extracts == [url]
    assert plan.pages_read == 2
    assert [source["url"] for source in plan.sources] == [url, lookalike]


@pytest.mark.parametrize("basic_content,elapsed,advanced_status,depths", [
    (None, 0, 200, ["basic", "advanced"]),
    ("Access denied", 1, 200, ["basic", "advanced"]),
    ("", 1, 503, ["basic", "advanced"]),
    ("", 4, 200, ["basic"]),
    (ARTICLE, 0, 200, ["basic"]),
])
def test_tavily_advanced_retry_respects_quality_and_shared_deadline(
    monkeypatch, basic_content, elapsed, advanced_status, depths,
):
    clock = SimpleNamespace(now=10.0)
    monkeypatch.setattr(web_search_sources, "time", SimpleNamespace(monotonic=lambda: clock.now))
    calls = []
    url = "https://example.com/article"

    def post(endpoint, **kwargs):
        depth = kwargs["json"]["search_depth"]
        calls.append((depth, kwargs["timeout"]))
        request = httpx.Request("POST", endpoint)
        if depth == "basic":
            clock.now += elapsed
            results = [] if basic_content is None else [{"url": url, "title": "Basic", "content": basic_content}]
            return httpx.Response(200, json={"results": results}, request=request)
        results = [{"url": url, "title": "Advanced", "raw_content": ARTICLE * 20}]
        return httpx.Response(advanced_status, json={"results": results}, request=request)

    monkeypatch.setattr(httpx, "post", post)
    results = web_search_sources.search_with_key("offline-key", "examples", 5, 8.0)
    assert calls == [(depth, 6.0 if depth == "basic" else 6.0 - elapsed) for depth in depths]
    assert len(results) == 1
    assert results[0]["title"] == ("Advanced" if "advanced" in depths and advanced_status == 200 else "Basic")


def test_slow_advanced_retry_preserves_basic_results(monkeypatch):
    monkeypatch.setattr(web_search_sources, "_ADVANCED_MIN_BUDGET", 0.05)
    release, started, finished = Event(), Event(), Event()

    def post(url, **kwargs):
        if kwargs["json"]["search_depth"] == "advanced":
            started.set()
            release.wait(2)
            finished.set()
        return httpx.Response(200, json={"results": [{"title": "Basic", "url": "https://example.com/article"}]},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    try:
        start = monotonic()
        results = web_search_sources.search_with_key("offline-key", "examples", 5, 0.6)
        assert monotonic() - start < 0.8
        assert started.is_set()
        assert results[0]["title"] == "Basic"
    finally:
        release.set()
        if started.is_set():
            assert finished.wait(1)


@pytest.mark.parametrize("has_key", [False, True])
def test_reader_fills_missing_pages_only(monkeypatch, public_dns, set_page_transport, has_key):
    first, missing = "https://example.com/first", "https://example.com/missing?lang=zh"
    monkeypatch.setattr(get_settings(), "tavily_api_key", "offline-key" if has_key else "")
    calls = []

    def handle(request):
        calls.append((request.method, str(request.url)))
        if request.method == "POST":
            return httpx.Response(200, json={"results": [{"url": first, "raw_content": ARTICLE}]})
        assert request.headers["X-Engine"] == "direct"
        assert "Authorization" not in request.headers and "Cookie" not in request.headers
        assert 0 < request.extensions["timeout"]["read"] <= 3
        return httpx.Response(200, text=f"Title: 可读正文\nURL Source: {missing}\n\nText Content:\n{ARTICLE}")

    set_page_transport(handle)
    urls = [first, f"{missing}#section"] if has_key else [f"{missing}#section"]
    pages = websearch.extract_waf_pages(urls, monotonic() + 8)
    expected = [("POST", "https://api.tavily.com/extract")] if has_key else []
    assert calls == expected + [("GET", f"https://r.jina.ai/{missing}")]
    assert set(pages) == set(urls)
    assert pages[urls[-1]] == {"url": missing, "text": ARTICLE}


@pytest.mark.parametrize("key", ["", "offline-key"])
def test_reader_skips_private_targets_and_insufficient_budget(monkeypatch, set_page_transport, key):
    monkeypatch.setattr(get_settings(), "tavily_api_key", key)
    monkeypatch.setattr(downloads.socket, "getaddrinfo", lambda host, port, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.10", port)),
    ])
    calls = []
    set_page_transport(lambda request: calls.append(request) or httpx.Response(500))
    urls = ["https://internal.example/private", "https://127.0.0.1/", "https://user:pass@example.com/"]
    assert websearch.extract_waf_pages(urls, monotonic() + 3) == {}
    assert websearch.extract_waf_pages(["https://example.com/open"], monotonic() + 2.4) == {}
    assert calls == []


@pytest.mark.parametrize("status,body", [
    (200, "Title: Access denied\nMarkdown Content:\n" + ARTICLE),
    (200, "Title: A page\nWarning: This page may require CAPTCHA\nMarkdown Content:\n" + ARTICLE),
    (200, "Title: A page\nMarkdown Content:\n## Verify you are human"),
    (302, ""),
])
def test_reader_rejects_challenge_pages_and_redirects(public_dns, set_page_transport, status, body):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(status, text=body, headers={"location": "http://127.0.0.1/"})

    set_page_transport(handle)
    assert websearch.extract_waf_pages(["https://example.com/page"], monotonic() + 3) == {}
    assert len(calls) == 1


def test_reader_truncates_stream_at_page_byte_limit(monkeypatch, public_dns, set_page_transport):
    monkeypatch.setattr(websearch, "MAX_PAGE_BYTES", 32)

    class LongPage(httpx.SyncByteStream):
        def __iter__(self):
            yield b"Public content. "
            yield b"x" * 64
            pytest.fail("Reader kept consuming the stream past MAX_PAGE_BYTES")

    set_page_transport(lambda request: httpx.Response(200, stream=LongPage(), headers={"content-length": "80"}))
    url = "https://example.com/page"
    assert websearch.extract_waf_pages([url], monotonic() + 3)[url]["text"] == "Public content. " + "x" * 16
