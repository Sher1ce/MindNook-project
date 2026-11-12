"""资域：文档版本读取与退休片段清理的响应模型。"""
from datetime import datetime

from pydantic import BaseModel


class DocumentVersionOut(BaseModel):
    id: str
    document_id: str
    job_id: str | None
    reason: str
    content_hash: str
    created_at: datetime
    title: str
    subject_id: str | None
    chapter_id: str | None
    tags: list[str]
    char_count: int
    chunk_count: int


class DocumentVersionList(BaseModel):
    items: list[DocumentVersionOut]
    total: int


class DocumentVersionDetail(DocumentVersionOut):
    """单版本内容：快照自带全文，删除 chunk 实体也不丢审计信息。"""
    snapshot: dict
