import re
from dataclasses import dataclass

import numpy as np
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Chunk, Document
from . import embeddings


@dataclass
class Hit:
    chunk: Chunk
    document_title: str
    score: float = 0

    def source(self) -> dict:
        return {
            "document_id": self.chunk.document_id,
            "document_title": self.document_title,
            "locator": self.chunk.locator,
            "text": self.chunk.text,
        }


def retrieve(session: Session, query: str, document_ids: list[str] | None = None,
             k: int = 8) -> list[Hit]:
    user_id = get_settings().default_user_id
    scope = [Chunk.user_id == user_id, Document.user_id == user_id, Document.status == "ready"]
    if document_ids:
        scope.append(Document.id.in_(document_ids))
    base = select(Chunk, Document.title).join(Document).where(*scope)
    tokens = re.findall(r"[^\W_]+", query, flags=re.UNICODE)
    cleaned = " ".join(tokens)
    if not cleaned:
        if query.strip():
            return []
        rows = session.execute(base.order_by(Document.created_at.desc(), Chunk.ordinal).limit(k))
        return [Hit(chunk, title) for chunk, title in rows]

    params = {"user_id": user_id}
    filters = "c.user_id=:user_id AND d.user_id=:user_id AND d.status='ready'"
    if document_ids:
        names = []
        for index, document_id in enumerate(document_ids):
            name = f"doc_{index}"
            names.append(":" + name)
            params[name] = document_id
        filters += " AND d.id IN (" + ",".join(names) + ")"
    if len(cleaned) < 3:
        escaped = cleaned.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params["query"] = f"%{escaped}%"
        sql = (
            "SELECT c.id FROM chunks c JOIN documents d ON c.document_id=d.id "
            f"WHERE {filters} AND (c.text LIKE :query ESCAPE '\\' "
            "OR c.heading LIKE :query ESCAPE '\\') ORDER BY c.ordinal LIMIT 30"
        )
    else:
        params["query"] = " OR ".join('"' + token + '"' for token in tokens)
        sql = (
            "SELECT c.id FROM chunk_fts JOIN chunks c ON c.id=chunk_fts.chunk_id "
            "JOIN documents d ON d.id=c.document_id "
            f"WHERE chunk_fts MATCH :query AND {filters} "
            "ORDER BY bm25(chunk_fts), c.ordinal LIMIT 30"
        )
    lexical = list(session.execute(text(sql), params).scalars())
    if not lexical and len(cleaned) >= 3:
        # 中文问题没有空白分词；完整短语未命中时，按三字片段补充召回。
        fragments = list(dict.fromkeys(
            run[index:index + 3]
            for run in re.findall(r"[\u3400-\u9fff]{4,}", cleaned)
            for index in range(len(run) - 2)
        ))[:64]
        if fragments:
            params["query"] = " OR ".join('"' + part + '"' for part in fragments)
            lexical = list(session.execute(text(sql), params).scalars())
    rankings = [lexical]
    vector_hits = []
    if embeddings.is_available():
        encoded = embeddings.embed([query])
        if encoded:
            vector = np.frombuffer(encoded[0], dtype=np.float32)
            norm = float(np.linalg.norm(vector))
            if norm:
                for chunk, _ in session.execute(base.where(Chunk.embedding.is_not(None))):
                    if len(chunk.embedding) % 4:
                        continue
                    candidate = np.frombuffer(chunk.embedding, dtype=np.float32)
                    denominator = norm * float(np.linalg.norm(candidate))
                    if candidate.shape == vector.shape and denominator:
                        similarity = float(np.dot(vector, candidate) / denominator)
                        if np.isfinite(similarity):
                            vector_hits.append((chunk.id, similarity))
        vector_hits.sort(key=lambda item: item[1], reverse=True)
        rankings.append([identifier for identifier, _ in vector_hits[:30]])
    fused = {}
    for ranking in rankings:
        for rank, identifier in enumerate(ranking, 1):
            fused[identifier] = fused.get(identifier, 0.0) + 1 / (60 + rank)
    ordered = sorted(fused, key=fused.get, reverse=True)[:k]
    if not ordered:
        return []
    rows = {chunk.id: Hit(chunk, title, fused[chunk.id])
            for chunk, title in session.execute(base.where(Chunk.id.in_(ordered)))}
    return [rows[identifier] for identifier in ordered if identifier in rows]
