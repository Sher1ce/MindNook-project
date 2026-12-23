"""聊：对话图片附件暂存、多模态消息装配与本地 RapidOCR 工具化。"""
from __future__ import annotations

import base64
from io import BytesIO
from pathlib import Path
import re
from uuid import uuid4

from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...config import ROOT_DIR, get_settings
from ...schemas.agent_actions import MAX_CHAT_IMAGES
from ..materials import ocr, ocr_layout
from .ai_contract import CODE_INVALID_ARGS, ToolError, ToolOutput
from ..platform.auth_context import current_user_id, safe_user_slug
from .llm import call_chat, stream_chat

_DATA_URL_RE = re.compile(r"^data:(image/(?:png|jpeg|jpg|webp|bmp));base64,([A-Za-z0-9+/=\s]+)$", re.IGNORECASE)
_IMAGE_ID_RE = re.compile(r"[A-Fa-f0-9]{32}")
_IMAGE_SUFFIXES = {
    "image/png": ".png", "image/jpeg": ".jpg", "image/jpg": ".jpg",
    "image/webp": ".webp", "image/bmp": ".bmp",
}
_MAX_IMAGE_BYTES = 8 * 1024 * 1024


class OcrImageArgs(BaseModel):
    image_id: str = Field(min_length=8, max_length=64, description="对话中附带的图片 ID")


def _chat_image_dir(user_id: str | None = None) -> Path:
    root = (ROOT_DIR / "data").resolve() / "uploads" / "chat_images"
    if not get_settings().auth_enabled:
        return root.resolve()
    directory = root / safe_user_slug(user_id if user_id is not None else current_user_id())
    if directory.resolve() != directory:
        raise ValueError("图片存储目录无效")
    return directory


def stage_chat_images(data_urls: list[str], user_id: str | None = None) -> list[dict[str, str]]:
    """校验并暂存本轮上传的图片，返回可供原图直传和 OCR 工具按需读取的元信息。"""
    staged: list[dict[str, str]] = []
    if not data_urls:
        return staged
    image_dir = _chat_image_dir(user_id)
    for raw_url in data_urls[:MAX_CHAT_IMAGES]:
        text = (raw_url or "").strip()
        match = _DATA_URL_RE.match(text)
        if not match:
            continue
        mime = match.group(1).lower()
        try:
            raw_bytes = base64.b64decode(match.group(2), validate=True)
        except Exception:
            continue
        if not raw_bytes or len(raw_bytes) > _MAX_IMAGE_BYTES:
            continue
        upright = _upright_image(raw_bytes)
        if upright is not None:
            raw_bytes = upright
            text = f"data:{mime};base64,{base64.b64encode(upright).decode('ascii')}"
        image_id = uuid4().hex
        target = image_dir / f"{image_id}{_IMAGE_SUFFIXES[mime]}"
        image_dir.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw_bytes)
        staged.append({"image_id": image_id, "mime": mime, "data_url": text, "path": str(target)})
    return staged


def _upright_image(raw_bytes: bytes) -> bytes | None:
    try:
        with Image.open(BytesIO(raw_bytes)) as image:
            if image.getexif().get(274, 1) == 1:
                return None
            with ImageOps.exif_transpose(image) as upright:
                with BytesIO() as output:
                    if image.format == "JPEG" and upright.mode not in {"RGB", "L"}:
                        with upright.convert("RGB") as rgb:
                            rgb.save(output, format=image.format)
                    else:
                        upright.save(output, format=image.format)
                    return output.getvalue() if output.tell() <= _MAX_IMAGE_BYTES else None
    except Exception:
        return None


def resolve_image_file(image_id: str, user_id: str | None = None) -> Path:
    """只读取图片目录内由暂存逻辑命名的文件。"""
    if not _IMAGE_ID_RE.fullmatch(image_id):
        raise ValueError("无效的图片 ID")
    image_dir = _chat_image_dir(user_id)
    image_id = image_id.lower()
    for suffix in sorted(set(_IMAGE_SUFFIXES.values())):
        candidate = image_dir / f"{image_id}{suffix}"
        if candidate.is_file() and candidate.resolve() == candidate:
            return candidate
    raise FileNotFoundError("未找到对应的图片附件")


def image_urls(staged: list[dict[str, str]]) -> list[str]:
    return [f"/api/chat/images/{item['image_id']}" for item in staged]


def extract_text_for_image(image_id: str, user_id: str | None = None) -> dict[str, object]:
    try:
        path = resolve_image_file(image_id.strip(), user_id=user_id)
    except (ValueError, FileNotFoundError) as exc:
        raise ToolError(CODE_INVALID_ARGS, str(exc)) from exc
    try:
        with ocr.preprocess_image(path) as processed:
            items = ocr.extract_items(processed)
            size = ocr.image_size(processed)
        layout = ocr_layout.build_layout(items, *size)
        text = "\n".join(layout.get("lines") or [])
    except ocr.OcrError as exc:
        raise ToolError(CODE_INVALID_ARGS, str(exc)) from exc
    return {"image_id": image_id, "text": text, "line_count": len(layout.get("lines") or [])}


def ocr_extract_image(db: Session, user_id: str, args: OcrImageArgs) -> ToolOutput:
    """Agent 工具：当图片包含密集小字、长篇选项或需精确入库文本时，调用本地 RapidOCR 提取文字。"""
    del db
    return ToolOutput(extract_text_for_image(args.image_id, user_id=user_id))


def build_multimodal_user_content(text: str, staged: list[dict[str, str]]) -> str | list[dict[str, object]]:
    """当存在图片附件时构造 OpenAI 兼容多模态消息，并在文本中附上 image_id 供 OCR 工具按需调用。"""
    if not staged:
        return text
    ids = ", ".join(item["image_id"] for item in staged)
    prompt_text = f"{text}\n\n[附带原图 ID: {ids}；你已可直接看图，若遇密集小字/公式核对或需精确转录入库，可调用 ocr_extract_image]"
    parts: list[dict[str, object]] = [{"type": "text", "text": prompt_text}]
    for item in staged:
        parts.append({"type": "image_url", "image_url": {"url": item["data_url"]}})
    return parts


def fallback_images_as_text(text: str, staged: list[dict[str, str]]) -> str:
    """当所选模型不支持原生视觉输入时，自动使用本地 OCR 转录后回退为纯文本。"""
    if not staged:
        return text
    blocks: list[str] = []
    for idx, item in enumerate(staged, start=1):
        try:
            res = extract_text_for_image(item["image_id"])
            extracted = str(res.get("text") or "").strip() or "（图片中未识别出清晰文字）"
        except ToolError:
            extracted = "（图片识别失败）"
        blocks.append(f"[图片 {idx} 识图内容]\n{extracted}")
    return f"{text}\n\n" + "\n\n".join(blocks)


def stream_or_ocr_fallback(llm, messages: list[dict], user_text: str, staged: list[dict[str, str]], *,
                           temperature: float, stream: bool = True):
    """优先原图直传，未收到内容时可用本地 OCR 回退。"""
    def request(batch):
        if stream:
            return stream_chat(llm, batch, temperature=temperature)
        return (call_chat(llm, batch, temperature=temperature),)

    if not staged or not messages:
        return request(messages)
    chunks = []
    try:
        chunks.extend(request(messages))
    except Exception as exc:
        if any(chunks) or isinstance(exc, TypeError) or isinstance(exc.__cause__, TypeError):
            raise
        fallback = {"role": "user", "content": fallback_images_as_text(user_text, staged)}
        return request([*messages[:-1], fallback])
    return chunks


def resolve_agent_or_fallback_chunks(
    agent,
    llm,
    messages: list[dict],
    user_text: str,
    staged: list[dict[str, str]],
    *,
    temperature: float,
    stream: bool = True,
):
    """统一非流式与流式出口：Agent 有正文直接复用；模型不可用降级空结果不重复请求模型。"""
    if agent and agent.chunks:
        return agent.chunks
    if agent is not None and agent.degraded_reason == "model_unavailable":
        from ...llm import LLMError
        raise LLMError("模型服务暂时不可用，请稍后重试")
    return stream_or_ocr_fallback(llm, messages, user_text, staged, temperature=temperature, stream=stream)


TOOL_DEFINITIONS = (
    ("ocr_extract_image", "使用本地 RapidOCR 提取对话附带图片中的精确文字与行序（看图时遇密集小字/试卷选项/需精确抄录时调用）", OcrImageArgs, ocr_extract_image),
)
