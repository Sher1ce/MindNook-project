"""Budgets checked before document expansion and image decoding."""
from io import BytesIO
from pathlib import Path
import warnings
from zipfile import ZipFile

from PIL import Image

MAX_DOCUMENT_BYTES = 60 * 1024 * 1024
MAX_SPLIT_UPLOAD_BYTES = 100 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
MAX_PDF_PAGES = 200
MAX_DOCX_ENTRIES = 2048
MAX_DOCX_EXPANDED_BYTES = 128 * 1024 * 1024
MAX_DOCX_MEMBER_BYTES = 32 * 1024 * 1024
MAX_DOCX_COMPRESSION_RATIO = 200


class ResourceLimitError(ValueError):
    pass


def check_bytes(size):
    if size > MAX_DOCUMENT_BYTES:
        raise ResourceLimitError("文件超过 60MB，请缩小后重试")


def check_image(source):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(source) if isinstance(source, bytes) else source) as image:
                if image.format not in {"PNG", "JPEG", "WEBP", "BMP"}:
                    raise ValueError("图片真实格式必须为 PNG、JPEG、WEBP 或 BMP")
                width, height = image.size
                if width * height * getattr(image, "n_frames", 1) > MAX_IMAGE_PIXELS:
                    raise ResourceLimitError("图片像素超过处理上限，请缩小后重试")
                return width, height
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ResourceLimitError("图片像素超过处理上限，请缩小后重试") from exc
    except ResourceLimitError:
        raise
    except (OSError, ValueError) as exc:
        raise ValueError("图片损坏或真实格式不受支持") from exc


def check_docx(path: Path):
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_DOCX_ENTRIES:
            raise ResourceLimitError("DOCX 解压条目超过处理上限")
        if sum(entry.file_size for entry in entries) > MAX_DOCX_EXPANDED_BYTES:
            raise ResourceLimitError("DOCX 解压总量超过处理上限")
        for entry in entries:
            if (entry.file_size > MAX_DOCX_MEMBER_BYTES
                    or entry.file_size > max(1, entry.compress_size) * MAX_DOCX_COMPRESSION_RATIO):
                raise ResourceLimitError("DOCX 解压大小或压缩比超过处理上限")
        # Read bounded blocks to validate actual expansion/CRC before python-docx reads XML.
        expanded = 0
        for entry in entries:
            with archive.open(entry) as stream:
                while block := stream.read(64 * 1024):
                    expanded += len(block)
                    if expanded > MAX_DOCX_EXPANDED_BYTES:
                        raise ResourceLimitError("DOCX 解压总量超过处理上限")
