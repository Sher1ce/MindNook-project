"""知域：章节笔记存储契约与安全响应契约。"""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

ID = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Citation(StrictModel):
    source: ID
    locator: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    # 公开引用补 document_id：服务端按 read_sources 映射填充，旧笔记允许为空。
    document_id: ID | None = None


class Example(StrictModel):
    question: Text
    answer: Text


class SelfCheck(StrictModel):
    q: Text
    a: Text


class NoteContent(StrictModel):
    """DESIGN-SYSTEM §5；答案仅在服务端存储，不直接序列化。"""
    summary: Text
    points: list[Text] = Field(min_length=3, max_length=5)
    why_it_matters: Text
    how_to_use: Text
    pitfalls: list[Text] = Field(min_length=1, max_length=8)
    example: Example
    citations: list[Citation] = Field(min_length=1, max_length=12)
    self_check: list[SelfCheck] = Field(min_length=3, max_length=3)


class GenerateNote(StrictModel):
    lesson_id: ID | None = None
    point_ids: list[ID] | None = Field(None, min_length=1, max_length=50)

    @model_validator(mode="after")
    def one_scope(self):
        if (self.lesson_id is None) == (self.point_ids is None):
            raise ValueError("须且只能选择 lesson_id 或 point_ids")
        return self


class PublicExample(StrictModel):
    question: Text


class PublicSelfCheck(StrictModel):
    q: Text


class PublicContent(StrictModel):
    summary: Text
    points: list[Text] = Field(min_length=3, max_length=5)
    why_it_matters: Text
    how_to_use: Text
    pitfalls: list[Text] = Field(min_length=1, max_length=8)
    example: PublicExample
    citations: list[Citation] = Field(min_length=1, max_length=12)
    self_check: list[PublicSelfCheck] = Field(min_length=3, max_length=3)


class EditNote(StrictModel):
    version: int = Field(ge=1)
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    content_json: PublicContent


class NoteOut(BaseModel):
    origin: str | None = None
    source_session_id: str | None = None
    source_session_title: str | None = None
    id: str
    subject_id: str
    course_id: str | None
    lesson_id: str | None
    chapter_key: str
    title: str
    content_json: PublicContent
    status: Literal["draft", "confirmed"]
    degraded: bool
    citations_json: list[Citation]
    version: int
    created_at: datetime
    updated_at: datetime


class NotePage(BaseModel):
    pending_auto_draft_count: int = 0
    items: list[NoteOut]
    total: int
    limit: int
    offset: int


class SubjectMergeIn(StrictModel):
    subject_id: ID
    note_ids: list[ID] | None = None
    include_drafts: bool = False


class MergedChapterMeta(BaseModel):
    note_id: str
    title: str
    chapter_key: str
    status: Literal["draft", "confirmed"]
    version: int
    updated_at: datetime
    citations_count: int


class SubjectMergeOut(BaseModel):
    subject_id: str
    subject_name: str
    title: str
    chapter_count: int
    chapters: list[MergedChapterMeta]
    citations: list[Citation]
    markdown: str
    warnings: list[str]
