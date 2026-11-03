import logging
import os
from pathlib import Path

import numpy as np

from ..config import ROOT_DIR, get_settings

logger = logging.getLogger(__name__)
_model = None
_failed = False


def cache_dir() -> Path:
    """模型缓存放在项目 data/ 下，避免落到临时目录被清理。"""
    path = ROOT_DIR / "data" / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def is_available() -> bool:
    global _model, _failed
    settings = get_settings()
    if settings.embeddings.lower() == "off" or _failed:
        return False
    if _model is not None:
        return True
    try:
        # 国内网络可通过 .env 里的 HF_ENDPOINT 切换到镜像站
        if settings.hf_endpoint:
            os.environ.setdefault("HF_ENDPOINT", settings.hf_endpoint)
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

        from fastembed import TextEmbedding

        _model = TextEmbedding(
            model_name=settings.embedding_model,
            cache_dir=str(cache_dir()),
        )
        return True
    except Exception:
        _failed = True
        logger.info("向量模型不可用，已切换为 FTS5 检索")
        return False


def embed(texts: list[str]) -> list[bytes] | None:
    global _failed
    if not is_available():
        return None
    try:
        vectors = [np.asarray(vector, dtype=np.float32) for vector in _model.embed(texts)]
        if len(vectors) != len(texts) or any(
            vector.ndim != 1 or not vector.size or not np.isfinite(vector).all()
            for vector in vectors
        ):
            raise ValueError("向量格式不正确")
        return [vector.tobytes() for vector in vectors]
    except Exception:
        _failed = True
        logger.info("向量计算失败，已切换为 FTS5 检索")
        return None
