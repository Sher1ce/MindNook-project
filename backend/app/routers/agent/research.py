import logging
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...db import get_db
from ...models import Document
from ...schemas import ResearchIngestIn, ResearchIngestOut
from ...services.agent import research
from ...services.materials import documents as service
from ...services.platform import limits
from ...services.platform.auth_context import current_user_id
from ...services.platform.user_llm_secrets import resolve_effective_llm_config

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/research", tags=["研究"])


@router.get("/web-usage")
def web_usage(db: Session = Depends(get_db)):
    return research.web_usage_status(db, resolve_effective_llm_config())


def download(url: str):
    """复用 documents 的 URL 下载实现；延迟导入便于测试替换下载层。"""
    from ..materials.documents import download as document_download
    return document_download(url)


def _existing_document(db: Session, url: str) -> Document | None:
    return db.scalar(select(Document).where(
        Document.user_id == current_user_id(),
        Document.source_url == url,
    ).order_by(Document.created_at, Document.id))


def _out(result, *, already_exists: bool) -> ResearchIngestOut:
    classification = result.classification or {}
    return ResearchIngestOut(
        **result.model_dump(),
        already_exists=already_exists,
        needs_confirmation=bool(classification.get("needs_confirmation")),
        candidates=classification.get("candidates"),
    )


@router.post("/ingest", response_model=ResearchIngestOut)
def ingest_url(body: ResearchIngestIn, db: Session = Depends(get_db)):
    """把网页正文入库；同 URL 幂等，未指定学科时自动归类（低置信返回候选）。"""
    url = body.url.strip()
    try:
        parsed = urlparse(url)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username is not None or parsed.password is not None):
            raise ValueError("非法 URL")
        parsed.port
    except ValueError as exc:
        raise HTTPException(422, "请输入有效的 HTTP 或 HTTPS 地址") from exc

    existing = _existing_document(db, url)
    if existing is not None:
        return _out(service.document_out(db, existing), already_exists=True)

    document = service.new_document(
        db, title=url, source_type="url", source_url=url, tags=body.tags,
        subject_id=body.subject_id,
    )
    try:
        response = download(url)
    except limits.ResourceLimitError:
        raise
    except (ValueError, httpx.InvalidURL) as exc:
        raise HTTPException(422, "请输入有效的 HTTP 或 HTTPS 地址，检查主机名与端口") from exc
    except httpx.HTTPError:
        logger.info("研究入库下载失败：%s", url)
        document.status = "failed"
        document.error = "下载失败，请检查链接与网络连接"
        db.add(document)
        db.commit()
        return _out(service.document_out(db, document), already_exists=False)

    title = BeautifulSoup(response.text, "html.parser").title
    if title and title.get_text(strip=True):
        document.title = title.get_text(strip=True)[:200]
    document = service.save_and_index(db, document, response.text.encode("utf-8"), ".html")
    if body.subject_id is None:
        # 复用现有文档入库的自动归类：高置信直接写入，低置信返回 needs_confirmation + candidates。
        result = service.ingestion_out(db, document, auto_classify=True)
    else:
        result = service.document_out(db, document)
    return _out(result, already_exists=False)
