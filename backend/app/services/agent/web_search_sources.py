"""Tavily ??????????????????"""
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import Future, ThreadPoolExecutor, wait
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup


class SearchNotConfigured(Exception):
    pass


class SearchError(Exception):
    pass


class _FreeSearchError(SearchNotConfigured, SearchError):
    """FastAPI chooses the first handler in MRO: no key and no free service means 503."""


_PUBLIC_SEARCH_EXECUTOR = ThreadPoolExecutor(max_workers=8, thread_name_prefix="public-search")
_PUBLIC_SUPPLEMENT_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="public-supplement")
_TAVILY_SEARCH_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="tavily-search")
_PUBLIC_HEADERS = {"User-Agent": "MindNook/1.0 (https://mindnook.cn)"}
_SUPPLEMENT_TIMEOUT = 1.5
_SUPPLEMENT_JOIN_TIMEOUT = 0.2
_FALLBACK_RESERVE = 2.0
_ADVANCED_MIN_BUDGET = 2.5
_MIN_RAW_CONTENT = 300
_MIN_SNIPPET = 20
_WAF_TITLE = re.compile(
    r"(?:^\s*|[> :])(?:403\s+forbidden|405\s+(?:method\s+)?not\s+allowed|429\s+too\s+many\s+requests|just a moment|"
    r"attention required.*cloudflare|access denied|request blocked|访问被拦截|访问受限|安全验证|人机验证|网站防火墙|Web应用防火墙)",
    re.IGNORECASE,
)
_ACADEMIC_QUERY = re.compile(
    r"学术|论文|期刊|数学|定理|微积分|极限|积分|方程|代数|几何|洛必达|泰勒|拉格朗日|傅里叶|"
    r"计算机|算法|编程|机器学习|深度学习|人工智能|神经网络|大模型|物理|量子|相对论|"
    r"\b(?:arxiv|doi|peer[ -]reviewed|research papers?|math(?:ematics)?|theorem|calculus|algebra|fourier|taylor|lagrange|"
    r"equations?|algorithms?|computer science|programming|machine learning|deep learning|"
    r"artificial intelligence|ai|llms?|transformers?|neural networks?|physics|quantum|relativity)\b",
    re.IGNORECASE,
)
_AUTHORITY_QUERY = re.compile(r"官方|权威|原始文献|\b(?:official|authoritative|primary sources?)\b", re.IGNORECASE)
_ATOM = "{http://www.w3.org/2005/Atom}"


def has_waf_challenge(text: str) -> bool:
    head = text.strip()[:64 * 1024]
    markers = ("/cdn-cgi/challenge-platform/", "window._cf_chl_opt", "aliyunwaf", "aliyungf",
               "waf.aliyun.com", "errors.aliyun.com", "waf error page",
               "当前访问请求存在安全风险", "您的请求已被防火墙拦截",
               "请开启javascript", "enable javascript and cookies to continue",
               "verify you are human", "complete the captcha", "captcha required", "captcha-delivery",
               "请输入验证码", "请完成验证码", "geetest", "cf-turnstile")
    lowered = head.lower()
    if any(marker in lowered for marker in markers):
        return True
    title = re.search(r"<(?:title|h1)\b[^>]*>([^<]+)", head, re.IGNORECASE)
    heading = title[1] if title else head.partition("\n")[0].lstrip("# ")
    return _WAF_TITLE.search(heading) is not None


def readable_raw_content(value: object) -> str | None:
    if isinstance(value, str):
        text = value.strip()
        if len(text) >= _MIN_RAW_CONTENT and not has_waf_challenge(text):
            return text
    return None


def _usable_tavily_result(result: dict) -> bool:
    url = result["url"]
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return False
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        return False
    if not parsed.host or parsed.userinfo:
        return False
    snippet = result["snippet"]
    return bool(readable_raw_content(result.get("raw_content"))) or (
        isinstance(snippet, str) and len(snippet.strip()) >= _MIN_SNIPPET and not has_waf_challenge(snippet)
    )


def _search_tavily(key: str, query: str, limit: int, deadline: float, depth: str) -> list[dict]:
    timeout = deadline - time.monotonic()
    if timeout <= 0 or (depth == "advanced" and timeout < _ADVANCED_MIN_BUDGET):
        raise TimeoutError
    response = httpx.post(
        "https://api.tavily.com/search",
        json={
            "api_key": key,
            "query": query,
            "max_results": limit,
            "search_depth": depth,
            "include_raw_content": True,
        },
        timeout=timeout,
    )
    response.raise_for_status()
    results = response.json()["results"]
    if not isinstance(results, list):
        raise ValueError("Tavily results must be a list")
    out = []
    for result in results[:limit]:
        item = {
            "title": result["title"],
            "url": result["url"],
            "snippet": result.get("content", ""),
            "score": float(result.get("score", 0)),
        }
        raw = result.get("raw_content")
        if isinstance(raw, str) and raw.strip():
            item["raw_content"] = raw.strip()[:6000]
        out.append(item)
    return out


def _retry_tavily(key: str, query: str, limit: int, deadline: float, basic: list[dict]) -> list[dict]:
    if any(map(_usable_tavily_result, basic)) or deadline - time.monotonic() < _ADVANCED_MIN_BUDGET:
        return basic
    future = _TAVILY_SEARCH_EXECUTOR.submit(_search_tavily, key, query, limit, deadline, "advanced")
    try:
        advanced = future.result(timeout=max(0.0, deadline - time.monotonic()))
    except (TimeoutError, httpx.HTTPError, ValueError, KeyError, TypeError):
        return basic
    finally:
        future.cancel()
    if not basic or any(map(_usable_tavily_result, advanced)):
        return list(_unique_by_url(advanced + basic).values())[:limit]
    return basic


def _unique_by_url(results: list[dict]) -> dict[str, dict]:
    unique = {}
    for result in results:
        url = result["url"]
        if isinstance(url, str) and url:
            unique.setdefault(url.partition("#")[0], result)
    return unique


def _fuse_results(tavily: list[dict], public: list[dict], limit: int) -> list[dict]:
    primary = _unique_by_url(tavily)
    extra = [result for url, result in _unique_by_url(public).items() if url not in primary]
    ranked = list(primary.values())
    # 保留 Tavily 首位，给最相关的公开源预留位置，避免结果已满时补充落空。
    return (ranked[:1] + extra[:2] + ranked[1:] + extra[2:])[:limit]


def _supplement_results(future: Future[list[dict]] | None, deadline: float) -> list[dict] | None:
    if future is None:
        return None
    try:
        return future.result(timeout=max(0.0, deadline - time.monotonic()))
    except (SearchError, TimeoutError):
        return None
    finally:
        future.cancel()


def search_with_key(key: str, query: str, max_results: int, timeout: float | None) -> list[dict]:
    if not key:
        return _search_free(query, max_results, timeout)
    if max_results <= 0:
        return []
    budget = 20.0 if timeout is None else timeout
    start = time.monotonic()
    deadline = start + budget
    reserve = min(_FALLBACK_RESERVE, budget / 4)
    tavily_deadline = deadline - reserve
    tavily = _TAVILY_SEARCH_EXECUTOR.submit(_search_tavily, key, query, max_results, tavily_deadline, "basic")
    supplement_budget = min(_SUPPLEMENT_TIMEOUT, reserve)
    supplement_deadline = start + supplement_budget
    supplement = None
    if supplement_budget > 0 and (_ACADEMIC_QUERY.search(query) or _AUTHORITY_QUERY.search(query)):
        supplement = _PUBLIC_SUPPLEMENT_EXECUTOR.submit(_search_free_before, query, max_results, supplement_deadline)
    try:
        results = tavily.result(timeout=max(0.0, tavily_deadline - time.monotonic()))
    except Exception as tavily_error:
        public = _supplement_results(supplement, supplement_deadline)
        if public:
            return public
        try:
            return _search_free_before(query, max_results, deadline)
        except SearchError:
            if public is not None:
                return public
            raise SearchError("联网搜索失败，请稍后重试") from tavily_error
    finally:
        tavily.cancel()
    results = _retry_tavily(key, query, max_results, tavily_deadline, results)
    join_deadline = min(supplement_deadline, time.monotonic() + _SUPPLEMENT_JOIN_TIMEOUT)
    return _fuse_results(results, _supplement_results(supplement, join_deadline) or [], max_results)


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
    if budget <= 0:
        raise _FreeSearchError("免费联网搜索超时") from TimeoutError()
    start = time.monotonic()
    deadline = start + budget
    primary_deadline = start + min(2.5, budget * 0.65)
    prefer_chinese = bool(re.search(r"[\u3400-\u9fff]", query))
    languages = ("zh", "en") if prefer_chinese else ("en", "zh")
    futures = [_PUBLIC_SEARCH_EXECUTOR.submit(_search_wikipedia, query, limit, deadline, language)
               for language in languages]
    if _ACADEMIC_QUERY.search(query):
        futures.insert(1, _PUBLIC_SEARCH_EXECUTOR.submit(_search_arxiv, query, limit, deadline))
    try:
        completed, timed_out = _collect_searches(futures, primary_deadline)
        if not any(completed) and time.monotonic() < deadline:
            futures.append(_PUBLIC_SEARCH_EXECUTOR.submit(_search_crossref, query, limit, deadline))
            completed, timed_out = _collect_searches(futures, deadline)
    finally:
        for future in futures:
            future.cancel()
    if not completed:
        error = _FreeSearchError("免费联网搜索暂不可用，请稍后重试")
        if timed_out or time.monotonic() >= deadline:
            raise error from TimeoutError()
        raise error
    ranked = sorted((result for group in completed for result in group),
                    key=lambda result: result["score"], reverse=True)
    return list(_unique_by_url(ranked).values())[:limit]


def _search_free_before(query: str, limit: int, deadline: float) -> list[dict]:
    return _search_free(query, limit, deadline - time.monotonic())
