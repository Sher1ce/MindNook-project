from concurrent.futures import ThreadPoolExecutor

import httpx

from ..config import get_settings


class SearchNotConfigured(Exception):
    pass


class SearchError(Exception):
    pass


class WebSearchError(SearchError):
    def __init__(self, message: str, *, timed_out: bool = False):
        super().__init__(message)
        self.timed_out = timed_out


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
