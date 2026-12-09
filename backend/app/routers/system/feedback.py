"""Authenticated feedback intake, attachments and administrative review."""
import base64
import binascii
from io import BytesIO
from pathlib import Path
import re
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from PIL import Image
from sqlalchemy.orm import Session

from ...config import ROOT_DIR
from ...db import get_db
from ...models.auth_models import UserFeedback
from ...schemas.feedback import FeedbackIn, FeedbackOut, FeedbackPatch, MAX_FEEDBACK_IMAGE_BYTES
from ...services.platform import limits
from ...services.platform.auth_context import current_user_id, is_admin, require_admin, safe_user_slug

router = APIRouter(prefix="/feedback", tags=["反馈"])
_FORMATS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "BMP": ".bmp"}
_MIMES = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".bmp": "image/bmp"}
_IMAGE_URL = re.compile(r"data:(image/(?:jpeg|jpg|png|webp|bmp));base64,", re.IGNORECASE)
_FILENAME = re.compile(r"[0-9a-f]{32}\.(?:jpg|png|webp|bmp)")


def _decode_image(value: str) -> tuple[bytes, str]:
    header = _IMAGE_URL.match(value)
    try:
        data = base64.b64decode(value[header.end():] if header else value, validate=True)
        if len(data) > MAX_FEEDBACK_IMAGE_BYTES:
            raise limits.ResourceLimitError("反馈图片不能超过 8 MB")
        limits.check_image(data)
        with Image.open(BytesIO(data)) as image:
            suffix = _FORMATS[image.format]
            if header and header[1].lower().replace("image/jpg", "image/jpeg") != _MIMES[suffix]:
                raise ValueError("图片声明格式与实际格式不符")
            image.verify()
        with Image.open(BytesIO(data)) as image:
            image.load()
    except limits.ResourceLimitError:
        raise
    except (binascii.Error, ValueError, OSError, SyntaxError) as exc:
        raise HTTPException(422, "反馈图片无效或格式不受支持") from exc
    return data, suffix


def _image_dir(user_id: str) -> Path:
    root = ROOT_DIR.resolve() / "data" / "uploads" / "feedback"
    try:
        directory = root / safe_user_slug(user_id)
    except ValueError as exc:
        raise HTTPException(404, "反馈图片不存在") from exc
    if directory.resolve() != directory:
        raise HTTPException(404, "反馈图片不存在")
    return directory


@router.post("", response_model=FeedbackOut)
def submit_feedback(body: FeedbackIn, db: Session = Depends(get_db)):
    user_id = current_user_id()
    images = [_decode_image(value) for value in body.images]
    paths = []
    try:
        if images:
            directory = _image_dir(user_id)
            directory.mkdir(parents=True, exist_ok=True)
            for data, suffix in images:
                path = directory / f"{uuid4().hex}{suffix}"
                with path.open("xb") as handle:
                    paths.append(path)
                    handle.write(data)
        return UserFeedback.submit(
            db, user_id, category=body.category, content=body.content, page_path=body.page_path,
            images=[f"/api/feedback/images/{path.parent.name}/{path.name}" for path in paths],
        )
    except Exception:
        for path in paths:
            path.unlink(missing_ok=True)
        raise


@router.get("/images/{user_slug}/{filename}")
def feedback_image(user_slug: str, filename: str):
    user_id = current_user_id()
    if user_slug != user_id and not is_admin():
        raise HTTPException(403, "无权读取此反馈图片")
    if not _FILENAME.fullmatch(filename):
        raise HTTPException(404, "反馈图片不存在")
    path = _image_dir(user_slug) / filename
    if path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1:
        raise HTTPException(404, "反馈图片不存在")
    return FileResponse(path, media_type=_MIMES[path.suffix], headers={
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Cross-Origin-Resource-Policy": "same-origin",
    })


@router.get("", response_model=list[FeedbackOut], dependencies=[Depends(require_admin)])
def list_feedback(db: Session = Depends(get_db)):
    return UserFeedback.newest_first(db)


@router.patch("/{feedback_id}", response_model=FeedbackOut, dependencies=[Depends(require_admin)])
def patch_feedback(feedback_id: str, body: FeedbackPatch, db: Session = Depends(get_db)):
    feedback = UserFeedback.update_status(db, feedback_id, body.status)
    if feedback is None:
        raise HTTPException(404, "反馈不存在")
    return feedback
