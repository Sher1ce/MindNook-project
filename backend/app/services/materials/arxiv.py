import xml.etree.ElementTree as ET

import httpx

from ..agent.websearch import SearchError

NS = {"atom": "http://www.w3.org/2005/Atom"}


def search_arxiv(query: str, max_results: int = 5) -> list[dict]:
    try:
        response = httpx.get(
            "http://export.arxiv.org/api/query",
            params={"search_query": f"all:{query}", "start": 0, "max_results": max_results},
            timeout=20,
            follow_redirects=True,
        )
        response.raise_for_status()
        root = ET.fromstring(response.content)
        if root.tag != "{http://www.w3.org/2005/Atom}feed":
            raise ValueError("返回内容不是 Atom 数据")
        results = []
        for entry in root.findall("atom:entry", NS)[:max_results]:
            def value(name: str, entry: ET.Element = entry) -> str:
                text = entry.findtext(f"atom:{name}", default="", namespaces=NS)
                return " ".join(text.split())

            abs_url = value("id")
            pdf_url = abs_url.replace("/abs/", "/pdf/")
            for link in entry.findall("atom:link", NS):
                if link.get("title") == "pdf" or link.get("type") == "application/pdf":
                    pdf_url = link.get("href", pdf_url)
            results.append({
                "title": value("title"),
                "authors": [author.findtext("atom:name", default="", namespaces=NS)
                            for author in entry.findall("atom:author", NS)],
                "summary": value("summary"), "pdf_url": pdf_url,
                "abs_url": abs_url, "published": value("published"),
            })
        return results
    except (httpx.HTTPError, ET.ParseError, ValueError) as exc:
        raise SearchError("arXiv 检索失败，请稍后重试") from exc
