"""资域：分类与用户确认的迁移协议。"""
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .schemas import SubjectOut


class CategorizedSubjectOut(SubjectOut):
    category_id: str | None = None


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CategoryIn(StrictBody):
    name: str = Field(min_length=1, max_length=200)
    parent_id: str | None = None
    sort: int = Field(default=0, ge=-2147483648, le=2147483647)
    note: str | None = Field(default=None, max_length=10000)


class CategoryPatch(StrictBody):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    sort: int | None = Field(default=None, ge=-2147483648, le=2147483647)
    note: str | None = Field(default=None, max_length=10000)


class CategoryMove(StrictBody):
    parent_id: str | None = None
    sort: int | None = Field(default=None, ge=-2147483648, le=2147483647)


class CategoryAssign(StrictBody):
    subject_id: str | None = None
    subject_ids: list[str] = Field(default_factory=list, max_length=1000)
    category_id: str | None = None

    @model_validator(mode="after")
    def require_subject(self):
        if not self.subject_id and not self.subject_ids:
            raise ValueError("必须指定学科")
        return self


class ProposalNode(StrictBody):
    key: str = Field(min_length=1, max_length=100)
    parent_key: str | None = None
    name: str = Field(min_length=1, max_length=200)
    sort: int = Field(default=0, ge=-2147483648, le=2147483647)
    note: str | None = Field(default=None, max_length=10000)
    confidence: float = Field(default=1, ge=0, le=1)
    evidence: list[dict] = Field(default_factory=list, max_length=100)


class ProposalAssignment(StrictBody):
    subject_id: str
    category_key: str
    expected_category_id: str | None = None


class Proposal(StrictBody):
    version: int = Field(default=1, ge=1, le=1)
    revision: str | None = Field(default=None, max_length=100)
    nodes: list[ProposalNode] = Field(max_length=1000)
    assignments: list[ProposalAssignment] = Field(max_length=1000)


class MigrationApply(StrictBody):
    proposal: Proposal


class MigrationRollback(StrictBody):
    migration_id: str | None = None
