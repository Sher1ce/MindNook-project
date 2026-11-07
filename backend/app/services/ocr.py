from pathlib import Path
from threading import Lock

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024


class OcrError(Exception):
    pass


_engine = None
_engine_lock = Lock()


def is_image(filename: str) -> bool:
    return Path(filename).suffix.lower() in IMAGE_EXTS


def _get_engine():
    global _engine
    with _engine_lock:
        if _engine is None:
            from rapidocr_onnxruntime import RapidOCR

            _engine = RapidOCR()
    return _engine


def ocr_available() -> bool:
    try:
        _get_engine()
        return True
    except Exception:
        return False


def extract_items(path: Path) -> list[dict]:
    try:
        result, _ = _get_engine()(str(path))
        items = []
        for box, text, score in result or []:
            text = text.strip()
            if score >= 0.5 and text:
                items.append({"box": [[float(x), float(y)] for x, y in box],
                              "text": text, "score": float(score)})
        return items
    except Exception as exc:
        raise OcrError(f"图片识别失败：{exc}") from exc


def image_size(path: Path) -> tuple[int, int]:
    try:
        from PIL import Image

        with Image.open(path) as image:
            return image.size
    except Exception:
        return 0, 0


def extract_lines(path: Path) -> list[str]:
    from .ocr_layout import build_layout

    try:
        return build_layout(extract_items(path), *image_size(path))["lines"]
    except OcrError:
        raise
    except Exception as exc:
        raise OcrError(f"图片识别失败：{exc}") from exc
