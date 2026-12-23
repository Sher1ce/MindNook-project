"""资料域与聊天域 schema：文档、归档、会话、联网检索、学科与文档摘要。"""

from typing import Annotated, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator

from .common import Nonempty, Output, Timestamp
from .knowledge import KnowledgePointOut

__all__ = [
    "DocumentOut",
    "DocumentUploadInspectionOut",
    "DocumentSplitUploadOut",
    "DocumentDetail",
    "DocumentMergeIn",
    "DocumentMergeOut",
    "DuplicateCandidatesOut",
    "DuplicateGroupOut",
    "DocumentAssistantAnalyzeOut",
    "DocumentAssistantApplyIn",
    "DocumentAssistantApplyOut",
    "AutoOrganizePreviewIn",
    "AutoOrganizeDocSuggestion",
    "AutoOrganizePreviewOut",
    "AutoOrganizeApplyItem",
    "AutoOrganizeApplyIn",
    "AutoOrganizeApplyOut",
    "ArchiveIn",
    "ArchiveJobOut",
    "ArchiveJobPage",
    "TextIn",
    "URLIn",
    "ArxivIn",
    "DocumentPatch",
    "SessionIn",
    "TitleIn",
    "SessionOut",
    "Citation",
    "ContextString",
    "ChatContext",
    "MessageIn",
    "StreamMessageIn",
    "ResearchIngestIn",
    "ResearchIngestOut",
    "WebCitation",
    "WebSearchStatus",
    "MessageOut",
    "ChatOut",
    "SearchIn",
    "WebResult",
    "WebOut",
    "ArxivResult",
    "ArxivOut",
    "SubjectIn",
    "SubjectPatch",
    "SubjectOut",
    "DocumentSummaryOut",
    "SummarizeOut",
]

class DocumentOut(Output):
    ocr_status: str = "unknown"
    total_pages: int = 0
    indexed_pages: int = 0
    pending_pages: list[int] = Field(default_factory=list)
    doc_role: str | None = None
    superseded_by: str | None = None
    folded_count: int = 0
    chapter_id: str | None = None
    chapter_name: str | None = None
    classification: dict | None = None
    stale: bool = False
    warnings: list[str] = Field(default_factory=list)
    id: str
    subject_id: str | None
    subject_name: str | None
    title: str
    filename: str | None
    source_type: Literal["pdf", "docx", "pptx", "md", "txt", "html", "url", "text", "arxiv", "image", "archive", "pack"]
    raw_available: bool = False
    source_url: str | None
    tags: list[str]
    status: Literal["processing", "ready", "failed"]
    summary_status: Literal["none", "ready", "failed"] = "none"
    chunk_count: int
    char_count: int
    error: str | None
    created_at: Timestamp


class DocumentUploadInspectionOut(Output):
    filename: str
    size_bytes: int
    page_count: int | None
    large_warning: bool
    needs_split: bool
    exceeds_single_limit: bool
    recommended_parts: int
    estimated_minutes: int
    warning: str | None


class DocumentSplitUploadOut(Output):
    parts: list[DocumentOut]
    total_pages: int
    split_count: int


class DocumentDetail(DocumentOut):
    preview: str
    # 清洗层（决策 §19）：老数据没有 content_clean 时 has_clean=False、clean_stats=None。
    has_clean: bool = False
    clean_stats: dict | None = None


DocumentRole = Annotated[str, Field(min_length=1, max_length=24, pattern=r"^[a-z][a-z0-9_-]*$")]
DocumentTitle = Annotated[str, Field(min_length=1, max_length=300)]
DocumentId = Annotated[str, Field(min_length=1, max_length=36)]


class DocumentMergeIn(BaseModel):
    primary_id: DocumentId
    duplicate_ids: list[DocumentId] = Field(min_length=1, max_length=500)
    new_title: DocumentTitle | None = None


class DocumentMergeOut(Output):
    primary: DocumentOut
    duplicate_ids: list[str]


class DuplicatePair(Output):
    left_id: str
    right_id: str
    exact_match: bool
    jaccard_similarity: float
    sequence_similarity: float
    left_coverage: float
    right_coverage: float
    recommended_primary_id: str


class DuplicateCluster(Output):
    document_ids: list[str]
    recommended_primary_id: str


DuplicateGroupOut = DuplicateCluster


class DuplicateCandidatesOut(Output):
    pairs: list[DuplicatePair]
    clusters: list[DuplicateCluster]


class ErrataPatch(BaseModel):
    locator: str = Field(min_length=1, max_length=250)
    original: str = Field(min_length=1, max_length=900)
    correction: str = Field(max_length=900)


class ErrataFinding(ErrataPatch):
    reason: str = Field(min_length=1, max_length=500)


class DocumentAssistantDraft(BaseModel):
    suggested_title: DocumentTitle | None
    suggested_role: DocumentRole | None
    errata_findings: list[ErrataFinding] = Field(max_length=50)
    layout_summary: str = Field(max_length=1500)


class DocumentAssistantAnalyzeOut(DocumentAssistantDraft):
    base_hash: str
    degraded: bool


class DocumentAssistantApplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    title: DocumentTitle | None = None
    doc_role: DocumentRole | None = None
    errata_patches: list[ErrataPatch] = Field(default_factory=list, max_length=50)


class DocumentAssistantApplyOut(Output):
    document: DocumentOut
    version_id: str | None
    base_hash: str


class AutoOrganizePreviewIn(BaseModel):
    subject_id: str | None = None
    max_analyze: int = Field(default=6, ge=1, le=20)


class AutoOrganizeDocSuggestion(Output):
    document_id: str
    current_title: str
    suggested_title: DocumentTitle | None
    suggested_role: DocumentRole | None
    base_hash: str
    errata: list[ErrataFinding]
    warnings: list[str]
    degraded: bool


class AutoOrganizePreviewOut(Output):
    duplicate_groups: list[DuplicateGroupOut]
    doc_suggestions: list[AutoOrganizeDocSuggestion]
    total_candidates: int


class AutoOrganizeApplyItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: DocumentId
    base_hash: str = Field(pattern=r"^[0-9a-f]{64}(\.[0-9a-f]{64})?$",
                           description="原样传回预览的 base_hash；勘正索引从 0 开始。")
    suggested_title: DocumentTitle | None = None
    apply_title: bool = True
    errata_indices: list[Annotated[int, Field(ge=0, lt=50)]] = Field(default_factory=list, max_length=50)


class AutoOrganizeApplyIn(BaseModel):
    merge_groups: list[DocumentMergeIn] = Field(default_factory=list)
    doc_fixes: list[AutoOrganizeApplyItem] = Field(default_factory=list)


class AutoOrganizeApplyOut(Output):
    merged_groups: int
    folded_documents: int
    fixed_documents: int
    applied_errata_count: int
    skipped: list[str] = Field(default_factory=list)


class ArchiveIn(BaseModel):
    max_batches: int = Field(default=40, ge=1, le=120)
    incremental: bool = Field(default=True, strict=True)


class ArchiveJobOut(Output):
    id: str
    subject_id: str
    subject_name: str
    status: Literal["queued", "running", "ready", "failed"]
    progress: int
    stage: str
    doc_count: int
    chunk_count: int
    error: str | None
    document_id: str | None
    elapsed_ms: int
    created_at: Timestamp
    updated_at: Timestamp
    incremental: bool = True
    mode: Literal["incremental", "full", "noop"] | None = None
    base_job_id: str | None = None
    archive_version_id: str | None = None
    changed: int | None = None
    unchanged: int | None = None
    removed: int | None = None
    fallback_reason: str | None = None
    stale: bool = False
    warnings: list[str] = Field(default_factory=list)


class ArchiveJobPage(Output):
    items: list[ArchiveJobOut]
    total: int


class TextIn(BaseModel):
    chapter_id: str | None = None
    auto_classify: bool | None = None
    subject_id: str | None = None
    title: Nonempty
    text: Nonempty
    tags: list[str] = Field(default_factory=list)
    source_url: str | None = None


class URLIn(BaseModel):
    chapter_id: str | None = None
    auto_classify: bool = False
    subject_id: str | None = None
    url: Nonempty
    tags: list[str] = Field(default_factory=list)


class ArxivIn(BaseModel):
    chapter_id: str | None = None
    auto_classify: bool = False
    subject_id: str | None = None
    pdf_url: Nonempty
    title: Nonempty | None = None


class DocumentPatch(BaseModel):
    chapter_id: str | None = None
    subject_id: str | None = None
    title: Nonempty | None = None
    tags: list[str] | None = None


ScopeMode = Literal["off", "pinned", "auto", "library", "selected"]


class SessionIn(BaseModel):
    subject_id: str | None = None
    scope_mode: ScopeMode = "auto"
    title: Nonempty | None = None
    document_ids: list[str] = Field(default_factory=list)


class TitleIn(BaseModel):
    title: Nonempty


class SessionOut(Output):
    id: str
    title: str
    document_ids: list[str]
    created_at: Timestamp
    updated_at: Timestamp
    message_count: int
    scope_mode: str = "auto"
    excluded_ids: list[str] = Field(default_factory=list)
    subject_id: str | None = None
    archived_at: Timestamp | None = None
    archived: bool = False


class SessionBatch(BaseModel):
    session_ids: list[str | int] = Field(max_length=1000)
    action: Literal["delete", "archive", "restore"]


class ScopePatch(BaseModel):
    scope_mode: ScopeMode = "auto"
    document_ids: list[str | int] = Field(default_factory=list)
    excluded_ids: list[str | int] = Field(default_factory=list)
    subject_id: str | int | None = None


class Citation(Output):
    chunk_id: str | None = None
    page: int | None = None
    index: int
    document_id: str
    document_title: str
    locator: str | None
    quote: str = Field(max_length=200)


ContextString = Annotated[str, Field(strict=True, max_length=64)]


class ChatContext(BaseModel):
    """客户端只提供页面与记录引用，不接受上下文正文。"""

    model_config = ConfigDict(extra="forbid")

    page: Literal[
        "library", "subjects", "knowledge", "courses", "lesson", "english", "cram",
        "chat", "quiz", "ocr", "review", "cards", "today", "papers",
    ] | None = None
    subject_id: ContextString | None = None
    knowledge_point_id: ContextString | None = None
    question_id: ContextString | None = None
    course_id: ContextString | None = None
    lesson_id: ContextString | None = None

    @model_validator(mode="before")
    @classmethod
    def reject_null_fields(cls, value):
        if isinstance(value, dict) and any(item is None for item in value.values()):
            raise ValueError("上下文字段必须为字符串")
        return value


ResponseStyle = Literal["auto", "concise", "detailed", "visual"]


class ChatOptions(BaseModel):
    exclude_document_ids: list[str | int] = Field(default_factory=list, max_length=200)
    skill: Literal["draw", "quiz", "summary", "course", "wrong_review", "web_search"] | None = None
    skill_args: dict | None = None
    thinking_depth: Literal["auto", "off", "high", "max"] = "auto"

    @model_validator(mode="after")
    def apply_skill(self):
        if len(self.content.encode("utf-8")) > 58 * 1024:
            raise ValueError("输入超出本轮上下文预算，请分段发送")
        if self.skill == "draw":
            self.response_style = "visual"
        if self.skill == "web_search" and "web_search" not in self.model_fields_set:
            self.web_search = "fallback"
        return self


class MessageIn(ChatOptions):
    client_turn_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    content: Nonempty
    document_ids: list[str] = Field(default_factory=list)
    web_search: Literal["off", "fallback"] = "off"
    mode: Literal["auto", "material", "tutor"] = "auto"
    context: ChatContext | None = None
    response_style: ResponseStyle = "auto"


class StreamMessageIn(ChatOptions):
    client_turn_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    """研究助理流式请求；默认 auto，显式 off 时绝不联网。"""

    content: Nonempty
    document_ids: list[str] = Field(default_factory=list)
    web_search: Literal["auto", "off", "fallback"] = "off"
    mode: Literal["auto", "material", "tutor"] = "auto"
    context: ChatContext | None = None
    response_style: ResponseStyle = "auto"


class ResearchIngestIn(BaseModel):
    url: Nonempty
    subject_id: str | None = None
    tags: list[str] = Field(default_factory=list)


class ResearchIngestOut(DocumentOut):
    already_exists: bool = False
    needs_confirmation: bool = False
    candidates: dict | None = None


class WebCitation(Output):
    index: int = Field(ge=1)
    title: str = Field(max_length=200)
    url: str
    domain: str
    fetched_at: Timestamp


class WebSearchStatus(Output):
    web_search_used: bool = False
    web_search_local_coverage: float = Field(default=0.0, ge=0, le=1)
    web_search_query: str | None = None
    web_search_skipped_reason: Literal[
        "off", "no_config", "hit_local", "timeout", "error",
        "no_results", "fetch_failed", "budget_exceeded", "scope_empty",
    ] | None = "off"


class MathVerificationReceipt(Output):
    input: str
    operation: Literal["diff", "equals", "solve", "simplify"]
    engine: Literal["SymPy"]
    exact_result: str | bool
    variable: str


class ChatToolTrace(Output):
    tool: str
    status: str
    duration_ms: float
    truncated: bool = False
    reason_code: str | None = None
    verification_status: Literal["verified", "unknown", "timeout", "skipped"] | None = None
    verify_first: bool = False
    receipt: MathVerificationReceipt | None = None


class MessageOut(WebSearchStatus):
    micro_lesson_proposal: dict | None = None
    steps_total: int | None = None
    steps_completed: int | None = None
    run_id: str | None = None
    run_status: str | None = None
    confirmation_status: str | None = None
    confirmation_required: dict | None = None
    verification: dict | None = None
    client_turn_id: str | None = None
    saved_targets: list[Literal["note", "knowledge_point"]] = Field(default_factory=list)
    id: str
    session_id: str
    role: Literal["user", "assistant", "system"]
    content: str
    images: list[str] = Field(default_factory=list, validation_alias=AliasChoices("images", "images_json"))
    citations: list[Citation]
    web_citations: list[WebCitation] = Field(default_factory=list)
    agent_actions_json: dict | None = None
    agent_drills_json: list | None = None
    retrieval_snapshot: dict | None = None
    tool_trace: list[ChatToolTrace] = Field(default_factory=list)
    created_at: Timestamp

    @field_validator("images", mode="before")
    @classmethod
    def empty_images(cls, value):
        return [] if value is None else value


class ChatOut(WebSearchStatus):
    micro_lesson_proposal: dict | None = None
    retrieval_snapshot: dict | None = None
    confirmation_required: dict | None = None
    user_message: MessageOut
    assistant_message: MessageOut
    mode_used: Literal["material", "tutor"]
    wisdom: dict | None = None


class SearchIn(BaseModel):
    query: Nonempty
    max_results: int = Field(default=5, ge=1, le=20)


class WebResult(Output):
    title: str
    url: str
    snippet: str
    score: float


class WebOut(Output):
    results: list[WebResult]


class ArxivResult(Output):
    title: str
    authors: list[str]
    summary: str
    pdf_url: str
    abs_url: str
    published: str


class ArxivOut(Output):
    results: list[ArxivResult]


class SubjectIn(BaseModel):
    notebook_mode: Literal["study", "project"] = "study"
    name: str = Field(max_length=100)
    description: str | None = None
    color: str = Field(default="#6366f1", pattern=r"^#[0-9a-fA-F]{6}$")
    icon: str = Field(default="📘", min_length=1, max_length=8)


class SubjectPatch(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    description: str | None = None
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    icon: str | None = Field(default=None, min_length=1, max_length=8)


class SubjectOut(Output):
    id: str
    name: str
    description: str | None
    color: str
    icon: str
    document_count: int
    archive_count: int = 0
    chunk_count: int
    created_at: Timestamp


class DocumentSummaryOut(Output):
    summary: str | None
    status: Literal["none", "ready", "failed"]
    knowledge_points: list[KnowledgePointOut]
    stale: bool = False
    warnings: list[str] = Field(default_factory=list)


class SummarizeOut(Output):
    document_id: str
    summary: str
    knowledge_points: list[KnowledgePointOut]
    elapsed_ms: int
