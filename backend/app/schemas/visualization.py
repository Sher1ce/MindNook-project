"""教域：F2 v1 的封闭附件契约；不接受可执行配置。"""
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator


class VizBaseV1(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    schema_version: StrictInt
    fallback_md: str = Field(min_length=1, max_length=1000)
    after_paragraph: StrictInt = Field(default=None, ge=1)
    knowledge_point_id: str = Field(default=None, min_length=1, max_length=128)

    @field_validator("schema_version")
    @classmethod
    def version_one(cls, value):
        if value != 1:
            raise ValueError("unsupported visualization version")
        return value

    @field_validator("fallback_md", mode="before")
    @classmethod
    def safe_text(cls, value):
        if not isinstance(value, str):
            raise ValueError("expected fallback text")
        value = value.strip()
        # Assets contain only text / restricted math, never resources or raw HTML.
        if not value or any(token in value for token in ("<", ">", "[", "]", "http:", "https:", "!", "\\href", "\\url", "\\include")):
            raise ValueError("unsafe fallback")
        return value

    @field_validator("knowledge_point_id")
    @classmethod
    def nonempty_knowledge_id(cls, value):
        if not value.strip():
            raise ValueError("empty knowledge point id")
        return value


class BinomialParamsV1(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    n: StrictInt = Field(ge=0, le=12)
    a: float
    b: float

    @field_validator("a", "b", mode="before")
    @classmethod
    def finite_number(cls, value):
        if type(value) not in (int, float) or not -3 <= value <= 3 or not math.isfinite(value):
            raise ValueError("expected finite JSON number in [-3,3]")
        return value


class BinomialVizV1(VizBaseV1):
    kind: Literal["binomial"]
    params: BinomialParamsV1


VisualizationSpecV1 = BinomialVizV1


class VizNoticeV1(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    code: Literal["unavailable"] = "unavailable"
    fallback_md: str = Field(min_length=1, max_length=1000)


class VizTeachExtensionV1(BaseModel):
    visualizations: list[VisualizationSpecV1] = Field(default_factory=list)
    visualization_notices: list[VizNoticeV1] = Field(default_factory=list)
    teaching_ref: str | None = Field(default=None, pattern=r"^sha256:[a-f0-9]{64}$")

    @model_validator(mode="after")
    def attachment_budget(self):
        if len(self.visualizations) + len(self.visualization_notices) > 2:
            raise ValueError("attachment count exceeds two")
        return self
