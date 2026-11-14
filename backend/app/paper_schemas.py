from typing import Annotated, Literal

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


class GuideBlock(BaseModel):
    """导读讲解段落；math 块承载原文公式的 LaTeX。"""
    kind: Literal["text", "math"] = "text"
    text: Text


class GuideRef(BaseModel):
    """逐字引文：quote 必须是 analysis 对应字段的真实连续子串；找不到可用原文时
    quote 为空串并置 missing=True（降级专用），不捏造来源。"""
    quote: str = Field(default="", max_length=12000)
    locator: Text
    missing: bool = False


class GuideAnchors(BaseModel):
    """服务端判分锚点，永不返回给用户。"""
    correct_reasoning: Text
    conclusion_only: Text
    misconception: Text

    @model_validator(mode="after")
    def distinct(self):
        if len({value.strip() for value in self.model_dump().values()}) != 3:
            raise ValueError("anchors 必须互不相同")
        return self


class GuideCheckpoint(BaseModel):
    question: Text
    answer: Text
    explanation: Text
    anchors: GuideAnchors


class GuideStageContent(BaseModel):
    title: str = Field(default="", max_length=100)
    goal: Text
    content_blocks: list[GuideBlock] = Field(min_length=1, max_length=16)
    analogy: Text
    checkpoint: GuideCheckpoint
    source_refs: list[GuideRef] = Field(min_length=1, max_length=8)


class GuideContent(BaseModel):
    stages: list[GuideStageContent] = Field(min_length=4, max_length=4)


class GuideCheckpointOut(BaseModel):
    """公开形态：答案/解析只在显式“查看解析”后出现，anchors 永不出现。"""
    question: Text
    answered: bool = False
    revealed: bool = False
    attempts: int = 0
    answer: str | None = None
    explanation: str | None = None
    misconception: str | None = None


class GuideStageOut(BaseModel):
    stage: int
    title: str
    locked: bool = False
    goal: str | None = None
    content_blocks: list[GuideBlock] | None = None
    analogy: str | None = None
    checkpoint: GuideCheckpointOut | None = None
    source_refs: list[GuideRef] | None = None
    passed: bool = False


class GuideOut(BaseModel):
    id: str
    analysis_id: str
    title: str
    degraded: bool
    current_stage: int
    completed: bool
    created_at: Timestamp
    stages: list[GuideStageOut]


class GuideAnswerIn(BaseModel):
    answer: Text


class GuideAnswerOut(BaseModel):
    """判分响应（N03）：只含判定与不泄漏锚点的反馈，不含答案/解析。"""
    stage: int
    verdict: str
    passed: bool
    feedback: str = Field(default="", max_length=1000)
    misconception: str = Field(default="", max_length=1000)
    suggestion: str = ""
    current_stage: int
    completed: bool


class GuideRevealOut(BaseModel):
    """显式查看解析（N03）：判分不自动揭示答案，显式请求才返回。"""
    stage: int
    answer: Text
    explanation: Text
