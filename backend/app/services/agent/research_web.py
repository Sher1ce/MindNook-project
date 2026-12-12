"""研究助理的联网检索、网页读取与来源整理。"""
import logging
import re
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone
from time import monotonic
from urllib.parse import urlparse

from ..platform.coverage import query_terms
from . import websearch
from .web_search_sources import readable_raw_content

logger = logging.getLogger(__name__)

MAX_SEARCHES = 2
MAX_RESULTS = 5
MAX_PAGES = 3
MAX_EXTRACT_URLS = 2
MAX_CONTEXT_CHARS = 6000
MAX_PAGE_EXCERPT = 2400
PARAGRAPHS_PER_PAGE = 4
MAX_QUERY_LENGTH = 120
SEARCH_TIMEOUT = 8.0
FETCH_TIMEOUT = 8.0
_PUBLIC_DOMAINS = ("wikipedia.org", "arxiv.org", "doi.org")
_ACADEMIC_SUFFIXES = (".edu", ".gov", ".edu.cn", ".gov.cn", ".ac.uk", ".gov.uk")
_EXTRACT_FIRST_DOMAINS = ("zhihu.com", "csdn.net", "mp.weixin.qq.com")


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


def _fetch_priority(result: dict) -> int:
    host = (urlparse(result["url"]).hostname or "").rstrip(".")
    if host.endswith(_ACADEMIC_SUFFIXES) or any(
        host == domain or host.endswith(f".{domain}") for domain in _PUBLIC_DOMAINS
    ):
        return 0
    return 1


def _extract_first(url: str) -> bool:
    host = (urlparse(url).hostname or "").rstrip(".")
    return any(host == domain or host.endswith(f".{domain}") for domain in _EXTRACT_FIRST_DOMAINS)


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


def _fetch_pages(targets, deadline):
    if not targets:
        return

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
                yield result, exc
            else:
                logger.info("研究助理抓取网页失败：%s", exc)
        except Exception as exc:
            logger.info("研究助理抓取网页失败：%s", exc)


def _readable_page(page) -> bool:
    return isinstance(page, dict) and isinstance(page.get("text"), str) and bool(page["text"].strip())


def _append_fetched_pages(plan, targets, pages, deadline, extract_attempts):
    ready, direct_targets = {}, []
    for result in targets:
        url = result["url"]
        if result.get("raw_content"):
            ready[url] = {"url": url, "text": result["raw_content"]}
        elif _extract_first(url):
            ready[url] = websearch.PageFetchError(websearch.WAF_FALLBACK_NOTE, reason="waf", waf_url=url)
        else:
            direct_targets.append(result)
    ready.update((result["url"], page) for result, page in _fetch_pages(direct_targets, deadline))
    outcomes = [(result, ready[result["url"]]) for result in targets if result["url"] in ready]
    readable_count = sum(_readable_page(page) for _, page in outcomes)
    remaining = min(MAX_PAGES - plan.pages_read - readable_count, MAX_EXTRACT_URLS - len(extract_attempts))
    waf_urls = dict.fromkeys(
        page.waf_url for _, page in outcomes
        if isinstance(page, websearch.PageFetchError)
        and page.waf_url
        and page.waf_url not in extract_attempts
    )
    extract_urls = list(waf_urls)[:max(0, remaining)]
    extract_attempts.update(extract_urls)
    extracted = websearch.extract_waf_pages(extract_urls, deadline) if extract_urls else {}

    for result, page in outcomes:
        fallback_note = None
        if isinstance(page, websearch.PageFetchError):
            page = extracted.get(page.waf_url)
            if page is None:
                page = {"text": result["snippet"].strip()}
                fallback_note = websearch.WAF_FALLBACK_NOTE
        if not _readable_page(page):
            continue
        if fallback_note:
            if plan.fetch_note is None:
                plan.fetch_note = fallback_note
                yield {"stage": "fetch", "detail": fallback_note}
        elif plan.pages_read >= MAX_PAGES:
            continue
        else:
            plan.pages_read += 1
        title = page.get("title")
        pages.append({
            "title": title[:200] if isinstance(title, str) and title else result["title"],
            "url": clean_web_url(page.get("url")) or result["url"],
            "snippet": result["snippet"],
            "fetched_at": _utc_iso(page.get("fetched_at")),
            "text": page["text"],
            "fallback_note": fallback_note,
        })
    return any(isinstance(page, websearch.PageFetchError) for _, page in outcomes)


def search_and_fetch(plan, queries, reserve, usage_today):
    """按联网额度逐步检索，多次搜索共用一个超时预算。"""
    search_error = None
    results, seen = [], set()
    search_deadline = 0.0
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
            search_deadline = monotonic() + SEARCH_TIMEOUT
        timeout = SEARCH_TIMEOUT if index == 0 else search_deadline - monotonic()
        if timeout <= 0:
            search_error = "timeout"
            break
        try:
            batch = websearch.search_for_chat(query, MAX_RESULTS, timeout)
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
            result = {
                "title": title[:200] if isinstance(title, str) and title else url,
                "url": url,
                "domain": domain_of(url),
                "snippet": snippet[:500] if isinstance(snippet, str) else "",
            }
            raw = readable_raw_content(item.get("raw_content"))
            if raw:
                result["raw_content"] = raw
            results.append(result)
            if len(results) >= MAX_RESULTS:
                break
        if len(results) >= 3:
            break

    if not results:
        plan.skip_reason = plan.skip_reason or search_error or "no_results"
        if not search_error:
            yield {"stage": "web_search", "detail": "没有找到相关网页，继续使用本地资料…"}
    else:
        plan.results = [{key: value for key, value in result.items() if key != "raw_content"} for result in results]
        pages = []
        extract_attempts = set()
        deadline = monotonic() + FETCH_TIMEOUT * 1.5
        ranked = sorted(results, key=_fetch_priority)
        targets = ranked[:MAX_PAGES]
        for index in range(len(targets)):
            yield {"stage": "fetch", "detail": f"正在阅读第 {index + 1} 页网页…",
                   "page": index + 1, "total": len(targets)}
        had_waf = yield from _append_fetched_pages(plan, targets, pages, deadline, extract_attempts)
        extra_targets = ranked[MAX_PAGES:MAX_RESULTS]
        if had_waf and plan.pages_read < MAX_PAGES and extra_targets and monotonic() < deadline:
            yield from _append_fetched_pages(plan, extra_targets, pages, deadline, extract_attempts)
        pages.sort(key=lambda page: page.get("fallback_note") is not None)
        query = " ".join([plan.question] + queries)
        plan.sources = _select_sources(query, pages)
        if plan.sources:
            plan.skip_reason = None
        else:
            plan.skip_reason = "fetch_failed"
            yield {"stage": "fetch", "detail": "网页正文抓取失败，继续使用本地资料…"}
