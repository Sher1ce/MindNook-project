"""?????????????????????"""
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime, timezone

import httpx
import trafilatura
from bs4 import BeautifulSoup
from fastapi import HTTPException

from ..materials import downloads
from ..materials.parsing import clean_text
from ..platform.user_llm_secrets import resolve_effective_llm_config
from .web_search_sources import SearchError as SearchError
from .web_search_sources import SearchNotConfigured as SearchNotConfigured
from .web_search_sources import search_with_key


class WebSearchError(SearchError):
    def __init__(self, message: str, *, timed_out: bool = False):
        super().__init__(message)
        self.timed_out = timed_out


class PageFetchError(SearchError):
    """网页正文抓取失败；reason 区分超时、访问限制与无正文。"""

    def __init__(self, message: str, *, reason: str = "error", waf_url: str | None = None):
        super().__init__(message)
        self.reason = reason
        self.waf_url = waf_url


def search_web(query: str, max_results: int = 5, timeout: float | None = None) -> list[dict]:
    key = resolve_effective_llm_config().tavily_api_key.strip()
    return search_with_key(key, query, max_results, timeout)


def search_for_chat(query: str, max_results: int = 5, timeout: float = 8.0) -> list[dict]:
    # HTTPX 的 timeout 分别约束网络各阶段；额外限制总等待时间，慢速响应也不能阻塞对话。
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="chat-web-search")
    try:
        future = executor.submit(copy_context().run, search_web, query, max_results, timeout=timeout)
        return future.result(timeout=timeout)
    except Exception as exc:
        timed_out = isinstance(exc, (TimeoutError, httpx.TimeoutException)) or isinstance(
            exc.__cause__, (TimeoutError, httpx.TimeoutException)
        )
        raise WebSearchError("对话联网搜索失败", timed_out=timed_out) from exc
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_PAGE_TEXT = 50_000
MAX_PAGE_REDIRECTS = 5
_EXTRACT_TIMEOUT = 3.0
_EXTRACT_MARGIN = 0.25
WAF_FALLBACK_NOTE = "目标网站存在防爬限制，已降级使用搜索摘要"
PAGE_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_WAF_STATUSES = {401, 403, 405, 406, 429}
_CHARSET_RE = re.compile(r"charset\s*=\s*[\"']?([\w.-]+)", re.IGNORECASE)
_WAF_TITLE = re.compile(
    r"(?:^\s*|[> :])(?:403\s+forbidden|405\s+(?:method\s+)?not\s+allowed|429\s+too\s+many\s+requests|just a moment|"
    r"attention required.*cloudflare|access denied|request blocked|访问被拦截|访问受限|安全验证|人机验证|网站防火墙|Web应用防火墙)",
    re.IGNORECASE,
)
_PAGE_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="page-fetch")
_EXTRACT_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="tavily-extract")


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise PageFetchError("网页抓取超时", reason="timeout")
    return remaining


def _decode_html(raw: bytes, content_type: str) -> str:
    match = _CHARSET_RE.search(content_type or "")
    encoding = match.group(1) if match else None
    if not encoding:
        soup = BeautifulSoup(raw, "html.parser")
        encoding = soup.original_encoding or "utf-8"
    try:
        return raw.decode(encoding, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _extract_page(html: str) -> tuple[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    extracted = trafilatura.extract(html, include_comments=False, include_tables=True) or ""
    if not extracted:
        for element in soup(["script", "style", "noscript"]):
            element.decompose()
        extracted = soup.get_text(separator="\n")
    return title.strip()[:300], clean_text(extracted)[:MAX_PAGE_TEXT]


def _has_waf_challenge(html: str) -> bool:
    head = html[:64 * 1024]
    markers = ("/cdn-cgi/challenge-platform/", "window._cf_chl_opt", "aliyunwaf", "aliyungf",
               "waf.aliyun.com", "errors.aliyun.com", "waf error page",
               "当前访问请求存在安全风险", "您的请求已被防火墙拦截",
               "请开启javascript", "enable javascript and cookies to continue",
               "verify you are human", "captcha-delivery", "geetest", "cf-turnstile")
    lowered = head.lower()
    if any(marker in lowered for marker in markers):
        return True
    title = re.search(r"<(?:title|h1)\b[^>]*>([^<]+)", head, re.IGNORECASE)
    return title is not None and _WAF_TITLE.search(title[1]) is not None


def _read_page_bytes(response: httpx.Response, deadline: float) -> bytes:
    declared = response.headers.get("content-length", "")
    if declared.isdecimal() and (len(declared) > 10 or int(declared) > MAX_PAGE_BYTES):
        raise PageFetchError("网页超过抓取大小上限", reason="blocked")
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise PageFetchError("网页未遵守非压缩传输要求", reason="blocked")
    if response.is_stream_consumed:
        if len(response.content) > MAX_PAGE_BYTES:
            raise PageFetchError("网页超过抓取大小上限", reason="blocked")
        return response.content
    body = bytearray()
    for block in response.iter_raw():
        _remaining(deadline)
        if len(body) + len(block) > MAX_PAGE_BYTES:
            raise PageFetchError("网页超过抓取大小上限", reason="blocked")
        body.extend(block)
    return bytes(body)


def _request_page(target: httpx.URL, addresses: list[str], timeout: float) -> tuple[int, dict, bytes]:
    deadline = time.monotonic() + timeout
    headers = {
        "Host": target.netloc.decode("ascii"),
        "User-Agent": PAGE_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.1",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "identity",
    }
    with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
        for index, address in enumerate(addresses):
            try:
                with client.stream(
                    "GET", target.copy_with(host=address), headers=headers,
                    extensions={"sni_hostname": target.host},
                    timeout=_remaining(deadline),
                ) as response:
                    _remaining(deadline)
                    status = response.status_code
                    page_headers = {key.lower(): value for key, value in response.headers.items()}
                    if status in _REDIRECT_STATUSES or status >= 400:
                        return status, page_headers, b""
                    return status, page_headers, _read_page_bytes(response, deadline)
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if index == len(addresses) - 1:
                    raise
    raise AssertionError("网页抓取未结束")


def _fetch_page(url: str, deadline: float) -> dict:
    current = url
    try:
        for hop in range(MAX_PAGE_REDIRECTS + 1):
            _remaining(deadline)
            try:
                target, addresses = downloads.resolve_target(current, allow_literal=False)
            except HTTPException as exc:
                raise PageFetchError(str(exc.detail), reason="blocked") from exc
            status, headers, raw = _request_page(target, addresses, _remaining(deadline))
            _remaining(deadline)
            if status in _REDIRECT_STATUSES:
                location = headers.get("location")
                if not location:
                    raise PageFetchError("网页重定向缺少目标地址", reason="error")
                if hop == MAX_PAGE_REDIRECTS:
                    raise PageFetchError("网页重定向次数过多", reason="blocked")
                try:
                    current = str(target.join(location))
                except (httpx.InvalidURL, ValueError) as exc:
                    raise PageFetchError("网页重定向地址格式不正确", reason="blocked") from exc
                continue
            if (
                status in _WAF_STATUSES
                or headers.get("cf-mitigated", "").lower() == "challenge"
                or (status == 503 and "cloudflare" in headers.get("server", "").lower())
            ):
                # 只交接实际命中防爬且已经校验的公开地址。401 保留摘要降级。
                waf_url = str(target.copy_with(fragment=None)) if status != 401 else None
                raise PageFetchError(WAF_FALLBACK_NOTE, reason="waf", waf_url=waf_url)
            if status >= 400:
                raise PageFetchError(f"网页返回状态码 {status}", reason="error")
            content_type = headers.get("content-type", "").lower()
            if content_type and not (
                content_type.startswith("text/")
                or "html" in content_type or "xml" in content_type
            ):
                raise PageFetchError("网页不是可阅读的文本内容", reason="blocked")
            html = _decode_html(raw, content_type)
            if _has_waf_challenge(html):
                raise PageFetchError(
                    WAF_FALLBACK_NOTE, reason="waf", waf_url=str(target.copy_with(fragment=None)),
                )
            title, text = _extract_page(html)
            _remaining(deadline)
            if not text:
                raise PageFetchError("网页没有可提取的正文", reason="empty")
            return {
                "url": str(target),
                "title": title or str(target),
                "text": text,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
            }
    except PageFetchError:
        raise
    except httpx.TimeoutException as exc:
        raise PageFetchError("网页抓取超时", reason="timeout") from exc
    except httpx.HTTPError as exc:
        raise PageFetchError("网页抓取失败", reason="error") from exc
    raise AssertionError("网页抓取未结束")


def fetch_page(url: str, timeout: float = 8.0) -> dict:
    """总超时覆盖排队、DNS、重定向、慢速响应和正文解析。"""
    deadline = time.monotonic() + timeout
    _remaining(deadline)
    future = _PAGE_EXECUTOR.submit(_fetch_page, url, deadline)
    try:
        return future.result(timeout=_remaining(deadline))
    except TimeoutError as exc:
        future.cancel()
        raise PageFetchError("网页抓取超时", reason="timeout") from exc


def _request_extract(key: str, urls: list[str], deadline: float) -> dict[str, dict]:
    remaining = _remaining(deadline)
    if remaining < 1.0 + _EXTRACT_MARGIN:
        return {}
    depth = "advanced" if remaining >= 4.0 else "basic"
    with httpx.Client(follow_redirects=False) as client, client.stream(
        "POST", "https://api.tavily.com/extract",
        headers={"Authorization": f"Bearer {key}", "Accept-Encoding": "identity"},
        json={"urls": urls, "extract_depth": depth, "format": "text", "timeout": remaining - _EXTRACT_MARGIN},
        timeout=remaining,
    ) as response:
        response.raise_for_status()
        payload = json.loads(_read_page_bytes(response, deadline))
    results = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(results, list):
        return {}
    pages = {}
    requested = set(urls)
    for result in results:
        if not isinstance(result, dict):
            continue
        url, raw = result.get("url"), result.get("raw_content")
        if not isinstance(url, str) or url not in requested or not isinstance(raw, str):
            continue
        text = clean_text(raw[:MAX_PAGE_TEXT]).strip()
        if text and not (_has_waf_challenge(text) or _WAF_TITLE.search(text.partition("\n")[0])):
            pages[url] = {"url": url, "text": text}
    return pages


def extract_waf_pages(urls: list[str], deadline: float) -> dict[str, dict]:
    """使用 Tavily 补读直连时已通过校验且命中 WAF 的地址。"""
    deadline = min(deadline, time.monotonic() + _EXTRACT_TIMEOUT)
    if not urls or deadline - time.monotonic() < 1.0 + _EXTRACT_MARGIN:
        return {}
    key = resolve_effective_llm_config().tavily_api_key.strip()
    if not key:
        return {}
    future = _EXTRACT_EXECUTOR.submit(_request_extract, key, urls, deadline)
    try:
        return future.result(timeout=_remaining(deadline))
    except (TimeoutError, httpx.HTTPError, PageFetchError, ValueError):
        return {}
    finally:
        future.cancel()

