"""Public-network downloads with validated, pinned addresses on every hop."""
import ipaddress
import socket
import zlib
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from ..platform import limits

MAX_REDIRECTS = 10


# RFC2544 基准测试保留段：本机代理（Clash/TUN fake-ip 模式）会把域名解析到
# 198.18.0.0/15，这是代理的正常行为，不是内网地址；公网不可路由。
_FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")


def public_address(value: str) -> bool:
    address = ipaddress.ip_address(value)
    if isinstance(address, ipaddress.IPv6Address):
        if address.is_site_local:
            return False
        address = address.ipv4_mapped or address
    if address in _FAKE_IP_NET:
        return True
    return address.is_global and not address.is_multicast and not address.is_reserved


def resolve_target(value: str, *, allow_literal: bool = True) -> tuple[httpx.URL, list[str]]:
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
        literal = ipaddress.ip_address(url.host.rstrip("."))
    except ValueError:
        literal = None
    if literal is None and not allow_literal:
        try:
            # 拒绝 inet_aton 支持的整数、十六进制、八进制和缩写 IPv4。
            socket.inet_aton(url.host.rstrip("."))
        except OSError:
            pass
        else:
            raise HTTPException(422, "抓取地址必须使用域名，禁止 IP 直连")
    if literal is not None:
        if not allow_literal:
            raise HTTPException(422, "抓取地址必须使用域名，禁止 IP 直连")
        if not public_address(str(literal)):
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


def _read_bounded(response):
    declared = response.headers.get("content-length")
    if declared and declared.isdecimal():
        limits.check_bytes(int(declared))
    # Mock/preloaded responses have already consumed their stream.
    if response.is_stream_consumed:
        limits.check_bytes(len(response.content))
        return response.content
    encoding = response.headers.get("content-encoding", "identity").lower()
    if encoding not in {"identity", "gzip", "deflate"}:
        raise httpx.DecodingError("下载压缩格式不受支持")
    decoder = None if encoding == "identity" else zlib.decompressobj(
        16 + zlib.MAX_WBITS if encoding == "gzip" else zlib.MAX_WBITS,
    )
    content = bytearray()
    transferred = 0
    try:
        for block in response.iter_raw(chunk_size=64 * 1024):
            transferred += len(block)
            limits.check_bytes(transferred)
            decoded = decoder.decompress(block, limits.MAX_DOCUMENT_BYTES - len(content) + 1) if decoder else block
            limits.check_bytes(len(content) + len(decoded))
            content.extend(decoded)
        if decoder and not decoder.eof:
            raise httpx.DecodingError("下载压缩内容不完整")
        if decoder and decoder.unused_data:
            raise httpx.DecodingError("下载压缩内容包含额外数据")
    except zlib.error as exc:
        raise httpx.DecodingError("下载压缩内容损坏") from exc
    return bytes(content)


def download(url: str) -> httpx.Response:
    for hop in range(MAX_REDIRECTS + 1):
        target, addresses = resolve_target(url)
        # 固定实际连接 IP，Host 与 TLS 校验仍使用原域名，避免二次 DNS 解析绕过校验。
        with httpx.Client(timeout=20, follow_redirects=False, trust_env=False) as client:
            try:
                for address in addresses:
                    try:
                        with client.stream(
                            "GET", target.copy_with(host=address),
                            headers={"Host": target.netloc.decode("ascii"), "Accept-Encoding": "identity"},
                            extensions={"sni_hostname": target.host},
                        ) as response:
                            if response.status_code in {301, 302, 303, 307, 308} and "location" in response.headers:
                                if hop == MAX_REDIRECTS:
                                    raise httpx.TooManyRedirects("重定向次数过多", request=response.request)
                                url = str(target.join(response.headers["location"]))
                            else:
                                response.raise_for_status()
                                content = _read_bounded(response)
                                headers = {key: value for key, value in response.headers.items()
                                           if key not in {"content-encoding", "content-length"}}
                                return httpx.Response(response.status_code, headers=headers,
                                                      content=content, request=response.request)
                        break
                    except (httpx.ConnectError, httpx.ConnectTimeout):
                        if address == addresses[-1]:
                            raise
            except httpx.RemoteProtocolError as exc:
                # HTTPX 即使关闭自动跳转，也会预解析 Location 并包装 InvalidURL。
                if str(exc).startswith("Invalid URL in location header:"):
                    raise httpx.InvalidURL("重定向地址格式不正确") from exc
                raise
    raise AssertionError("重定向处理未结束")
