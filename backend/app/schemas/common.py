"""跨域共享 schema：输出基类、时间戳、通用字面量与系统健康/统计响应。"""

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, field_validator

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
    "LLMConfigIn",
    "LLMConfigOut",
    "UserLLMConfigIn",
    "UserLLMConfigOut",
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
    db: Literal["ok"] = "ok"
    version: str = "v3.9"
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


class LLMConfigOut(Output):
    can_edit: bool = True
    allow_shared_llm_fallback: bool = True
    configured: bool
    api_key_masked: str
    base_url: str
    model: str
    fast_model: str = ""
    vision_enabled: bool
    vision_model: str
    tavily_configured: bool
    tavily_key_masked: str
    data_dir: str


class LLMConfigIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: str | None = Field(default=None, max_length=300)
    clear_api_key: bool = False
    base_url: str = Field(default="https://api.deepseek.com", min_length=1, max_length=300)
    model: str = Field(default="deepseek-chat", min_length=1, max_length=120)
    fast_model: str = Field(default="", max_length=120)
    vision_enabled: bool = False
    tavily_api_key: str | None = Field(default=None, max_length=300)
    clear_tavily_key: bool = False
    allow_shared_llm_fallback: bool = True

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        cleaned = value.strip()
        if any(ch in cleaned for ch in ("\r", "\n")) or not cleaned.startswith(("http://", "https://")):
            raise ValueError("接口地址必须以 http:// 或 https:// 开头")
        return cleaned

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or any(ch in cleaned for ch in ("\r", "\n")):
            raise ValueError("模型名称不能为空")
        return cleaned

    @field_validator("fast_model")
    @classmethod
    def validate_fast_model(cls, value: str) -> str:
        cleaned = value.strip()
        if any(ch in cleaned for ch in ("\r", "\n")):
            raise ValueError("轻量快模型名称不能包含换行符")
        return cleaned

    @field_validator("api_key", "tavily_api_key")
    @classmethod
    def validate_optional_secret(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if any(ch in cleaned for ch in ("\r", "\n")):
            raise ValueError("密钥不能包含换行符")
        return cleaned


class UserLLMConfigIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: str | None = Field(default=None, max_length=300)
    clear_api_key: bool = False
    base_url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=120)
    fast_model: str | None = Field(default=None, max_length=120)
    vision_model: str | None = Field(default=None, max_length=120)
    vision_enabled: bool | None = None
    tavily_api_key: str | None = Field(default=None, max_length=300)
    clear_tavily_key: bool = False

    @field_validator("api_key", "tavily_api_key", "base_url", "model", "fast_model", "vision_model")
    @classmethod
    def validate_optional_value(cls, value: str | None) -> str | None:
        return LLMConfigIn.validate_optional_secret(value)


class UserLLMConfigOut(Output):
    effective_source: Literal["personal", "shared", "none"]
    tavily_effective_source: Literal["personal", "shared", "none"]
    allow_shared_llm_fallback: bool = True
    configured: bool
    api_key_masked: str
    base_url: str
    model: str
    fast_model: str
    vision_enabled: bool
    vision_model: str
    tavily_configured: bool
    tavily_key_masked: str
