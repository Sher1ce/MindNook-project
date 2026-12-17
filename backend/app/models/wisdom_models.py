"""S1-A/B 智慧库（Wisdom Hub）SQLAlchemy 数据模型：客观知识脉络、子技能、微检验、图边、5 态诊断与聚类合并。"""
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, Created, Identity, Owned, new_id, now

__all__ = [
    "DOCUMENT_ROLES",
    "DOCUMENT_STAGES",
    "PROFILE_STATUSES",
    "WISDOM_NODE_STATUSES",
    "SUBSKILL_OPERATIONS",
    "SUBSKILL_STATUSES",
    "SKILL_ATTRIBUTIONS",
    "ANCHOR_KINDS",
    "MICRO_CHECK_STATUSES",
    "MICRO_CHECK_OUTCOMES",
    "PEDAGOGICAL_ACTIONS",
    "WISDOM_JOB_STATUSES",
    "WISDOM_LINK_KINDS",
    "WISDOM_LINK_STATUSES",
    "DIAGNOSIS_PHASES",
    "DIAGNOSIS_CLOSURE_STATUSES",
    "SUBSKILL_MERGE_METHODS",
    "SUBSKILL_MERGE_STATUSES",
    "DocumentProfile",
    "WisdomNode",
    "WisdomNodeChapter",
    "WisdomNodePoint",
    "WisdomSubskill",
    "WisdomNodeSkill",
    "WisdomQuestionSkill",
    "WisdomProfileAnchor",
    "WisdomObservation",
    "WisdomMicroCheck",
    "WisdomPolicyLog",
    "WisdomJob",
    "WisdomLink",
    "WisdomDiagnosis",
    "WisdomSubskillMerge",
]

DOCUMENT_ROLES = ("midterm_exam", "final_exam", "lecture", "exercise", "summary", "unknown")
DOCUMENT_STAGES = ("midterm", "final", "general", "unknown")
PROFILE_STATUSES = ("pending", "ready", "stale", "failed")
WISDOM_NODE_STATUSES = ("active", "draft", "conflict", "archived")
SUBSKILL_OPERATIONS = ("识别条件", "选择表示", "执行变换", "解释关系", "引用依据")
SUBSKILL_STATUSES = ("seeded", "candidate", "promoted", "archived")
SKILL_ATTRIBUTIONS = ("direct", "supporting")
ANCHOR_KINDS = ("concept", "question", "example", "summary", "mixed")
MICRO_CHECK_STATUSES = ("issued", "submitted", "assisted", "skipped", "expired")
MICRO_CHECK_OUTCOMES = ("pass", "signature_error", "other_wrong", "abstain")
PEDAGOGICAL_ACTIONS = (
    "DIRECT_EXPLAIN",
    "EXAM_SPRINT_PLAN",
    "SCAFFOLD_HINT",
    "MICRO_VERIFY",
    "CONTRAST_DRILL",
    "DIAGNOSE_STEP",
)
WISDOM_JOB_STATUSES = ("queued", "running", "succeeded", "failed", "cancelled", "stale")
WISDOM_LINK_KINDS = ("prerequisite", "shared_weakness", "contrast", "exam_combo")
WISDOM_LINK_STATUSES = ("candidate", "active", "archived")
DIAGNOSIS_PHASES = ("probe", "verify", "root_cause_lock", "micro_drill", "closure")
DIAGNOSIS_CLOSURE_STATUSES = (
    "pending_verify",
    "passed_on_spot",
    "delayed_retest_scheduled",
    "open_hypothesis",
    "skipped",
)
SUBSKILL_MERGE_METHODS = ("auto_batch", "manual")
SUBSKILL_MERGE_STATUSES = ("applied", "reverted")


class DocumentProfile(Owned, Created, Base):
    """资料教学画像：记录用途角色、考试阶段、用户上传/对话备注与版本修订号。"""

    __tablename__ = "document_profiles"
    __table_args__ = (
        CheckConstraint("role IN ('midterm_exam', 'final_exam', 'lecture', 'exercise', 'summary', 'unknown')"),
        CheckConstraint("stage IN ('midterm', 'final', 'general', 'unknown')"),
        CheckConstraint("profile_status IN ('pending', 'ready', 'stale', 'failed')"),
        Index(
            "ix_document_profiles_user_stage_role",
            "user_id",
            "stage",
            "role",
            "profile_status",
            "document_id",
        ),
    )

    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(30), default="unknown", server_default="unknown")
    stage: Mapped[str] = mapped_column(String(20), default="unknown", server_default="unknown")
    intent_source: Mapped[str] = mapped_column(String(30), default="auto", server_default="auto")
    user_note: Mapped[str | None] = mapped_column(Text, default="", server_default="")
    note_message_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("chat_messages.id", ondelete="SET NULL"), nullable=True
    )
    profile_status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    source_revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    profile_json: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class WisdomNode(Identity, Owned, Created, Base):
    """学科一级线性主干专题节点。"""

    __tablename__ = "wisdom_nodes"
    __table_args__ = (
        UniqueConstraint("user_id", "subject_id", "node_key", name="uq_wisdom_nodes_user_subject_key"),
        CheckConstraint("status IN ('active', 'draft', 'conflict', 'archived')"),
        Index("ix_wisdom_nodes_user_subject_order", "user_id", "subject_id", "status", "spine_order"),
    )

    subject_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("subjects.id", ondelete="CASCADE"), index=True
    )
    node_key: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(200))
    spine_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    outline_json: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class WisdomNodeChapter(Base):
    """主干专题节点与章节映射表（复合主键）。"""

    __tablename__ = "wisdom_node_chapters"

    node_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("wisdom_nodes.id", ondelete="CASCADE"), primary_key=True
    )
    chapter_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("chapters.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    is_primary: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    order_index: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class WisdomNodePoint(Base):
    """主干专题节点与知识点映射表（复合主键）。"""

    __tablename__ = "wisdom_node_points"

    node_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("wisdom_nodes.id", ondelete="CASCADE"), primary_key=True
    )
    point_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("knowledge_points.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    order_index: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class WisdomSubskill(Identity, Owned, Created, Base):
    """二级学科内跨章复用子技能（正向能力命名、错误签名独立存储）。"""

    __tablename__ = "wisdom_subskills"
    __table_args__ = (
        UniqueConstraint("user_id", "subject_id", "canonical_key", name="uq_wisdom_subskills_user_subject_key"),
        CheckConstraint("status IN ('seeded', 'candidate', 'promoted', 'archived')"),
        Index("ix_wisdom_subskills_user_subject_op", "user_id", "subject_id", "operation", "status"),
    )

    subject_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("subjects.id", ondelete="CASCADE"), index=True
    )
    operation: Mapped[str] = mapped_column(String(40), index=True)
    canonical_key: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(200))
    object_desc: Mapped[str] = mapped_column(Text, default="", server_default="")
    condition_desc: Mapped[str] = mapped_column(Text, default="", server_default="")
    observable_output: Mapped[str] = mapped_column(Text, default="", server_default="")
    error_signatures_json: Mapped[list] = mapped_column(JSON, default=list)
    aliases_json: Mapped[list] = mapped_column(JSON, default=list)
    grading_contract_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="seeded", server_default="seeded")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class WisdomNodeSkill(Base):
    """主干节点与子技能挂载关系及重要度基数 I。"""

    __tablename__ = "wisdom_node_skills"

    node_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("wisdom_nodes.id", ondelete="CASCADE"), primary_key=True
    )
    sub_skill_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("wisdom_subskills.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    importance: Mapped[float] = mapped_column(Float, default=0.7, server_default="0.7")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class WisdomQuestionSkill(Base):
    """题目与子技能归因绑定（仅 direct 绑定参与子技能评分）。"""

    __tablename__ = "wisdom_question_skills"
    __table_args__ = (
        CheckConstraint("attribution IN ('direct', 'supporting')"),
    )

    question_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("questions.id", ondelete="CASCADE"), primary_key=True
    )
    sub_skill_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("wisdom_subskills.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    node_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("wisdom_nodes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    attribution: Mapped[str] = mapped_column(String(20), default="direct", server_default="direct")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class WisdomProfileAnchor(Identity, Created, Base):
    """资料画像引用锚点（绑定 source_revision 与安全片段类型）。"""

    __tablename__ = "wisdom_profile_anchors"
    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "source_revision",
            "node_id",
            "chunk_id",
            "locator",
            "kind",
            name="uq_wisdom_profile_anchors_target",
        ),
        Index("ix_wisdom_profile_anchors_node_doc", "node_id", "document_id"),
    )

    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    source_revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    node_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("wisdom_nodes.id", ondelete="CASCADE"), index=True
    )
    chunk_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("chunks.id", ondelete="CASCADE"), index=True
    )
    locator: Mapped[str] = mapped_column(String(200), default="", server_default="")
    kind: Mapped[str] = mapped_column(String(30), default="concept", server_default="concept")
    question_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    text_hash: Mapped[str] = mapped_column(String(64), default="", server_default="")


class WisdomObservation(Identity, Owned, Base):
    """主观学情与候选提取的去重观察流水。"""

    __tablename__ = "wisdom_observations"
    __table_args__ = (
        UniqueConstraint("user_id", "origin_key", "focus_key", name="uq_wisdom_observations_user_origin_focus"),
        Index("ix_wisdom_observations_user_memory", "user_id", "memory_id"),
    )

    memory_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("learner_memories.id", ondelete="CASCADE"), nullable=True, index=True
    )
    origin_key: Mapped[str] = mapped_column(String(160))
    focus_key: Mapped[str] = mapped_column(String(160))
    origin_kind: Mapped[str] = mapped_column(String(30), default="chat", server_default="chat")
    evidence_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("knowledge_evidence.id", ondelete="SET NULL"), nullable=True, index=True
    )
    message_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("chat_messages.id", ondelete="SET NULL"), nullable=True, index=True
    )
    verification: Mapped[str] = mapped_column(String(30), default="unverified", server_default="unverified")
    detail_json: Mapped[dict] = mapped_column(JSON, default=dict)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class WisdomMicroCheck(Owned, Created, Base):
    """对话内嵌单步微检验（公开题面与私有判分契约物理分离）。"""

    __tablename__ = "wisdom_micro_checks"
    __table_args__ = (
        UniqueConstraint("user_id", "check_id", "idempotency_key", name="uq_wisdom_micro_checks_idempotency"),
        CheckConstraint("status IN ('issued', 'submitted', 'assisted', 'skipped', 'expired')"),
        CheckConstraint("outcome IS NULL OR outcome IN ('pass', 'signature_error', 'other_wrong', 'abstain')"),
        Index("ix_wisdom_micro_checks_user_session_status", "user_id", "session_id", "status"),
        Index("ix_wisdom_micro_checks_user_subskill_created", "user_id", "direct_subskill_id", "created_at"),
    )

    check_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True
    )
    knowledge_point_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("knowledge_points.id", ondelete="SET NULL"), nullable=True, index=True
    )
    direct_subskill_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("wisdom_subskills.id", ondelete="SET NULL"), nullable=True, index=True
    )
    family_id: Mapped[str] = mapped_column(String(120), index=True)
    prompt_version: Mapped[str] = mapped_column(String(40), default="v1", server_default="v1")
    public_prompt: Mapped[str] = mapped_column(Text)
    private_grading_contract_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="issued", server_default="issued")
    answer_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)
    matched_signature: Mapped[str | None] = mapped_column(String(120), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    @property
    def id(self) -> str:
        return self.check_id


class WisdomPolicyLog(Identity, Owned, Created, Base):
    """教学主动作签发与后测效果追踪日志。"""

    __tablename__ = "wisdom_policy_logs"
    intervention_id: Mapped[str | None] = mapped_column(String(36), default=new_id)
    __table_args__ = (
        CheckConstraint(
            "action IN ('DIRECT_EXPLAIN', 'EXAM_SPRINT_PLAN', 'SCAFFOLD_HINT', "
            "'MICRO_VERIFY', 'CONTRAST_DRILL', 'DIAGNOSE_STEP')"
        ),
        Index("ix_wisdom_policy_logs_user_skill_action", "user_id", "sub_skill_id", "action", "created_at"),
    )

    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True
    )
    sub_skill_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("wisdom_subskills.id", ondelete="SET NULL"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(40))
    difficulty: Mapped[str] = mapped_column(String(20), default="medium", server_default="medium")
    family_id: Mapped[str] = mapped_column(String(120), default="", server_default="")
    assisted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    followup_outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)
    next_unprompted_new_family_pass: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class WisdomJob(Identity, Owned, Created, Base):
    """基于持久化租约的 S1 后台消化任务。"""

    __tablename__ = "wisdom_jobs"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "origin_key", name="uq_wisdom_jobs_user_kind_origin"),
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled', 'stale')"),
        Index("ix_wisdom_jobs_status_schedule", "status", "not_before", "lease_until"),
    )

    kind: Mapped[str] = mapped_column(String(40))
    origin_key: Mapped[str] = mapped_column(String(160))
    document_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=True, index=True
    )
    message_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("chat_messages.id", ondelete="SET NULL"), nullable=True, index=True
    )
    session_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("chat_sessions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    expected_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", server_default="queued")
    not_before: Mapped[datetime] = mapped_column(DateTime, default=now)
    lease_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    llm_calls: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class WisdomLink(Identity, Owned, Created, Base):
    """S1-B 跨专题有向关联边（禁自环、COALESCE 防 NULL 重复、候选/生效状态受审流转）。"""

    __tablename__ = "wisdom_links"
    __table_args__ = (
        CheckConstraint("from_node_id <> to_node_id", name="ck_wisdom_links_no_self_loop"),
        CheckConstraint("kind IN ('prerequisite', 'shared_weakness', 'contrast', 'exam_combo')"),
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0"),
        CheckConstraint("status IN ('candidate', 'active', 'archived')"),
        Index(
            "ux_wisdom_links_unique",
            "user_id",
            "from_node_id",
            "to_node_id",
            "kind",
            text("COALESCE(sub_skill_id, '')"),
            unique=True,
        ),
        Index("ix_wisdom_links_user_from_status", "user_id", "from_node_id", "status"),
        Index("ix_wisdom_links_user_to_status", "user_id", "to_node_id", "status"),
    )

    subject_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("subjects.id", ondelete="CASCADE"), index=True
    )
    from_node_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("wisdom_nodes.id", ondelete="CASCADE"), index=True
    )
    to_node_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("wisdom_nodes.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(30))
    sub_skill_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("wisdom_subskills.id", ondelete="SET NULL"), nullable=True, index=True
    )
    confidence: Mapped[float] = mapped_column(Float, default=0.0, server_default="0.0", nullable=False)
    sample_stats_json: Mapped[dict] = mapped_column(JSON, default=dict)
    provenance_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="candidate", server_default="candidate", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class WisdomDiagnosis(Identity, Owned, Base):
    """S1-B 5 态多轮诊断状态机持久化记录（每会话至多 1 条活跃诊断，version CAS 防并发冲突）。"""

    __tablename__ = "wisdom_diagnoses"
    __table_args__ = (
        CheckConstraint("phase IN ('probe', 'verify', 'root_cause_lock', 'micro_drill', 'closure')"),
        CheckConstraint(
            "closure_status IS NULL OR closure_status IN ("
            "'pending_verify', 'passed_on_spot', 'delayed_retest_scheduled', 'open_hypothesis', 'skipped')"
        ),
        CheckConstraint("version >= 1"),
        Index(
            "ux_wisdom_diagnoses_active_session",
            "user_id",
            "session_id",
            unique=True,
            sqlite_where=text("phase <> 'closure'"),
        ),
        Index("ix_wisdom_diagnoses_user_session_updated", "user_id", "session_id", "updated_at"),
    )

    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True
    )
    subject_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("subjects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    node_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("wisdom_nodes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    sub_skill_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("wisdom_subskills.id", ondelete="SET NULL"), nullable=True, index=True
    )
    phase: Mapped[str] = mapped_column(String(30), default="probe", server_default="probe", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    probe_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    drill_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    active_check_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("wisdom_micro_checks.check_id", ondelete="SET NULL"), nullable=True, index=True
    )
    locked_root_cause: Mapped[str | None] = mapped_column(String(200), nullable=True)
    closure_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    hypotheses_json: Mapped[list] = mapped_column(JSON, default=list)
    evidence_trail_json: Mapped[list] = mapped_column(JSON, default=list)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class WisdomSubskillMerge(Identity, Owned, Created, Base):
    """S1-B 近似子技能聚类合并审计与快照表（支持完整撤销回放）。"""

    __tablename__ = "wisdom_subskill_merges"
    __table_args__ = (
        CheckConstraint("source_skill_id <> target_skill_id", name="ck_wisdom_subskill_merges_no_self"),
        CheckConstraint("similarity >= 0.0 AND similarity <= 1.0"),
        CheckConstraint("method IN ('auto_batch', 'manual')"),
        CheckConstraint("status IN ('applied', 'reverted')"),
        Index("ix_wisdom_subskill_merges_user_subject_status", "user_id", "subject_id", "status", "created_at"),
    )

    subject_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("subjects.id", ondelete="CASCADE"), index=True
    )
    source_skill_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("wisdom_subskills.id", ondelete="CASCADE"), index=True
    )
    target_skill_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("wisdom_subskills.id", ondelete="CASCADE"), index=True
    )
    similarity: Mapped[float] = mapped_column(Float, default=0.0, server_default="0.0", nullable=False)
    contract_fingerprint: Mapped[str] = mapped_column(String(160), default="", server_default="", nullable=False)
    method: Mapped[str] = mapped_column(String(20), default="auto_batch", server_default="auto_batch", nullable=False)
    snapshot_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="applied", server_default="applied", nullable=False)
    reverted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
