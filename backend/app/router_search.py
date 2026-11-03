from fastapi import APIRouter

from .schemas import ArxivOut, SearchIn, WebOut
from .services.arxiv import search_arxiv
from .services.websearch import search_web

router = APIRouter(prefix="/search", tags=["搜索"])


@router.post("/web", response_model=WebOut)
def web_search(body: SearchIn):
    return WebOut(results=search_web(body.query, body.max_results))


@router.post("/arxiv", response_model=ArxivOut)
def arxiv_search(body: SearchIn):
    return ArxivOut(results=search_arxiv(body.query, body.max_results))
