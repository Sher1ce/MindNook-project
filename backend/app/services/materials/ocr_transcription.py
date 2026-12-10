"""Transcribe a rendered page into Markdown using a configured provider or RapidOCR."""

import json
from pathlib import Path
from typing import NamedTuple

import httpx

from ...config import Settings, get_settings
from ...llm import public_provider_client
from . import ocr, ocr_vision

_MAX_RESPONSE_BYTES = 1024 * 1024


class PageTranscription(NamedTuple):
    markdown: str
    warning: str


def _external_markdown(path: Path, settings: Settings) -> str:
    headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
    if key := settings.ocr_transcribe_key.strip():
        headers["Authorization"] = f"Bearer {key}"
    with (
        ocr.preprocess_image(path, max_dim=2048, force_png=True) as png,
        png.open("rb") as image,
        public_provider_client(timeout=settings.vision_timeout) as client,
        client.stream("POST", settings.ocr_transcribe_url.strip(), headers=headers,
                      files={"file": ("page.png", image, "image/png")}) as response,
    ):
        response.raise_for_status()
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise ValueError("转写服务返回了不受支持的编码")
        body = bytearray()
        for block in response.iter_bytes(chunk_size=64 * 1024):
            if len(body) + len(block) > _MAX_RESPONSE_BYTES:
                raise ValueError("转写服务响应超过上限")
            body.extend(block)
    result = json.loads(body)
    markdown = result.get("markdown") if isinstance(result, dict) else None
    if not isinstance(markdown, str) or not markdown.strip():
        raise ValueError("转写服务未返回 Markdown")
    return markdown.strip()


def transcribe_page(path: Path, *, local_fallback: bool = True) -> PageTranscription:
    """Use the external override or vision; callers can retain their own layout-aware fallback."""
    settings = get_settings()
    if settings.ocr_transcribe_url.strip():
        try:
            return PageTranscription(_external_markdown(path, settings), "")
        except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, ocr.OcrError):
            markdown, warning = "", "AI 加强的外部 Markdown 转写失败，将尝试本地 OCR"
    else:
        markdown, warning = ocr_vision.try_vision_markdown(path)
    if not markdown and local_fallback:
        with ocr.preprocess_image(path) as processed:
            markdown = "\n".join(item["text"] for item in ocr.extract_items(processed)).strip()
    return PageTranscription(markdown, warning)
