from pathlib import Path
import tempfile
from time import perf_counter

from fastapi import APIRouter, File, HTTPException, UploadFile

from .services import ocr

router = APIRouter(prefix="/ocr", tags=["识图"])


@router.post("/preview")
def preview(file: UploadFile = File(...)):
    if not ocr.is_image(file.filename or ""):
        raise HTTPException(400, "仅支持 PNG、JPG、JPEG、WEBP 和 BMP 图片")
    content = file.file.read(ocr.MAX_IMAGE_BYTES + 1)
    if len(content) > ocr.MAX_IMAGE_BYTES:
        raise HTTPException(413, "图片超过 10MB，请压缩后再上传")
    started = perf_counter()
    path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=Path(file.filename).suffix.lower(), delete=False) as temp:
            path = Path(temp.name)
            temp.write(content)
        lines = ocr.extract_lines(path)
        width = height = 0
        try:
            from PIL import Image

            with Image.open(path) as image:
                width, height = image.size
        except Exception:
            pass
        return {"text": "\n".join(lines), "line_count": len(lines),
                "elapsed_ms": int((perf_counter() - started) * 1000),
                "width": width, "height": height}
    except ocr.OcrError as exc:
        raise HTTPException(500, str(exc)) from exc
    finally:
        if path is not None:
            path.unlink(missing_ok=True)
