import logging

import numpy as np

from ..config import get_settings

logger = logging.getLogger(__name__)
_model = None
_failed = False


def is_available() -> bool:
    global _model, _failed
    if get_settings().embeddings.lower() == "off" or _failed:
        return False
    if _model is not None:
        return True
    try:
        from fastembed import TextEmbedding

        _model = TextEmbedding(model_name=get_settings().embedding_model)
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
