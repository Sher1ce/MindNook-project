from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Literal

from fastapi import APIRouter, File, HTTPException, UploadFile

from ...config import Settings, get_settings
from ...services.platform import limits
from ...services.platform.heavy_work import PDF_WORK, guard_heavy_work
from ...services.materials import ocr, ocr_calibrate, ocr_layout, ocr_vision

router = APIRouter(prefix="/ocr", tags=["识图"])


@router.get("/capabilities")
def capabilities():
    config = ocr_vision.effective_vision_config(get_settings())
    return {"vision_available": config is not None, "vision_model": config.model if config else None}


def _fast_preview(path: Path, settings: Settings, original_size: tuple[int, int]) -> dict:
    with ocr.preprocess_image(path) as processed:
        items = ocr.extract_items(processed)
        size = original_size if processed == path else ocr.image_size(processed)
    layout = ocr_layout.build_layout(items, *size)
    started = perf_counter()
    calibrated = ocr_calibrate.calibrate(layout["blocks"], settings)
    skipped = calibrated["skip_reason"]
    immediate_skip = skipped in {"disabled", "no_key", "no_text", "nothing_to_fix"}
    calibration_ms = 0 if immediate_skip else int((perf_counter() - started) * 1000)
    average, low_confidence = ocr.compute_confidence(items)
    return {"text": "\n".join(block["text"] for block in calibrated["blocks"]),
            "line_count": len(layout["lines"]), "calibration_ms": calibration_ms,
            "calibration_skipped": skipped, "avg_confidence": average,
            "low_confidence": low_confidence, **calibrated}


def _vision_preview(path: Path, settings: Settings) -> dict:
    text = ocr_vision.extract_vision_markdown(path, settings)
    return {"text": text, "line_count": len(text.splitlines()), "blocks": [],
            "calibration_ms": 0, "calibration_skipped": "vision_mode", "skip_reason": "vision_mode",
            "calibrated": False, "avg_confidence": None, "low_confidence": False}


@router.post("/preview")
@guard_heavy_work(PDF_WORK)
def preview(file: UploadFile = File(...), mode: Literal["fast", "vision"] = "fast"):
    settings = get_settings()
    available = ocr_vision.vision_available(settings)
    if mode == "vision" and not available:
        raise HTTPException(400, "尚未配置视觉模型（VISION_MODEL），请先在环境变量中配置后再使用高精度公式识图")
    filename = file.filename or ""
    if not ocr.is_image(filename):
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
    try:
        with TemporaryDirectory(prefix="ocr-upload-") as directory:
            path = Path(directory) / f"upload{Path(filename).suffix.lower()}"
            path.write_bytes(content)
            size = ocr.image_size(path)
            result = (_vision_preview(path, settings) if mode == "vision"
                      else _fast_preview(path, settings, size))
            return {**result, "width": size[0], "height": size[1], "mode_used": mode,
                    "vision_available": available, "elapsed_ms": int((perf_counter() - started) * 1000)}
    except ocr.OcrError as exc:
        raise HTTPException(500, str(exc)) from exc
