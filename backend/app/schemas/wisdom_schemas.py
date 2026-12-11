"""S1-A 智慧库严格 Pydantic v2 契约（extra='forbid'、受控枚举与微检验公开脱敏投影）。"""
from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from .common import Timestamp

__all__ = [
    "DocumentRole", "DocumentStage", "IntentSource", "ProfileStatus", "WisdomNodeStatus",
    "SubskillOperation", "SubskillLifecycleStatus", "SubskillMasteryStatus", "SkillAttribution",
    "AnchorKind", "MemoryKind", "MemoryUrgency", "ObservationOriginKind", "ObservationVerification",
    "GradingContractKind", "MicroCheckStatus", "MicroCheckOutcome", "PedagogicalAction",
    "WisdomJobKind", "WisdomJobStatus", "StrictModel", "StrictOutput",
    "DocumentProfileUpsertIn", "DocumentProfileOut", "WisdomNodeIn", "WisdomNodeOut",
    "WisdomNodeChapterLink", "WisdomNodePointLink", "ErrorSignatureItem", "MicroCheckOption",
    "PrivateGradingContract", "WisdomSubskillCandidateIn", "WisdomSubskillIn", "WisdomSubskillOut",
    "WisdomNodeSkillLink", "WisdomQuestionSkillLink", "WisdomProfileAnchorIn", "WisdomProfileAnchorOut",
    "WisdomObservationIn", "WisdomObservationOut", "WisdomMicroCheckIssueIn", "WisdomMicroCheckPublicOut",
    "WisdomMicroCheckSubmitIn", "WisdomMicroCheckResultOut", "WisdomMicroCheckHintOut",
    "WisdomMicroCheckSkipOut", "WisdomRoutePreviewOut", "WisdomPolicyLogIn", "WisdomPolicyLogOut",
    "WisdomJobIn", "WisdomJobOut", "to_public_micro_check",
    "WisdomLinkKind", "WisdomLinkStatus", "DiagnosisPhase", "DiagnosisClosureStatus",
    "SubskillMergeMethod", "SubskillMergeStatus", "WisdomLinkOut", "WisdomLinksRecomputeOut",
    "WisdomDiagnosisStartIn", "WisdomDiagnosisOut", "WisdomDiagnosisExitOut",
    "WisdomClusterRunOut", "WisdomSubskillMergeOut", "WisdomSubskillMergeRevertOut",
]

DocumentRole = Literal["midterm_exam", "final_exam", "lecture", "exercise", "summary", "unknown"]
DocumentStage = Literal["midterm", "final", "general", "unknown"]
IntentSource = Literal["user_note", "chat_note", "rule", "auto", "manual"]
ProfileStatus = Literal["pending", "ready", "stale", "failed"]
WisdomNodeStatus = Literal["active", "draft", "conflict", "archived"]
SubskillOperation = Literal["识别条件", "选择表示", "执行变换", "解释关系", "引用依据"]
SubskillLifecycleStatus = Literal["seeded", "candidate", "promoted", "archived"]
SubskillMasteryStatus = Literal["blind_spot", "solid", "local_pass", "fragile", "unobserved"]
SkillAttribution = Literal["direct", "supporting"]
AnchorKind = Literal["concept", "question", "example", "summary", "mixed"]
MemoryKind = Literal["legacy", "wisdom_chapter", "failure_mode"]
MemoryUrgency = Literal["normal", "urgent"]
ObservationOriginKind = Literal["chat", "quiz", "self_eval", "micro_check", "photo", "review"]
ObservationVerification = Literal["unverified", "verified", "contradicted"]
GradingContractKind = Literal["expr_equiv", "numeric_unit", "mcq_frozen", "material_exact"]
MicroCheckStatus = Literal["issued", "submitted", "assisted", "skipped", "expired"]
MicroCheckOutcome = Literal["pass", "signature_error", "other_wrong", "abstain"]
PedagogicalAction = Literal["DIRECT_EXPLAIN", "EXAM_SPRINT_PLAN", "SCAFFOLD_HINT", "MICRO_VERIFY", "CONTRAST_DRILL", "DIAGNOSE_STEP"]
WisdomJobKind = Literal["document_profile", "candidate_extract", "spine_rebuild", "subskill_merge"]
WisdomJobStatus = Literal["queued", "running", "succeeded", "failed", "cancelled", "stale"]
WisdomLinkKind = Literal["prerequisite", "shared_weakness", "contrast", "exam_combo"]
WisdomLinkStatus = Literal["candidate", "active", "archived"]
DiagnosisPhase = Literal["probe", "verify", "root_cause_lock", "micro_drill", "closure"]
DiagnosisClosureStatus = Literal["pending_verify", "passed_on_spot", "delayed_retest_scheduled", "open_hypothesis", "skipped"]
SubskillMergeMethod = Literal["auto_batch", "manual"]
SubskillMergeStatus = Literal["applied", "reverted"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class StrictOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")


class DocumentProfileUpsertIn(StrictModel):
    document_id: str = Field(min_length=1, max_length=36)
    role: DocumentRole = "unknown"
    stage: DocumentStage = "unknown"
    intent_source: IntentSource = "auto"
    user_note: str = Field(default="", max_length=2000)
    note_message_id: str | None = Field(default=None, min_length=1, max_length=36)
    profile_status: ProfileStatus = "pending"
    expected_revision: int | None = Field(default=None, ge=0)
    profile_json: dict[str, Any] = Field(default_factory=dict)


class DocumentProfileOut(StrictOutput):
    document_id: str
    document_title: str = ""
    subject_id: str | None = None
    user_id: str
    role: DocumentRole
    stage: DocumentStage
    intent_source: str
    user_note: str = ""
    note_message_id: str | None = None
    profile_status: ProfileStatus
    source_revision: int
    profile_json: dict[str, Any] = Field(default_factory=dict)
    created_at: Timestamp
    updated_at: Timestamp

    @field_validator("user_note", mode="before")
    @classmethod
    def _coerce_note(cls, val: Any) -> str:
        return "" if val is None else str(val)


class WisdomNodeIn(StrictModel):
    subject_id: str = Field(min_length=1, max_length=36)
    node_key: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=200)
    spine_order: int = Field(default=0, ge=0, le=10000)
    status: WisdomNodeStatus = "active"
    outline_json: dict[str, Any] = Field(default_factory=dict)


class WisdomNodeOut(WisdomNodeIn, StrictOutput):
    id: str
    user_id: str
    created_at: Timestamp
    updated_at: Timestamp


class WisdomNodeChapterLink(StrictModel):
    node_id: str = Field(min_length=1, max_length=36)
    chapter_id: str = Field(min_length=1, max_length=36)
    is_primary: bool = True
    order_index: int = Field(default=0, ge=0)


class WisdomNodePointLink(StrictModel):
    node_id: str = Field(min_length=1, max_length=36)
    point_id: str = Field(min_length=1, max_length=36)
    order_index: int = Field(default=0, ge=0)


class ErrorSignatureItem(StrictModel):
    code: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=400)
    pattern: str | None = Field(default=None, max_length=300)


class MicroCheckOption(StrictModel):
    key: str = Field(min_length=1, max_length=16)
    text: str = Field(min_length=1, max_length=500)


class PrivateGradingContract(StrictModel):
    kind: GradingContractKind
    variables: list[str] = Field(default_factory=list, max_length=8)
    expected_expr: str | None = Field(default=None, max_length=300)
    expected_value: float | None = None
    tolerance: float = Field(default=1e-6, ge=0.0)
    unit: str | None = Field(default=None, max_length=40)
    options: list[MicroCheckOption] = Field(default_factory=list)
    correct_option: str | None = Field(default=None, max_length=16)
    accepted_terms: list[str] = Field(default_factory=list, max_length=30)
    error_signatures: list[ErrorSignatureItem] = Field(default_factory=list, max_length=15)

    @model_validator(mode="after")
    def _validate_contract_by_kind(self):
        if self.kind == "expr_equiv" and not self.expected_expr:
            raise ValueError("expr_equiv 判分契约必须提供 expected_expr")
        if self.kind == "numeric_unit" and self.expected_value is None:
            raise ValueError("numeric_unit 判分契约必须提供 expected_value")
        if self.kind == "mcq_frozen":
            keys = [o.key.strip().upper() for o in self.options]
            if len(keys) < 4 or len(set(keys)) != len(keys) or not self.correct_option or self.correct_option.strip().upper() not in set(keys):
                raise ValueError("mcq_frozen 判分契约必须至少包含 4 个唯一冻结选项且 correct_option 属于选项键集")
        if self.kind == "material_exact" and not self.accepted_terms:
            raise ValueError("material_exact 判分契约必须提供 accepted_terms")
        return self


class WisdomSubskillCandidateIn(StrictModel):
    operation: SubskillOperation
    object: str = Field(min_length=1, max_length=200)
    condition: str = Field(default="", max_length=200)
    observable_output: str = Field(min_length=1, max_length=200)
    error_signature: str = Field(default="", max_length=300)
    source_id: str = Field(min_length=1, max_length=120)
    locator: str = Field(default="", max_length=200)


class WisdomSubskillIn(StrictModel):
    subject_id: str = Field(min_length=1, max_length=36)
    operation: SubskillOperation
    canonical_key: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    object_desc: str = Field(default="", max_length=500)
    condition_desc: str = Field(default="", max_length=500)
    observable_output: str = Field(default="", max_length=500)
    error_signatures_json: list[dict[str, Any]] = Field(default_factory=list)
    aliases_json: list[str] = Field(default_factory=list)
    grading_contract_json: dict[str, Any] = Field(default_factory=dict)
    status: SubskillLifecycleStatus = "seeded"
    version: int = Field(default=1, ge=1)


class WisdomSubskillOut(StrictOutput):
    id: str
    user_id: str
    subject_id: str
    operation: str
    canonical_key: str
    title: str
    object_desc: str
    condition_desc: str
    observable_output: str
    aliases_json: list[str] = Field(default_factory=list)
    status: SubskillLifecycleStatus
    version: int
    created_at: Timestamp
    updated_at: Timestamp


class WisdomNodeSkillLink(StrictModel):
    node_id: str = Field(min_length=1, max_length=36)
    sub_skill_id: str = Field(min_length=1, max_length=36)
    importance: Literal[0.4, 0.7, 1.0] | float = Field(default=0.7, ge=0.1, le=1.0)


class WisdomQuestionSkillLink(StrictModel):
    question_id: str = Field(min_length=1, max_length=36)
    sub_skill_id: str = Field(min_length=1, max_length=36)
    node_id: str | None = Field(default=None, min_length=1, max_length=36)
    attribution: SkillAttribution = "direct"


class WisdomProfileAnchorIn(StrictModel):
    document_id: str = Field(min_length=1, max_length=36)
    source_revision: int = Field(default=0, ge=0)
    node_id: str = Field(min_length=1, max_length=36)
    chunk_id: str = Field(min_length=1, max_length=36)
    locator: str = Field(default="", max_length=200)
    kind: AnchorKind = "concept"
    question_key: str | None = Field(default=None, max_length=120)
    text_hash: str = Field(default="", max_length=64)


class WisdomProfileAnchorOut(WisdomProfileAnchorIn, StrictOutput):
    id: str
    created_at: Timestamp


class WisdomObservationIn(StrictModel):
    memory_id: str | None = Field(default=None, min_length=1, max_length=36)
    origin_key: str = Field(min_length=1, max_length=160)
    focus_key: str = Field(min_length=1, max_length=160)
    origin_kind: ObservationOriginKind = "chat"
    evidence_id: str | None = Field(default=None, min_length=1, max_length=36)
    message_id: str | None = Field(default=None, min_length=1, max_length=36)
    verification: ObservationVerification = "unverified"
    detail_json: dict[str, Any] = Field(default_factory=dict)


class WisdomObservationOut(WisdomObservationIn, StrictOutput):
    id: str
    user_id: str
    observed_at: Timestamp


class WisdomMicroCheckIssueIn(StrictModel):
    session_id: str = Field(min_length=1, max_length=36)
    knowledge_point_id: str | None = Field(default=None, min_length=1, max_length=36)
    direct_subskill_id: str | None = Field(default=None, min_length=1, max_length=36)
    family_id: str = Field(min_length=1, max_length=120)
    prompt_version: str = Field(default="v1", min_length=1, max_length=40)
    public_prompt: str = Field(min_length=1, max_length=2000)
    private_grading_contract: PrivateGradingContract
    expires_at: datetime


class WisdomMicroCheckPublicOut(StrictOutput):
    """下发给前端与对话气泡的公开微检验载荷（严禁包含任何私有判分契约或答案锚点）。"""
    check_id: str
    session_id: str
    knowledge_point_id: str | None = None
    direct_subskill_id: str | None = None
    family_id: str
    prompt_version: str
    public_prompt: str
    kind: GradingContractKind = "expr_equiv"
    options: list[MicroCheckOption] = Field(default_factory=list)
    status: MicroCheckStatus
    outcome: MicroCheckOutcome | None = None
    expires_at: Timestamp
    created_at: Timestamp


class WisdomMicroCheckSubmitIn(StrictModel):
    check_id: str = Field(min_length=1, max_length=36)
    raw_answer: str = Field(default="", max_length=1000)
    idempotency_key: str = Field(min_length=1, max_length=160)
    used_hint: bool = False
    self_reported_guess: bool = False


class WisdomMicroCheckResultOut(StrictOutput):
    check_id: str
    status: MicroCheckStatus
    outcome: MicroCheckOutcome
    matched_signature: str | None = None
    reason_code: str = ""
    feedback: str = ""
    subskill_status: SubskillMasteryStatus | None = None
    next_action: PedagogicalAction = "DIRECT_EXPLAIN"
    idempotent_replay: bool = False
    evidence_id: str | None = None
    diagnosis_phase: DiagnosisPhase | None = None
    was_assisted: bool = False
    next_check: WisdomMicroCheckPublicOut | None = None
    locked_root_cause: str | None = None


class WisdomMicroCheckHintOut(StrictOutput):
    check_id: str
    hint: str
    assisted: bool = True


class WisdomMicroCheckSkipOut(StrictOutput):
    check_id: str
    status: Literal["skipped"] = "skipped"
    next_action: PedagogicalAction = "DIRECT_EXPLAIN"


class WisdomRoutePreviewOut(StrictOutput):
    wisdom_active: bool
    scope_kind: Literal["unrestricted", "restricted", "empty"]
    stage: str
    subject_id: str | None = None
    matched_document_ids: list[str] = Field(default_factory=list)
    selected_node_ids: list[str] = Field(default_factory=list)
    action: PedagogicalAction
    reason_code: str
    allowed_slots: list[str] = Field(default_factory=list)
    max_chars: int
    degraded: bool = False
    degraded_reason: str | None = None
    brief_bytes: int
    brief_tokens: int


class WisdomPolicyLogIn(StrictModel):
    session_id: str = Field(min_length=1, max_length=36)
    sub_skill_id: str | None = Field(default=None, min_length=1, max_length=36)
    action: PedagogicalAction
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    family_id: str = Field(default="", max_length=120)
    assisted: bool = False
    followup_outcome: MicroCheckOutcome | None = None
    next_unprompted_new_family_pass: bool | None = None


class WisdomPolicyLogOut(WisdomPolicyLogIn, StrictOutput):
    id: str
    user_id: str
    created_at: Timestamp


class WisdomJobIn(StrictModel):
    kind: WisdomJobKind
    origin_key: str = Field(min_length=1, max_length=160)
    document_id: str | None = Field(default=None, min_length=1, max_length=36)
    message_id: str | None = Field(default=None, min_length=1, max_length=36)
    session_id: str | None = Field(default=None, min_length=1, max_length=36)
    expected_revision: int | None = Field(default=None, ge=0)
    not_before: datetime | None = None
    payload_json: dict[str, Any] = Field(default_factory=dict)


class WisdomJobOut(WisdomJobIn, StrictOutput):
    id: str
    user_id: str
    status: WisdomJobStatus
    attempts: int
    llm_calls: int
    error: str | None = None
    created_at: Timestamp
    updated_at: Timestamp


def to_public_micro_check(row: Any) -> WisdomMicroCheckPublicOut:
    """将 WisdomMicroCheck ORM 实例安全投影为前端公开载荷，剥离私有判分契约。"""
    c = getattr(row, "private_grading_contract_json", None) or {}
    rk = c.get("kind") or c.get("type") or "expr_equiv"
    kind = rk if rk in ("expr_equiv", "numeric_unit", "mcq_frozen", "material_exact") else "expr_equiv"
    ro = c.get("options") or []
    opts = [MicroCheckOption(key=str(k), text=str(v)) for k, v in ro.items()] if isinstance(ro, dict) else (
        [MicroCheckOption(key=str(o.get("key", "")), text=str(o.get("text", ""))) for o in ro if isinstance(o, dict)] if isinstance(ro, list) else []
    )
    return WisdomMicroCheckPublicOut.model_validate(row).model_copy(update={"kind": kind, "options": opts})


class WisdomLinkOut(StrictOutput):
    id: str
    user_id: str
    subject_id: str
    from_node_id: str
    to_node_id: str
    kind: WisdomLinkKind
    sub_skill_id: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    sample_stats_json: dict[str, Any] = Field(default_factory=dict)
    provenance_json: dict[str, Any] = Field(default_factory=dict)
    status: WisdomLinkStatus
    created_at: Timestamp
    updated_at: Timestamp


class WisdomLinksRecomputeOut(StrictOutput):
    subject_id: str
    evaluated_pairs: int = Field(default=0, ge=0)
    created_count: int = Field(default=0, ge=0)
    updated_count: int = Field(default=0, ge=0)
    active_count: int = Field(default=0, ge=0)
    candidate_count: int = Field(default=0, ge=0)
    archived_count: int = Field(default=0, ge=0)
    links: list[WisdomLinkOut] = Field(default_factory=list)


class WisdomDiagnosisStartIn(StrictModel):
    session_id: str = Field(min_length=1, max_length=36)
    subject_id: str | None = Field(default=None, min_length=1, max_length=36)
    node_id: str | None = Field(default=None, min_length=1, max_length=36)
    sub_skill_id: str | None = Field(default=None, min_length=1, max_length=36)
    question: str = Field(default="", max_length=2000)
    reopen_if_closed: bool = False


class WisdomDiagnosisOut(StrictOutput):
    id: str
    user_id: str
    session_id: str
    subject_id: str | None = None
    node_id: str | None = None
    sub_skill_id: str | None = None
    phase: DiagnosisPhase
    version: int = Field(ge=1)
    probe_count: int = Field(default=0, ge=0)
    drill_count: int = Field(default=0, ge=0)
    active_check_id: str | None = None
    active_check: WisdomMicroCheckPublicOut | None = None
    locked_root_cause: str | None = None
    closure_status: DiagnosisClosureStatus | None = None
    hypotheses_json: list[dict[str, Any]] = Field(default_factory=list)
    evidence_trail_json: list[dict[str, Any]] = Field(default_factory=list)
    started_at: Timestamp
    expires_at: Timestamp | None = None
    updated_at: Timestamp


class WisdomDiagnosisExitOut(StrictOutput):
    id: str
    session_id: str
    phase: Literal["closure"] = "closure"
    version: int = Field(ge=1)
    closure_status: DiagnosisClosureStatus = "skipped"
    next_action: PedagogicalAction = "DIRECT_EXPLAIN"
    updated_at: Timestamp


class WisdomSubskillMergeOut(StrictOutput):
    id: str
    user_id: str
    subject_id: str
    source_skill_id: str
    target_skill_id: str
    similarity: float = Field(ge=0.0, le=1.0)
    contract_fingerprint: str = ""
    method: SubskillMergeMethod
    snapshot_json: dict[str, Any] = Field(default_factory=dict)
    status: SubskillMergeStatus
    created_at: Timestamp
    reverted_at: Timestamp | None = None


class WisdomClusterRunOut(StrictOutput):
    subject_id: str
    scanned_skills: int = Field(default=0, ge=0)
    auto_merged_count: int = Field(default=0, ge=0)
    alias_candidate_count: int = Field(default=0, ge=0)
    merges: list[WisdomSubskillMergeOut] = Field(default_factory=list)
    alias_candidates: list[dict[str, Any]] = Field(default_factory=list)


class WisdomSubskillMergeRevertOut(StrictOutput):
    merge_id: str
    source_skill_id: str
    target_skill_id: str
    status: Literal["reverted"] = "reverted"
    restored_node_links: int = Field(default=0, ge=0)
    restored_question_links: int = Field(default=0, ge=0)
    reverted_at: Timestamp
