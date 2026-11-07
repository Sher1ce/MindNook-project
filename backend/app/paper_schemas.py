from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, model_validator

from .schemas import GeneratedQuestion, QuizOut, Timestamp

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12000)]


class PaperAnalyzeIn(BaseModel):
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)] | None = None
    document_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = None

    @model_validator(mode="after")
    def one_source(self):
        if bool(self.url) == bool(self.document_id):
            raise ValueError("请提供 url 或 document_id 中的一个")
        return self


class PaperTerm(BaseModel):
    term: Text
    explanation: Text


class PaperFormula(BaseModel):
    formula: Text
    explanation: Text
    variables: Text


class PaperContent(BaseModel):
    research_question: Text
    methods: Text
    data_and_experiments: Text
    main_findings: list[Text] = Field(min_length=1, max_length=20)
    limitations: list[Text] = Field(min_length=1, max_length=20)
    reproducibility: list[Text] = Field(min_length=1, max_length=20)
    glossary: list[PaperTerm] = Field(max_length=30)
    key_formulas: list[PaperFormula] = Field(max_length=20)


class PaperAnalysisOut(BaseModel):
    id: str
    document_id: str | None
    title: str
    source_url: str
    subject_id: str | None
    analysis: PaperContent
    warnings: list[str]
    quiz_id: str | None
    created_at: Timestamp


class PaperQuestionsIn(BaseModel):
    count: int = Field(default=4, ge=3, le=5)
    save_as_quiz: bool = False


class PaperQuestionsOut(BaseModel):
    questions: list[GeneratedQuestion]
    quiz: QuizOut | None = None
