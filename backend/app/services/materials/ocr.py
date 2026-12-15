from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory
from threading import Lock

from PIL import Image, ImageOps

from ..platform.heavy_work import PDF_WORK, guard_heavy_work

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024


class OcrError(Exception):
    pass


_engine = None
_engine_lock = Lock()


def is_image(filename: str) -> bool:
    return Path(filename).suffix.lower() in IMAGE_EXTS


def _prepare_image(original: Image.Image, max_dim: int, force_png: bool) -> Image.Image | None:
    image = original
    if original.getexif().get(274) in range(2, 9):
        image = ImageOps.exif_transpose(original)
    if ("transparency" in image.info
            or ("A" in image.getbands() and image.getchannel("A").getextrema()[0] < 255)):
        rgba = image.convert("RGBA")
        image = Image.new("RGB", rgba.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
    elif image.mode not in {"1", "L", "LA", "RGB"}:
        image = image.convert("RGB")

    if max(image.size) > max_dim:
        if image is original:
            image = original.copy()
        image.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

    darkest, lightest = image.convert("L").getextrema()
    if 0 < lightest - darkest < 96:
        rgb = image.convert("RGB")
        return Image.blend(rgb, ImageOps.autocontrast(rgb, preserve_tone=True), 0.3)
    if force_png or image is not original:
        return image if image.mode == "RGB" else image.convert("RGB")
    return None


@contextmanager
def preprocess_image(path: Path, max_dim: int = 2200, *, force_png: bool = False) -> Iterator[Path]:
    """Yield the original when unchanged, otherwise a temporary RGB PNG."""
    with ExitStack() as stack:
        processed = path
        try:
            with Image.open(path) as original:
                image = _prepare_image(original, max_dim, force_png)
                if image is not None:
                    directory = stack.enter_context(TemporaryDirectory(prefix="ocr-preprocessed-"))
                    processed = Path(directory) / "image.png"
                    with image:
                        image.info.clear()
                        image.save(processed, "PNG")
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise OcrError("图片预处理失败，请检查图片是否损坏") from exc
        yield processed


def compute_confidence(items: list[dict]) -> tuple[float | None, bool]:
    if not items:
        return None, True
    average = fmean(item["score"] for item in items)
    return round(average, 4), average < 0.78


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


@guard_heavy_work(PDF_WORK)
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
    except (MemoryError, TimeoutError):
        raise
    except Exception as exc:
        raise OcrError(f"图片识别失败：{exc}") from exc


def image_size(path: Path) -> tuple[int, int]:
    try:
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
    except (MemoryError, TimeoutError):
        raise
    except Exception as exc:
        raise OcrError(f"图片识别失败：{exc}") from exc
