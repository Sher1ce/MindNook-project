import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, wait
from contextvars import copy_context
from datetime import datetime, timezone
from urllib.parse import quote

import httpx
import trafilatura
from bs4 import BeautifulSoup
from fastapi import HTTPException

from ..materials import downloads
from ..materials.parsing import clean_text
from ..platform.user_llm_secrets import resolve_effective_llm_config


class SearchNotConfigured(Exception):
    pass


class SearchError(Exception):
    pass


class WebSearchError(SearchError):
    def __init__(self, message: str, *, timed_out: bool = False):
        super().__init__(message)
        self.timed_out = timed_out


class PageFetchError(SearchError):
    """网页正文抓取失败；reason 区分超时、访问限制与无正文。"""

    def __init__(self, message: str, *, reason: str = "error"):
        super().__init__(message)
        self.reason = reason


class _FreeSearchError(SearchError, SearchNotConfigured):
    """Preserve the legacy missing-Tavily exception on total provider failure."""


def search_web(query: str, max_results: int = 5, timeout: float | None = None) -> list[dict]:
    key = resolve_effective_llm_config().tavily_api_key
    if not key.strip():
        return _search_free(query, max_results, timeout)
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
        future = executor.submit(copy_context().run, search_web, query, max_results, timeout=timeout)
        return future.result(timeout=timeout)
    except Exception as exc:
        timed_out = isinstance(exc, (TimeoutError, httpx.TimeoutException)) or isinstance(
            exc.__cause__, (TimeoutError, httpx.TimeoutException)
        )
        raise WebSearchError("对话联网搜索失败", timed_out=timed_out) from exc
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


_PUBLIC_SEARCH_EXECUTOR = ThreadPoolExecutor(max_workers=8, thread_name_prefix="public-search")
_PUBLIC_HEADERS = {"User-Agent": "MindNook/1.0 (https://mindnook.cn)"}
_ACADEMIC_QUERY = re.compile(
    r"数学|定理|微积分|极限|积分|方程|代数|几何|洛必达|泰勒|拉格朗日|傅里叶|"
    r"计算机|算法|编程|机器学习|深度学习|人工智能|神经网络|大模型|物理|量子|相对论|"
    r"\b(?:arxiv|math(?:ematics)?|theorem|calculus|algebra|fourier|taylor|lagrange|"
    r"equations?|algorithms?|computer science|programming|machine learning|deep learning|"
    r"artificial intelligence|ai|llms?|transformers?|neural networks?|physics|quantum|relativity)\b",
    re.IGNORECASE,
)
_ATOM = "{http://www.w3.org/2005/Atom}"


def _public_get(url: str, params: dict, deadline: float) -> httpx.Response:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    response = httpx.get(url, params=params, headers=_PUBLIC_HEADERS, timeout=remaining)
    response.raise_for_status()
    return response


def _public_result(title: str, url: str, snippet: str, rank: int) -> dict:
    return {
        "title": " ".join(title.split())[:300],
        "url": url,
        "snippet": " ".join(BeautifulSoup(snippet, "html.parser").get_text(" ").split())[:1000],
        "score": 1.0 / (1 + rank),
    }


def _search_wikipedia(query: str, limit: int, deadline: float, language: str) -> list[dict]:
    host = f"https://{language}.wikipedia.org"
    response = _public_get(f"{host}/w/rest.php/v1/search/page", {"q": query, "limit": limit}, deadline)
    pages = response.json()["pages"]
    if not isinstance(pages, list):
        raise ValueError("Wikipedia pages must be a list")
    return [_public_result(
        item["title"], f"{host}/wiki/{quote(item['key'], safe='')}", item.get("excerpt") or "", index,
    ) for index, item in enumerate(pages[:limit])]


def _search_arxiv(query: str, limit: int, deadline: float) -> list[dict]:
    terms = re.findall(r"[^\W_]+", query)[:12]
    response = _public_get("https://export.arxiv.org/api/query", {
        "search_query": " AND ".join(f'all:"{term}"' for term in terms),
        "max_results": limit,
    }, deadline)
    root = ET.fromstring(response.content)
    if root.tag != f"{_ATOM}feed":
        raise ValueError("arXiv response must be an Atom feed")
    results = []
    for index, entry in enumerate(root.findall(f"{_ATOM}entry")[:limit]):
        url = entry.findtext(f"{_ATOM}id", "")
        if not re.fullmatch(r"https?://arxiv\.org/abs/[\w./-]+", url):
            continue
        title = entry.findtext(f"{_ATOM}title", "")
        if title:
            results.append(_public_result(
                title, url.replace("http://", "https://", 1), entry.findtext(f"{_ATOM}summary", ""), index,
            ))
    return results


def _search_crossref(query: str, limit: int, deadline: float) -> list[dict]:
    response = _public_get("https://api.crossref.org/works", {
        "query.bibliographic": query, "rows": limit, "select": "title,DOI,abstract",
    }, deadline)
    items = response.json()["message"]["items"]
    if not isinstance(items, list):
        raise ValueError("Crossref items must be a list")
    return [_public_result(
        item["title"][0], f"https://doi.org/{quote(item['DOI'], safe='/')}", item.get("abstract") or "", index,
    ) for index, item in enumerate(items[:limit]) if item.get("title") and item.get("DOI")]


def _collect_searches(futures: list, deadline: float) -> tuple[list[list[dict]], bool]:
    done, pending = wait(futures, timeout=max(0.0, deadline - time.monotonic()))
    for future in pending:
        future.cancel()
    completed = []
    timed_out = bool(pending)
    for future in futures:
        if future in done:
            try:
                completed.append(future.result())
            except (TimeoutError, httpx.TimeoutException):
                timed_out = True
            except Exception:
                # A provider failure must not discard other providers' results.
                continue
    return completed, timed_out


def _search_free(query: str, max_results: int, timeout: float | None) -> list[dict]:
    query = query.strip()[:400]
    limit = min(max_results, 20)
    if not query or limit <= 0:
        return []
    budget = min(5.0, timeout) if timeout is not None else 5.0
    start = time.monotonic()
    deadline = start + budget
    primary_deadline = start + min(2.5, budget * 0.65)
    prefer_chinese = bool(re.search(r"[\u3400-\u9fff]", query))
    languages = ("zh", "en") if prefer_chinese else ("en", "zh")
    futures = [_PUBLIC_SEARCH_EXECUTOR.submit(_search_wikipedia, query, limit, primary_deadline, language)
               for language in languages]
    if _ACADEMIC_QUERY.search(query):
        futures.insert(1, _PUBLIC_SEARCH_EXECUTOR.submit(_search_arxiv, query, limit, primary_deadline))
    completed, timed_out = _collect_searches(futures, primary_deadline)
    if not any(completed) and time.monotonic() < deadline:
        fallback = _PUBLIC_SEARCH_EXECUTOR.submit(_search_crossref, query, limit, deadline)
        results, fallback_timeout = _collect_searches([fallback], deadline)
        completed.extend(results)
        timed_out = timed_out or fallback_timeout
    if not completed:
        error = _FreeSearchError("免费联网搜索暂不可用，请稍后重试")
        if timed_out or time.monotonic() >= deadline:
            raise error from TimeoutError()
        raise error
    unique: dict[str, dict] = {}
    for group in completed:
        for result in group:
            url = result["url"]
            if url not in unique or result["score"] > unique[url]["score"]:
                unique[url] = result
    return sorted(unique.values(), key=lambda result: result["score"], reverse=True)[:limit]


MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_PAGE_TEXT = 50_000
MAX_PAGE_REDIRECTS = 5
WAF_FALLBACK_NOTE = "目标网站存在防爬限制，已降级使用搜索摘要"
PAGE_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0 Safari/537.36 AI-learner/1.7"
)
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_CHARSET_RE = re.compile(r"charset\s*=\s*[\"']?([\w.-]+)", re.IGNORECASE)
_WAF_TITLE = re.compile(
    r"(?:^\s*|[> :])(?:403\s+forbidden|405\s+(?:method\s+)?not\s+allowed|just a moment|"
    r"attention required.*cloudflare|access denied|request blocked|访问被拦截|网站防火墙|Web应用防火墙)",
    re.IGNORECASE,
)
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


def _has_waf_challenge(html: str) -> bool:
    head = html[:64 * 1024]
    markers = ("/cdn-cgi/challenge-platform/", "window._cf_chl_opt", "aliyunwaf", "aliyungf",
               "waf.aliyun.com", "errors.aliyun.com", "waf error page",
               "当前访问请求存在安全风险", "您的请求已被防火墙拦截")
    lowered = head.lower()
    if any(marker in lowered for marker in markers):
        return True
    title = re.search(r"<(?:title|h1)\b[^>]*>([^<]+)", head, re.IGNORECASE)
    return title is not None and _WAF_TITLE.search(title[1]) is not None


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
            if status in {403, 405} or headers.get("cf-mitigated", "").lower() == "challenge":
                raise PageFetchError(WAF_FALLBACK_NOTE, reason="waf")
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
                raise PageFetchError(WAF_FALLBACK_NOTE, reason="waf")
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

