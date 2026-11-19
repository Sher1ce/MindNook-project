"""跨域共享 schema：输出基类、时间戳、通用字面量与系统健康/统计响应。"""

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

__all__ = [
    "Timestamp",
    "QuestionType",
    "Nonempty",
    "Output",
    "OK",
    "LLMHealth",
    "SearchHealth",
    "EmbeddingHealth",
    "HealthOut",
    "StatsOut",
]

Timestamp = Annotated[
    datetime,
    PlainSerializer(
        lambda value: value.replace(tzinfo=timezone.utc).isoformat()
        if value.tzinfo is None else value.isoformat(),
        return_type=str,
    ),
]


QuestionType = Literal["single_choice", "true_false", "short_answer", "calculation"]


Nonempty = Annotated[str, Field(min_length=1)]


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class OK(Output):
    ok: bool = True


class LLMHealth(Output):
    configured: bool
    model: str


class SearchHealth(Output):
    tavily_configured: bool


class EmbeddingHealth(Output):
    mode: Literal["hybrid", "fts5"]
    model: str


class HealthOut(Output):
    status: Literal["ok"] = "ok"
    version: str = "Beta 1.23"
    llm: LLMHealth
    search: SearchHealth
    embeddings: EmbeddingHealth


class StatsOut(Output):
    subjects: int
    documents: int
    chunks: int
    quizzes: int
    review_due: int
    cards: int
