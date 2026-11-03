import httpx

from ..config import get_settings


class SearchNotConfigured(Exception):
    pass


class SearchError(Exception):
    pass


def search_web(query: str, max_results: int = 5) -> list[dict]:
    key = get_settings().tavily_api_key.strip()
    if not key:
        raise SearchNotConfigured("未配置 TAVILY_API_KEY，请前往 tavily.com 申请并在 .env 中填写后重启")
    try:
        response = httpx.post(
            "https://api.tavily.com/search",
            json={"api_key": key, "query": query, "max_results": max_results, "search_depth": "basic"},
            timeout=20,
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
