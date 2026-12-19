"""题与测验 schema：题目、组卷、作答、判分、作答记录、变式与记忆卡生成。"""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from .common import Nonempty, Output, QuestionType, Timestamp

__all__ = [
    "Option",
    "KnowledgePointRef",
    "QuestionOut",
    "GeneratedQuestion",
    "QuizIn",
    "QuizOut",
    "QuizSummary",
    "EvidenceContext",
    "AnswerIn",
    "SubmitIn",
    "AnswerCorrectionIn",
    "AnswerReference",
    "GradeResult",
    "LessonGuidance",
    "SubmitOut",
    "QuizAttemptOut",
    "VariantOut",
    "CardsIn",
    "GeneratedCard",
    "CardOut",
]

class Option(BaseModel):
    key: Nonempty
    text: Nonempty


class KnowledgePointRef(Output):
    id: str
    name: str


class QuestionOut(Output):
    difficulty: Literal["easy", "medium", "hard"] | None = None
    chapter_id: str | None = None
    chapter_name: str | None = None
    id: str
    ordinal: int
    type: QuestionType
    stem: str
    options: list[Option]
    source_document_id: str | None
    source_quote: str | None
    # kp_analysis is internal grading context; it stays in the DB column only.
    knowledge_points: list[KnowledgePointRef] = Field(default_factory=list)


class GeneratedQuestion(BaseModel):
    type: QuestionType
    stem: Nonempty
    options: list[Option] = Field(default_factory=list)
    answer: Nonempty
    explanation: str
    source_document_id: Nonempty
    source_quote: Nonempty

    @model_validator(mode="after")
    def valid_choice(self):
        if self.type == "single_choice":
            keys = [option.key.strip().casefold() for option in self.options]
            if len(keys) < 2 or len(keys) != len(set(keys)):
                raise ValueError("选择题必须包含至少两个不同选项")
            if self.answer.strip().casefold() not in keys:
                raise ValueError("选择题答案必须对应选项")
        return self


class QuizIn(BaseModel):
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)
    document_ids: list[str] = Field(default_factory=list)
    count: int = Field(default=10, ge=1, le=50)
    types: list[QuestionType] = Field(
        default_factory=lambda: ["single_choice", "short_answer"], min_length=1
    )
    difficulty: Literal["easy", "medium", "hard"] = "medium"


class QuizOut(Output):
    id: str
    title: str
    created_at: Timestamp
    questions: list[QuestionOut]
    last_attempt: "QuizAttemptOut | None" = None


class QuizSummary(Output):
    id: str
    title: str
    created_at: Timestamp
    question_count: int
    last_score: float | None


class EvidenceContext(BaseModel):
    used_hint: bool = False
    used_answer: bool = False
    duration_ms: int | None = Field(default=None, ge=0)
    difficulty: Literal["easy", "medium", "hard"] | None = None
    confidence_level: Literal["solid", "eliminated", "guessed"] | None = None
    self_note: str | None = Field(default=None, max_length=2000)


class AnswerIn(EvidenceContext):
    question_id: str
    answer: str


class QuizPlanContext(BaseModel):
    task_id: str = Field(min_length=1)
    task_token: str = Field(min_length=1)


class QuizActionRef(Output):
    kind: str
    id: str
    question_key: str | None = None


class SubmitIn(BaseModel):
    answers: list[AnswerIn]
    allow_ai: bool = True
    source: Literal["quiz", "variant"] = "quiz"
    plan_context: QuizPlanContext | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)


class AnswerCorrectionIn(BaseModel):
    answer: Nonempty = Field(max_length=20000)
    reason: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def nonblank_answer(self):
        self.answer = self.answer.strip()
        if not self.answer:
            raise ValueError("纠正答案不能为空")
        return self


class AnswerReference(Output):
    reference_answer: str = ""
    answer_source: Literal["official", "ai", "none", "user", "builtin"] = "none"
    reference_citations: list[dict] = Field(default_factory=list)
    reference_steps: list[str] = Field(default_factory=list)
    reference_confidence: Literal["high", "medium", "low"] = "low"
    reference_warnings: list[str] = Field(default_factory=list)


class GradeResult(AnswerReference):
    question_id: str
    correct: bool
    your_answer: str
    my_answer: str
    score: float | None
    grading_status: Literal["graded", "pending"] = "graded"
    correct_answer: str
    explanation: str
    source_quote: str | None

    @model_validator(mode="before")
    @classmethod
    def legacy_reference(cls, value):
        if isinstance(value, dict) and "answer_source" not in value:
            return {**value, "reference_answer": value.get("correct_answer", ""),
                    "reference_warnings": ["历史记录未保存判分依据，需人工核对"]}
        return value


class LessonGuidance(Output):
    action: Literal["review_concept", "worked_example", "transfer_practice", "continue"]
    question_id: str


class SubmitOut(Output):
    auto_retest_scheduled: dict | None = None
    mastery_transition: dict | None = None
    quiz_id: str
    score: float
    correct_count: int
    total: int
    results: list[GradeResult]
    attempt_id: str | None = None
    graded_count: int = 0
    pending_count: int = 0
    attempt_ref: QuizActionRef | None = None
    attempt_refs: list[QuizActionRef] = Field(default_factory=list)
    lesson_guidance: LessonGuidance | None = None


class QuizAttemptOut(Output):
    id: str
    submitted_at: Timestamp
    quiz_id: str
    score: float
    correct_count: int | None
    total: int
    answers: dict[str, str]
    results: list[GradeResult]
    snapshot_available: bool
    lesson_guidance: LessonGuidance | None = None


class VariantOut(Output):
    id: str
    quiz_id: str
    original_question_id: str
    question: QuestionOut
    last_attempt: QuizAttemptOut | None = None


class CardsIn(BaseModel):
    document_ids: list[str] = Field(default_factory=list)
    count: int = Field(default=5, ge=1, le=50)


class GeneratedCard(BaseModel):
    front: Nonempty
    back: Nonempty
    tags: list[str] = Field(default_factory=list)
    source_document_id: Nonempty
    source_quote: Nonempty


class CardOut(Output):
    id: str
    front: str
    back: str
    tags: list[str]
    source_document_id: str | None
    source_quote: str | None
    created_at: Timestamp
