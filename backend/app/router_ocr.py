from pathlib import Path
import tempfile
from time import perf_counter

from fastapi import APIRouter, File, HTTPException, UploadFile

from .config import get_settings
from .services import ocr, ocr_calibrate, ocr_layout
from .services import limits

router = APIRouter(prefix="/ocr", tags=["识图"])


@router.post("/preview")
def preview(file: UploadFile = File(...)):
    if not ocr.is_image(file.filename or ""):
        raise HTTPException(400, "仅支持 PNG、JPG、JPEG、WEBP 和 BMP 图片")
    content = file.file.read(ocr.MAX_IMAGE_BYTES + 1)
    if len(content) > ocr.MAX_IMAGE_BYTES:
        raise HTTPException(413, "图片超过 10MB，请压缩后再上传")
    try:
        limits.check_image(content)
    except limits.ResourceLimitError:
        raise
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    started = perf_counter()
    path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=Path(file.filename).suffix.lower(), delete=False) as temp:
            path = Path(temp.name)
            temp.write(content)
        width, height = ocr.image_size(path)
        layout = ocr_layout.build_layout(ocr.extract_items(path), width, height)
        calibration_started = perf_counter()
        calibrated = ocr_calibrate.calibrate(layout["blocks"], get_settings())
        immediate_skip = calibrated["skip_reason"] in {"disabled", "no_key", "no_text", "nothing_to_fix"}
        calibration_ms = 0 if immediate_skip else int((perf_counter() - calibration_started) * 1000)
        text = "\n".join(block["text"] for block in calibrated["blocks"])
        return {"text": text, "line_count": len(layout["lines"]),
                "elapsed_ms": int((perf_counter() - started) * 1000),
                "calibration_ms": calibration_ms,
                "calibration_skipped": calibrated["skip_reason"],
                "width": width, "height": height, **calibrated}
    except ocr.OcrError as exc:
        raise HTTPException(500, str(exc)) from exc
    finally:
        if path is not None:
            path.unlink(missing_ok=True)
