"""教域：服务端权威考试输入及题面白名单。"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .quiz import AnswerIn, Option


class ExamStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["normal", "strict"] = "normal"
    time_limit_seconds: int | None = Field(default=None, strict=True, gt=0, le=86400)
    timing_choice: Literal["suggested", "custom", "strict"] | None = None

    @model_validator(mode="after")
    def timing(self):
        if self.timing_choice == "suggested" and (self.time_limit_seconds is not None or self.mode == "strict"):
            raise ValueError("建议时长不能覆盖")
        if self.timing_choice == "custom" and (self.time_limit_seconds is None or self.mode == "strict"):
            raise ValueError("自定义需要秒数且不能为严格模式")
        if self.timing_choice == "strict":
            self.mode = "strict"
        if self.mode == "strict" and self.time_limit_seconds is None:
            raise ValueError("严格模式必须指定秒数")
        return self


class ExamDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: list[AnswerIn]
    draft_revision: int = Field(ge=0, strict=True)


class ExamSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: list[AnswerIn] | None = None
    draft_revision: int | None = Field(default=None, ge=0, strict=True)

    @model_validator(mode="after")
    def revision_required(self):
        if self.answers is not None and self.draft_revision is None:
            raise ValueError("提交最终答案需要草稿版本")
        return self


class ExamQuestion(BaseModel):
    id: str
    ordinal: int
    type: str
    stem: str
    options: list[Option]
