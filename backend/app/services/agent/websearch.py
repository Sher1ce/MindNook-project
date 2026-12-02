import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx
import trafilatura
from bs4 import BeautifulSoup
from fastapi import HTTPException

from ...config import get_settings
from ..materials import downloads
from ..materials.parsing import clean_text


class SearchNotConfigured(Exception):
    pass


class SearchError(Exception):
    pass


class WebSearchError(SearchError):
    def __init__(self, message: str, *, timed_out: bool = False):
        super().__init__(message)
        self.timed_out = timed_out


class PageFetchError(SearchError):
    """网页正文抓取失败；reason 用于降级原因（timeout/error/blocked/empty）。"""

    def __init__(self, message: str, *, reason: str = "error"):
        super().__init__(message)
        self.reason = reason


def search_web(query: str, max_results: int = 5, timeout: float | None = None) -> list[dict]:
    key = get_settings().tavily_api_key.strip()
    if not key:
        raise SearchNotConfigured("未配置 TAVILY_API_KEY，请前往 tavily.com 申请并在 .env 中填写后重启")
    try:
        response = httpx.post(
            "https://api.tavily.com/search",
            json={"api_key": key, "query": query, "max_results": max_results, "search_depth": "basic"},
            timeout=20 if timeout is None else timeout,
        )
        response.raise_for_status()
        results = response.json()["results"]
        return [
            {"title": result["title"], "url": result["url"],
             "snippet": result.get("content", ""), "score": float(result.get("score", 0))}
            for result in results[:max_results]
        ]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise SearchError("联网搜索失败，请检查密钥或稍后重试") from exc


def search_for_chat(query: str, max_results: int = 5, timeout: float = 8.0) -> list[dict]:
    # HTTPX 的 timeout 分别约束网络各阶段；额外限制总等待时间，慢速响应也不能阻塞对话。
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="chat-web-search")
    try:
        future = executor.submit(search_web, query, max_results, timeout=timeout)
        return future.result(timeout=timeout)
    except Exception as exc:
        timed_out = isinstance(exc, (TimeoutError, httpx.TimeoutException)) or isinstance(
            exc.__cause__, (TimeoutError, httpx.TimeoutException)
        )
        raise WebSearchError("对话联网搜索失败", timed_out=timed_out) from exc
    finally:
        # 超时后不等待工作线程退出；线程只做一次 HTTP 请求，不接触数据库，也不重试。
        executor.shutdown(wait=False, cancel_futures=True)


MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_PAGE_TEXT = 50_000
MAX_PAGE_REDIRECTS = 5
PAGE_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36 AI-learner/1.7"
)
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_CHARSET_RE = re.compile(r"charset\s*=\s*[\"']?([\w.-]+)", re.IGNORECASE)
_PAGE_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="page-fetch")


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


def _request_page(target: httpx.URL, addresses: list[str], timeout: float) -> tuple[int, dict, bytes]:
    deadline = time.monotonic() + timeout
    headers = {
        "Host": target.netloc.decode("ascii"),
        "User-Agent": PAGE_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.1",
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
                    declared = page_headers.get("content-length", "")
                    if declared.isdecimal() and (len(declared) > 10 or int(declared) > MAX_PAGE_BYTES):
                        raise PageFetchError("网页超过抓取大小上限", reason="blocked")
                    if page_headers.get("content-encoding", "identity").lower() != "identity":
                        raise PageFetchError("网页未遵守非压缩传输要求", reason="blocked")
                    if response.is_stream_consumed:
                        content = response.content
                        if len(content) > MAX_PAGE_BYTES:
                            raise PageFetchError("网页超过抓取大小上限", reason="blocked")
                        return status, page_headers, content
                    body = bytearray()
                    for block in response.iter_raw():
                        _remaining(deadline)
                        if len(body) + len(block) > MAX_PAGE_BYTES:
                            raise PageFetchError("网页超过抓取大小上限", reason="blocked")
                        body.extend(block)
                    return status, page_headers, bytes(body)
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
            if status >= 400:
                raise PageFetchError(f"网页返回状态码 {status}", reason="error")
            content_type = headers.get("content-type", "").lower()
            if content_type and not (
                content_type.startswith("text/")
                or "html" in content_type or "xml" in content_type
            ):
                raise PageFetchError("网页不是可阅读的文本内容", reason="blocked")
            html = _decode_html(raw, content_type)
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

