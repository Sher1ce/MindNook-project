"""???????????????????"""

import socket

import httpx
import pytest

from app.routers.agent import research as router_research
from app.services.materials import document_ingest as classify_service
from app.services.materials import downloads
from app.services.agent import websearch


# ---------- 1. SSRF 防护 ----------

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


# ---------- 2. 入库 ----------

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

    def low_confidence(db, user_id, text, hint, **kwargs):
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
