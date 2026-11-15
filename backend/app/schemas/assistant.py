"""shared：Q9 助手入口及结构化输出；客户端只能提交实体引用。"""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

ID = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=64)]
Surface = Literal["home", "course", "document", "notes", "review"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Anchors(Strict):
    subject_id: ID | None = None
    course_id: ID | None = None
    lesson_id: ID | None = None
    point_id: ID | None = None
    doc_id: ID | None = None
    note_id: ID | None = None
    review_item_id: ID | None = None


class AskIn(Strict):
    surface: Surface
    anchors: Anchors = Field(default_factory=Anchors)
    question: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def nonblank(self):
        if not self.question.strip():
            raise ValueError("问题不能为空")
        return self


class Citation(Strict):
    source: str = Field(min_length=1, max_length=160)
    locator: str = Field(max_length=300)
    # 公开引用补 document_id：由服务端按 read_sources 权威映射填充，不信任模型自报。
    document_id: ID | None = None


class SuggestedAction(Strict):
    kind: Literal["open_review", "open_document", "open_note", "practice", "reteach", "generate_note", "open_course"]
    label: str = Field(min_length=1, max_length=30)
    target: dict[str, ID] = Field(default_factory=dict)


class ModelAnswer(Strict):
    answer_md: str = Field(min_length=1, max_length=6000)
    citations: list[Citation] = Field(max_length=8)
    suggested_actions: list[SuggestedAction] = Field(default_factory=list, max_length=2)


class AskOut(ModelAnswer):
    used_tools: list[str]
    degraded: bool


class AssistantSettings(Strict):
    ai_proactive_hints: bool = True
