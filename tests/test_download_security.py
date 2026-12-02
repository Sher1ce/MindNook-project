import socket

import httpx
import pytest
from sqlalchemy import func, select

from app.models import Document
from app.services.materials import downloads


@pytest.fixture
def network(monkeypatch):
    resolutions, requests = [], []
    addresses = {"example.com": ["93.184.216.34"]}
    responses = []

    def resolve(host, port, **kwargs):
        resolutions.append((host, port))
        values = addresses.get(host, [host])
        return [(socket.AF_INET6 if ":" in value else socket.AF_INET,
                 socket.SOCK_STREAM, 6, "", (value, port)) for value in values]

    def handle(self, request):
        requests.append(request)
        status, headers = responses.pop(0) if responses else (200, {})
        return httpx.Response(status, headers=headers, text="<article>公网学习资料</article>", request=request)

    monkeypatch.setattr(downloads.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    return addresses, responses, resolutions, requests


@pytest.mark.parametrize("route,field", [("ingest-url", "url"), ("ingest-arxiv", "pdf_url")])
@pytest.mark.parametrize("address", [
    "127.0.0.1", "0.0.0.0", "10.1.2.3", "172.16.1.1", "192.168.1.1",
    "169.254.169.254", "100.64.0.1", "224.0.0.1", "::1", "::", "fc00::1",
    "fe80::1", "::ffff:127.0.0.1", "::ffff:10.0.0.1",
    "fec0::1", "2002:7f00:1::1", "64:ff9b::7f00:1",
])
def test_import_rejects_nonpublic_targets(client, db_session, network, route, field, address):
    host = f"[{address}]" if ":" in address else address
    response = client.post(f"/api/documents/{route}", json={field: f"http://{host}/secret"})
    assert response.status_code == 422, response.text
    assert "公网" in response.json()["detail"]
    assert network[3] == []
    assert db_session.scalar(select(func.count()).select_from(Document)) == 0


@pytest.mark.parametrize("addresses", [
    ["127.0.0.1"], ["169.254.169.254"], ["93.184.216.34", "10.0.0.1"],
    ["2606:4700:4700::1111", "::1"], [],
])
def test_all_dns_answers_must_be_public(client, network, addresses):
    network[0]["example.com"] = addresses
    result = client.post("/api/documents/ingest-url", json={"url": "https://example.com"})
    assert result.status_code == 422
    assert network[3] == []


@pytest.mark.parametrize("location", [
    "http://127.0.0.1/secret", "http://169.254.169.254/metadata", "http://internal.test/",
    "https://[::1]/", "file:///secret", "ftp://example.com/", "http://[",
    "http://example.com:bad/",
])
@pytest.mark.parametrize("route,field", [("ingest-url", "url"), ("ingest-arxiv", "pdf_url")])
def test_redirects_are_validated_before_connecting(client, network, route, field, location):
    network[0]["internal.test"] = ["192.168.1.1"]
    network[1].append((302, {"location": location}))
    result = client.post(f"/api/documents/{route}", json={field: "https://example.com/start"})
    assert result.status_code == 422, result.text
    assert len(network[3]) == 1


@pytest.mark.parametrize("url", [
    "http://[", "http://", "http:///path", "file:///secret", "ftp://example.com",
    "http://example.com:bad", "http://example.com:65536", "http://example.com:0",
    "https://user:pass@example.com", "http://example.com\\@127.0.0.1/",
    "http://exam ple.com", "https://example.com/\nsecret",
])
@pytest.mark.parametrize("route,field", [("ingest-url", "url"), ("ingest-arxiv", "pdf_url")])
def test_malformed_urls_return_chinese_422(client, network, route, field, url):
    response = client.post(f"/api/documents/{route}", json={field: url})
    assert response.status_code == 422, response.text
    assert any("\u4e00" <= char <= "\u9fff" for char in response.json()["detail"])
    assert network[3] == []


def test_public_redirect_chain_pins_connection_ip_and_preserves_host_and_tls(network):
    addresses, responses, resolutions, requests = network
    addresses["cdn.example.com"] = ["2606:4700:4700::1111"]
    responses.extend([(301, {"location": "/next"}),
                      (307, {"location": "https://cdn.example.com:8443/final"})])
    result = downloads.download("https://example.com/start")
    assert result.status_code == 200
    assert resolutions == [("example.com", 443), ("example.com", 443), ("cdn.example.com", 8443)]
    assert [request.url.host for request in requests] == ["93.184.216.34", "93.184.216.34", "2606:4700:4700::1111"]
    assert [request.url.path for request in requests] == ["/start", "/next", "/final"]
    assert [request.headers["host"] for request in requests] == ["example.com", "example.com", "cdn.example.com:8443"]
    assert [request.extensions["sni_hostname"] for request in requests] == ["example.com", "example.com", "cdn.example.com"]


def test_same_host_redirect_rechecks_dns(client, network, monkeypatch):
    original = downloads.socket.getaddrinfo

    def rebinding(host, port, **kwargs):
        if network[3]:
            network[0][host] = ["127.0.0.1"]
        return original(host, port, **kwargs)

    monkeypatch.setattr(downloads.socket, "getaddrinfo", rebinding)
    network[1].append((302, {"location": "/second"}))
    assert client.post("/api/documents/ingest-url", json={"url": "https://example.com"}).status_code == 422
    assert len(network[3]) == 1


def test_connection_failure_tries_other_validated_addresses(network, monkeypatch):
    network[0]["example.com"] = ["2606:4700:4700::1111", "93.184.216.34"]
    attempts = []
    handle = httpx.HTTPTransport.handle_request

    def connect(self, request):
        attempts.append(request.url.host)
        if len(attempts) == 1:
            raise httpx.ConnectError("模拟 IPv6 无法连接")
        return handle(self, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", connect)
    assert downloads.download("https://example.com").status_code == 200
    assert attempts == ["2606:4700:4700::1111", "93.184.216.34"]
    assert network[2] == [("example.com", 443)]


def test_redirect_loop_is_bounded(client, network):
    network[1].extend([(302, {"location": "/loop"})] * (downloads.MAX_REDIRECTS + 1))
    response = client.post("/api/documents/ingest-url", json={"url": "https://example.com"})
    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert len(network[3]) == downloads.MAX_REDIRECTS + 1


def test_dns_failure_preserves_download_failure_contract(client, network, monkeypatch):
    def unavailable(*args, **kwargs):
        raise socket.gaierror("DNS unavailable")

    monkeypatch.setattr(downloads.socket, "getaddrinfo", unavailable)
    response = client.post("/api/documents/ingest-url", json={"url": "https://example.com"})
    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert network[3] == []


def test_httpx_invalid_url_returns_chinese_422(client, network, monkeypatch):
    def invalid(*args, **kwargs):
        raise httpx.InvalidURL("invalid URL")

    monkeypatch.setattr(httpx.Client, "stream", invalid)
    # 模拟流式下载建立连接时的 URL 校验失败。
    result = client.post("/api/documents/ingest-url", json={"url": "https://example.com"})
    assert result.status_code == 422
    assert "地址" in result.json()["detail"]


def test_fake_ip_range_allowed_but_private_ranges_rejected():
    from app.services.materials.downloads import public_address
    assert public_address("198.18.1.23") is True
    assert public_address("198.19.1.23") is True
    assert public_address("192.168.1.10") is False
    assert public_address("10.0.0.1") is False
    assert public_address("127.0.0.1") is False
    assert public_address("169.254.1.1") is False
