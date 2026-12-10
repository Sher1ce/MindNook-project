"""Public contract for the calculus transfer pilot."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .quiz import Option

SlopeKind = Literal["slope_sign", "slope_value"]


class SlopeTransferIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: SlopeKind


class SlopeTransferAttempt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transfer_token: str = Field(min_length=1, max_length=36)
    answer: str = Field(min_length=1, max_length=200)
    used_hint: bool = False
    used_answer: bool = False
    self_reported_guess: Literal["guess"] | bool | None = None


class SlopePrompt(BaseModel):
    stem: str
    options: list[Option]


class SlopeBoard(BaseModel):
    id: Literal["calculus_tangent"]
    function: Literal["square"]
    initial_x: int
    min_x: Literal[-2] = -2
    max_x: Literal[2] = 2
    step: Literal[0.05] = 0.05


class SlopeTransferOut(BaseModel):
    transfer_token: str
    kind: SlopeKind
    prediction: SlopePrompt
    board: SlopeBoard
    question: SlopePrompt
    evidence_eligible: bool


class SlopeTransferResult(BaseModel):
    correct: bool
    evidence_recorded: bool
    source_document_id: str | None = None
    source_locator: str | None = None
