"""AI 助手工具请求契约（shared，裁决 §4.3–4.7）。

只放第一批 5 个只读工具的参数 schema：每级 additionalProperties=false，
ID 1–64、Query 1–200、limit 按工具上限（5/8/10/10）。响应是 ToolResult 字典，
由 `services/ai_contract.py` 构造，不在本模块声明为模型。

`get_mistakes` 的 point_id / subject_id 严格 oneOf 互斥（裁决 §4.6）。
"""
from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = [
    "ToolArgs", "SearchKnowledgePointsArgs", "SearchChunksArgs", "GetMasteryArgs",
    "GetMistakesArgs", "GetReviewDueArgs",
]


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SearchKnowledgePointsArgs(ToolArgs):
    query: str = Field(min_length=1, max_length=200)
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    limit: int = Field(default=5, ge=1, le=5)


class SearchChunksArgs(ToolArgs):
    query: str = Field(min_length=1, max_length=200)
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    knowledge_point_id: str | None = Field(default=None, min_length=1, max_length=64)
    document_id: str | None = Field(default=None, min_length=1, max_length=64)
    limit: int = Field(default=4, ge=1, le=8)


class GetMasteryArgs(ToolArgs):
    point_id: str = Field(min_length=1, max_length=64)


class GetMistakesArgs(ToolArgs):
    point_id: str | None = Field(default=None, min_length=1, max_length=64)
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    limit: int = Field(default=3, ge=1, le=10)

    @model_validator(mode="after")
    def _exactly_one_scope(self):
        if (self.point_id is None) == (self.subject_id is None):
            raise ValueError("point_id 与 subject_id 必须二选一")
        return self


class GetReviewDueArgs(ToolArgs):
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    limit: int = Field(default=5, ge=1, le=10)
