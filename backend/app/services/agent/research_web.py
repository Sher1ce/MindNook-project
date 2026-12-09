"""研究助理的联网检索、网页读取与来源整理。"""
import logging
import re
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone
from time import monotonic
from urllib.parse import urlparse

from . import websearch
from ..platform.coverage import query_terms

logger = logging.getLogger(__name__)

MAX_SEARCHES = 2
MAX_RESULTS = 5
MAX_PAGES = 3
MAX_CONTEXT_CHARS = 6000
MAX_PAGE_EXCERPT = 2400
PARAGRAPHS_PER_PAGE = 4
MAX_QUERY_LENGTH = 120
SEARCH_TIMEOUT = 8.0
FETCH_TIMEOUT = 8.0


def clean_web_url(value) -> str | None:
    """只保留可引用的 http/https URL，去掉控制字符、用户信息与非法端口。"""
    if not isinstance(value, str) or not value:
        return None
    if any(char.isspace() or ord(char) < 32 for char in value) or "\\" in value:
        return None
    try:
        parsed = urlparse(value)
        if (parsed.scheme not in {"http", "https"} or not parsed.netloc
                or not parsed.hostname or parsed.username is not None
                or parsed.password is not None):
            return None
        parsed.port  # 访问一次以触发非法端口校验。
    except ValueError:
        return None
    return value


def domain_of(url: str) -> str:
    try:
        return urlparse(url).netloc[:200]
    except ValueError:
        return ""


def select_paragraphs(query: str, text: str, limit: int = PARAGRAPHS_PER_PAGE) -> str:
    """按查询词项覆盖率选每页前 3-5 段，保持原文顺序。"""
    paragraphs, seen = [], set()
    for raw in re.split(r"\n+", text or ""):
        paragraph = raw.strip()
        if len(paragraph) < 10 or paragraph in seen:
            continue
        seen.add(paragraph)
        paragraphs.append(paragraph)
    if not paragraphs:
        return ""
    terms = query_terms(query)
    if not terms:
        return "\n".join(paragraphs[:limit])[:MAX_PAGE_EXCERPT]
    scored = [
        (len(terms & query_terms(paragraph)) / len(terms), order, paragraph)
        for order, paragraph in enumerate(paragraphs)
    ]
    chosen = sorted(scored, key=lambda item: (-item[0], item[1]))[:limit]
    chosen.sort(key=lambda item: item[1])
    return "\n".join(paragraph for _, _, paragraph in chosen)[:MAX_PAGE_EXCERPT]


def _select_sources(query: str, pages: list[dict]) -> list[dict]:
    selected, budget = [], MAX_CONTEXT_CHARS
    for page in pages:
        if budget <= 0:
            break
        fallback_note = page.get("fallback_note")
        excerpt = page["text"] if fallback_note else select_paragraphs(query, page["text"])
        if not excerpt:
            continue
        if fallback_note:
            excerpt = f"{fallback_note}。摘要：{excerpt}"
        excerpt = excerpt[:budget]
        selected.append({
            "index": len(selected) + 1,
            "title": page["title"][:200],
            "url": page["url"],
            "domain": domain_of(page["url"]),
            "fetched_at": page["fetched_at"],
            "snippet": page["snippet"][:500],
            "excerpt": excerpt,
            "fallback_note": fallback_note,
        })
        budget -= len(excerpt)
    return selected


def _utc_iso(value) -> str:
    if isinstance(value, str) and value:
        return value
    return datetime.now(timezone.utc).isoformat()


def _fetch_pages(targets):
    deadline = monotonic() + FETCH_TIMEOUT * 1.5

    def fetch(url):
        remaining = deadline - monotonic()
        if remaining > 0:
            return websearch.fetch_page(url, timeout=min(FETCH_TIMEOUT, remaining))
        return None

    executor = ThreadPoolExecutor(max_workers=len(targets), thread_name_prefix="research-fetch")
    try:
        futures = [executor.submit(fetch, result["url"]) for result in targets]
        done, _ = wait(futures, timeout=max(0, deadline - monotonic()))
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    for result, future in zip(targets, futures):
        if future not in done:
            continue
        try:
            yield result, future.result()
        except websearch.PageFetchError as exc:
            if exc.reason == "waf":
                yield result, {"text": result["snippet"].strip(), "fallback_note": websearch.WAF_FALLBACK_NOTE}
            else:
                logger.info("研究助理抓取网页失败：%s", exc)
        except Exception as exc:
            logger.info("研究助理抓取网页失败：%s", exc)


def search_and_fetch(plan, queries, reserve, usage_today):
    """按联网额度检索并读取网页，逐步报告进度。"""
    search_error = None
    results, seen = [], set()
    for index, query in enumerate(queries):
        yield {"stage": "web_search", "detail": f"正在联网搜索（{index + 1}/{len(queries)}）…",
               "current": index + 1, "total": len(queries)}
        # 在首个实际搜索前计费。阶段事件后取消、改写期间取消都不占额度。
        if index == 0:
            if not reserve():
                plan.skip_reason = "budget_exceeded"
                plan.usage_today = usage_today()
                break
            plan.usage_today = usage_today()
        try:
            batch = websearch.search_for_chat(query, MAX_RESULTS, SEARCH_TIMEOUT)
        except websearch.WebSearchError as exc:
            search_error = "timeout" if exc.timed_out else "error"
            yield {"stage": "web_search", "detail": "联网搜索失败，继续使用本地资料…"}
            break
        except Exception:
            search_error = "error"
            yield {"stage": "web_search", "detail": "联网搜索失败，继续使用本地资料…"}
            break
        plan.web_searches += 1
        for item in batch:
            if not isinstance(item, dict):
                continue
            url = clean_web_url(item.get("url"))
            if not url or url in seen:
                continue
            seen.add(url)
            title = item.get("title")
            snippet = item.get("snippet")
            results.append({
                "title": title[:200] if isinstance(title, str) and title else url,
                "url": url,
                "domain": domain_of(url),
                "snippet": snippet[:500] if isinstance(snippet, str) else "",
            })
            if len(results) >= MAX_RESULTS:
                break
        if len(results) >= 3:
            break

    if not results:
        plan.skip_reason = plan.skip_reason or search_error or "no_results"
        if not search_error:
            yield {"stage": "web_search", "detail": "没有找到相关网页，继续使用本地资料…"}
    else:
        plan.results = results
        pages = []
        targets = results[:MAX_PAGES]
        for index in range(len(targets)):
            yield {"stage": "fetch", "detail": f"正在阅读第 {index + 1} 页网页…",
                   "page": index + 1, "total": len(targets)}
        for result, page in _fetch_pages(targets):
            if not isinstance(page, dict) or not isinstance(page.get("text"), str):
                continue
            fallback_note = page.get("fallback_note")
            if fallback_note:
                if plan.fetch_note is None:
                    plan.fetch_note = fallback_note
                    yield {"stage": "fetch", "detail": fallback_note}
            else:
                plan.pages_read += 1
            title = page.get("title")
            pages.append({
                **result,
                "title": (title[:200] if isinstance(title, str) and title else result["title"]),
                "url": clean_web_url(page.get("url")) or result["url"],
                "fetched_at": _utc_iso(page.get("fetched_at")),
                "text": page["text"],
                "fallback_note": fallback_note,
            })
        query = " ".join([plan.question] + queries)
        plan.sources = _select_sources(query, pages)
        if plan.sources:
            plan.skip_reason = None
        else:
            plan.skip_reason = "fetch_failed"
            yield {"stage": "fetch", "detail": "网页正文抓取失败，继续使用本地资料…"}
