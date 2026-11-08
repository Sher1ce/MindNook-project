"""Validated inputs, evidence and persisted paper comparison snapshots."""
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .schemas import Timestamp

Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
FieldKey = Literal["research_question", "methods", "data", "metrics", "conclusions", "limitations"]


class CompareSource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analysis_id: Identifier | None = Field(
        default=None, validation_alias=AliasChoices("analysis_id", "paper_analysis_id"))
    document_id: Identifier | None = None
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)] | None = None

    @model_validator(mode="after")
    def one_source(self):
        if sum(value is not None for value in (self.analysis_id, self.document_id, self.url)) != 1:
            raise ValueError("每篇论文请提供一个 analysis_id、document_id 或 url")
        if self.url:
            try:
                parsed = urlsplit(self.url)
                if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
                    raise ValueError("invalid URL")
                parsed.port
            except ValueError as exc:
                raise ValueError("请输入有效的 HTTP 或 HTTPS 论文链接") from exc
        return self


class PaperCompareIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sources: list[CompareSource] | None = Field(default=None, min_length=2, max_length=5)
    paper_analysis_ids: list[Identifier] | None = Field(
        default=None, min_length=1, max_length=5,
        validation_alias=AliasChoices("paper_analysis_ids", "analysis_ids"))
    document_ids: list[Identifier] | None = Field(default=None, min_length=1, max_length=5)
    subject_id: Identifier | None = None
    title: Title | None = None
    save_as_note: bool = True

    @model_validator(mode="after")
    def resolve_sources(self):
        has_ids = self.paper_analysis_ids is not None or self.document_ids is not None
        if self.sources is not None and has_ids:
            raise ValueError("sources 与 ID 数组请择一提供")
        if self.sources is None:
            self.sources = [CompareSource(analysis_id=value) for value in self.paper_analysis_ids or []]
            self.sources += [CompareSource(document_id=value) for value in self.document_ids or []]
        if not 2 <= len(self.sources) <= 5:
            raise ValueError("请选择 2 至 5 篇不同论文")
        return self


class ComparisonNoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject_id: Identifier
    title: Title | None = None


class Evidence(BaseModel):
    ref_no: int = Field(ge=1, le=5)
    locator: Text
    quote: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]


class MetricContext(BaseModel):
    metric: Text
    dataset: Text
    split: Text
    task: Text
    unit: Text
    direction: Text
    setting: Text
    value: Annotated[str, StringConstraints(pattern=r"^[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?$")] | None = None


class CompareCell(BaseModel):
    ref_no: int = Field(ge=1, le=5)
    text: Text
    status: Literal["reported", "missing", "inferred"]
    comparability: Literal["comparable", "not_comparable", "unknown"] = "unknown"
    reason: Text | None = None
    evidence: list[Evidence] = Field(max_length=4)
    metric_context: MetricContext | None = None

    @model_validator(mode="after")
    def evidence_required(self):
        if self.status == "missing":
            if self.text != "原文未说明" or self.evidence:
                raise ValueError("缺失字段必须写原文未说明且不附证据")
        elif not self.evidence:
            raise ValueError("字段缺乏原文证据")
        return self


class ExtractedField(CompareCell):
    key: FieldKey


class ExtractedPaper(BaseModel):
    fields: list[ExtractedField] = Field(min_length=6, max_length=6)


class CompareRow(BaseModel):
    key: FieldKey
    label: str
    cells: list[CompareCell] = Field(min_length=2, max_length=5)


class CompareClaim(BaseModel):
    text: Text
    ref_nos: list[int] = Field(min_length=1, max_length=5)
    evidence: list[Evidence] = Field(min_length=1, max_length=10)
    kind: Literal["reported", "inferred"]
    verification: Literal["pending", "verified"] = "pending"


class CompareReview(BaseModel):
    differences: list[CompareClaim] = Field(max_length=8)
    consensus: list[CompareClaim] = Field(max_length=8)
    applicability: list[CompareClaim] = Field(max_length=8)


class PaperRef(BaseModel):
    ref_no: int
    analysis_id: str
    document_id: str | None
    title: str
    source_url: str
    source_available: bool
    warnings: list[str]
    analysis_snapshot: dict
    stale: bool = False
    evidence_status: Literal["valid", "stale", "unavailable", "unverified"] = "unverified"


class CompareOut(BaseModel):
    id: str
    title: str
    subject_id: str | None
    created_at: Timestamp
    papers: list[PaperRef] = Field(min_length=2, max_length=5)
    rows: list[CompareRow] = Field(min_length=6, max_length=6)
    review: CompareReview
    review_md: str
    warnings: list[str]
    note_document_id: str | None


class ComparisonList(BaseModel):
    items: list[CompareOut]
    total: int


class ComparisonNoteOut(BaseModel):
    comparison_id: str
    note_document_id: str
    subject_id: str | None
    stale: bool = False
    warnings: list[str] = Field(default_factory=list)
