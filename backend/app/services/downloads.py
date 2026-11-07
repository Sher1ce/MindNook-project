"""Public-network downloads with validated, pinned addresses on every hop."""
import ipaddress
import socket
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException

MAX_REDIRECTS = 10


def public_address(value: str) -> bool:
    address = ipaddress.ip_address(value)
    if isinstance(address, ipaddress.IPv6Address):
        if address.is_site_local:
            return False
        address = address.ipv4_mapped or address
    return address.is_global and not address.is_multicast and not address.is_reserved


def resolve_target(value: str) -> tuple[httpx.URL, list[str]]:
    try:
        if any(char.isspace() or ord(char) < 32 for char in value) or "\\" in value:
            raise ValueError("非法 URL 字符")
        parts = urlsplit(value)
        if (parts.scheme not in {"http", "https"} or not parts.hostname
                or parts.username is not None or parts.password is not None):
            raise ValueError("非法 URL")
        port = parts.port
        if port is not None and not 1 <= port <= 65535:
            raise ValueError("非法端口")
        url = httpx.URL(value)
        if not url.host:
            raise ValueError("缺少主机")
    except (ValueError, httpx.InvalidURL) as exc:
        raise HTTPException(422, "请输入有效的 HTTP 或 HTTPS 地址，检查主机名与端口") from exc
    try:
        literal = ipaddress.ip_address(url.host)
    except ValueError:
        literal = None
    if literal is not None and not public_address(str(literal)):
        raise HTTPException(422, "导入地址必须指向公网，禁止访问回环、私网或链路本地地址")
    try:
        addresses = socket.getaddrinfo(
            url.host, url.port or (443 if url.scheme == "https" else 80),
            type=socket.SOCK_STREAM,
        )
    except OSError as exc:
        raise httpx.ConnectError("域名解析失败") from exc
    if not addresses or any(not public_address(item[4][0]) for item in addresses):
        raise HTTPException(422, "导入地址必须指向公网，禁止访问回环、私网或链路本地地址")
    return url, list(dict.fromkeys(item[4][0] for item in addresses))


def download(url: str) -> httpx.Response:
    for hop in range(MAX_REDIRECTS + 1):
        target, addresses = resolve_target(url)
        # 固定实际连接 IP，Host 与 TLS 校验仍使用原域名，避免二次 DNS 解析绕过校验。
        with httpx.Client(timeout=20, follow_redirects=False, trust_env=False) as client:
            try:
                for address in addresses:
                    try:
                        response = client.get(
                            target.copy_with(host=address),
                            headers={"Host": target.netloc.decode("ascii")},
                            extensions={"sni_hostname": target.host},
                        )
                        break
                    except (httpx.ConnectError, httpx.ConnectTimeout):
                        if address == addresses[-1]:
                            raise
            except httpx.RemoteProtocolError as exc:
                # HTTPX 即使关闭自动跳转，也会预解析 Location 并包装 InvalidURL。
                if str(exc).startswith("Invalid URL in location header:"):
                    raise httpx.InvalidURL("重定向地址格式不正确") from exc
                raise
        if response.status_code in {301, 302, 303, 307, 308} and "location" in response.headers:
            if hop == MAX_REDIRECTS:
                raise httpx.TooManyRedirects("重定向次数过多", request=response.request)
            url = str(target.join(response.headers["location"]))
            continue
        response.raise_for_status()
        return response
    raise AssertionError("重定向处理未结束")
