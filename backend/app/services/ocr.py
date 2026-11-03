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


def extract_lines(path: Path) -> list[str]:
    try:
        result, _ = _get_engine()(str(path))
        lines = []
        for box, text, score in result or []:
            text = text.strip()
            if score >= 0.5 and text:
                lines.append((min(point[1] for point in box), text))
        lines.sort(key=lambda line: line[0])
        return [text for _, text in lines]
    except Exception as exc:
        raise OcrError(f"图片识别失败：{exc}") from exc
