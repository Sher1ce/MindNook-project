"""AI 助手工具请求契约（shared，裁决 §4.3–4.7）。

只读工具的参数 schema：每级 additionalProperties=false，
ID 1–64、Query 1–200、limit 按工具上限。响应是 ToolResult 字典，
由 `services/agent/ai_contract.py` 构造，不在本模块声明为模型。

`get_mistakes` 的 point_id / subject_id 严格 oneOf 互斥（裁决 §4.6）。
"""
from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = [
    "ToolArgs", "SearchKnowledgePointsArgs", "SearchChunksArgs", "GetMasteryArgs",
    "GetMistakesArgs", "GetReviewDueArgs", "GetLearningPathArgs", "QueryLearnerMemoryArgs",
]


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SearchKnowledgePointsArgs(StrictArgs):
    query: str = Field(min_length=1, max_length=200)
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    limit: int = Field(default=5, ge=1, le=5)


class SearchChunksArgs(StrictArgs):
    query: str = Field(min_length=1, max_length=200)
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    knowledge_point_id: str | None = Field(default=None, min_length=1, max_length=64)
    document_id: str | None = Field(default=None, min_length=1, max_length=64)
    limit: int = Field(default=4, ge=1, le=8)


class GetMasteryArgs(StrictArgs):
    point_id: str = Field(min_length=1, max_length=64)


class GetMistakesArgs(StrictArgs):
    point_id: str | None = Field(default=None, min_length=1, max_length=64)
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    limit: int = Field(default=3, ge=1, le=10)

    @model_validator(mode="after")
    def _exactly_one_scope(self):
        if (self.point_id is None) == (self.subject_id is None):
            raise ValueError("point_id 与 subject_id 必须二选一")
        return self


class GetReviewDueArgs(StrictArgs):
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    limit: int = Field(default=5, ge=1, le=10)


class GetLearningPathArgs(StrictArgs):
    point_id: str | None = Field(default=None, min_length=1, max_length=64)
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    include_mastered: bool = False
    limit: int = Field(default=5, ge=1, le=10)
    max_depth: int = Field(default=10, ge=1, le=30)

    @model_validator(mode="after")
    def _exclusive_scope(self):
        if self.point_id is not None and self.subject_id is not None:
            raise ValueError("point_id 和 subject_id 不能同时指定")
        return self


class QueryLearnerMemoryArgs(StrictArgs):
    tier: str | None = Field(default=None, pattern="^(core|subject|chapter|event)$")
    event_kind: str | None = Field(
        default=None, pattern="^(questioning|training|practice|self_eval)$"
    )
    subject_id: str | None = Field(default=None, min_length=1, max_length=64)
    chapter_id: str | None = Field(default=None, min_length=1, max_length=64)
    query: str | None = Field(default=None, min_length=1, max_length=200)
    include_resolved: bool = False
    limit: int = Field(default=6, ge=1, le=10)


ToolArgs = (
    SearchKnowledgePointsArgs | SearchChunksArgs | GetMasteryArgs
    | GetMistakesArgs | GetReviewDueArgs | GetLearningPathArgs
    | QueryLearnerMemoryArgs
)
