// 共享类型：wisdom 域（S1-A 智慧库、学科脉络、资料用途画像与单步微检验）。统一由 ../types（barrel）对外导出。

export type DocumentRole = "midterm_exam" | "final_exam" | "lecture" | "exercise" | "summary" | "unknown";
export type DocumentStage = "midterm" | "final" | "general" | "unknown";
export type IntentSource = "user_note" | "chat_note" | "rule" | "auto" | "manual";
export type ProfileStatus = "pending" | "ready" | "stale" | "failed";

export type WisdomNodeStatus = "active" | "draft" | "conflict" | "archived";
export type SubskillOperation = "识别条件" | "选择表示" | "执行变换" | "解释关系" | "引用依据";
export type SubskillLifecycleStatus = "seeded" | "candidate" | "promoted" | "archived";
export type SubskillMasteryStatus = "unobserved" | "fragile" | "blind_spot" | "local_pass" | "solid";

export type GradingContractKind = "expr_equiv" | "numeric_unit" | "mcq_frozen" | "material_exact";
export type MicroCheckStatus = "issued" | "submitted" | "assisted" | "skipped" | "expired";
export type MicroCheckOutcome = "pass" | "signature_error" | "other_wrong" | "abstain";
export type PedagogicalAction =
  | "DIRECT_EXPLAIN"
  | "EXAM_SPRINT_PLAN"
  | "SCAFFOLD_HINT"
  | "MICRO_VERIFY"
  | "CONTRAST_DRILL"
  | "DIAGNOSE_STEP";

export type WisdomLinkKind = "prerequisite" | "shared_weakness" | "contrast" | "exam_combo";
export type WisdomLinkStatus = "candidate" | "active" | "archived";
export type DiagnosisPhase = "probe" | "verify" | "root_cause_lock" | "micro_drill" | "closure";
export type DiagnosisClosureStatus =
  | "pending_verify"
  | "passed_on_spot"
  | "delayed_retest_scheduled"
  | "open_hypothesis"
  | "skipped";
export type SubskillMergeMethod = "lexical" | "structural" | "manual" | string;
export type SubskillMergeStatus = "merged" | "reverted" | string;

export interface WisdomSubjectSummary {
  id: string;
  name: string;
  node_count: number;
}

export interface WisdomSubskillView {
  id: string;
  title: string;
  operation: SubskillOperation | string;
  condition_desc: string;
  status: SubskillMasteryStatus;
  lifecycle_status: SubskillLifecycleStatus;
  repair_score: number;
  explore_score: number;
  error_signatures: string[];
}

export interface WisdomNodeMemory {
  id: string;
  title: string;
  summary: string;
  tier?: string;
  memory_kind?: string;
  urgency?: "normal" | "urgent" | string;
  error_tag?: string | null;
  status?: string;
  updated_at?: string;
}

export interface WisdomAnchorView {
  id: string;
  document_id: string;
  document_title?: string | null;
  locator: string;
  kind: string;
  stage?: DocumentStage | string | null;
  question_key?: string | null;
  excerpt?: string | null;
}

export interface WisdomNodeView {
  id: string;
  subject_id: string;
  node_key: string;
  title: string;
  spine_order: number;
  status: WisdomNodeStatus | string;
  summary: string;
  exam_anchor_count: number;
  subskills: WisdomSubskillView[];
  memories: WisdomNodeMemory[];
  anchors: WisdomAnchorView[];
}

export interface DocumentProfileView {
  document_id: string;
  document_title: string;
  subject_id: string | null;
  role: DocumentRole | string;
  stage: DocumentStage | string;
  intent_source: IntentSource | string;
  user_note: string;
  profile_status: ProfileStatus | string;
  source_revision: number;
  updated_at: string;
}

export interface DocumentProfileUpdateInput {
  user_note: string;
  role?: DocumentRole | string;
  stage?: DocumentStage | string;
  expected_revision?: number;
}
export type DocumentProfileUpdateRequest = DocumentProfileUpdateInput;

export interface WisdomLinkOut {
  id: string;
  user_id: string;
  subject_id: string;
  from_node_id: string;
  to_node_id: string;
  kind: WisdomLinkKind;
  sub_skill_id: string | null;
  confidence: number;
  sample_stats_json: Record<string, unknown>;
  provenance_json: Record<string, unknown>;
  status: WisdomLinkStatus;
  created_at: string;
  updated_at: string;
}

export interface WisdomLinksRecomputeOut {
  subject_id: string;
  evaluated_pairs: number;
  created_count: number;
  updated_count: number;
  active_count: number;
  candidate_count: number;
  archived_count: number;
  links: WisdomLinkOut[];
}

export interface WisdomDiagnosisSummary {
  id: string;
  phase: DiagnosisPhase;
  version: number;
  probe_count: number;
  drill_count: number;
  active_check_id: string | null;
  locked_root_cause: string | null;
  closure_status: DiagnosisClosureStatus | null;
}

export interface WisdomDiagnosisStartIn {
  session_id: string;
  subject_id?: string | null;
  node_id?: string | null;
  sub_skill_id?: string | null;
  question?: string;
  reopen_if_closed?: boolean;
}

export interface WisdomDiagnosisOut extends WisdomDiagnosisSummary {
  user_id: string;
  session_id: string;
  subject_id: string | null;
  node_id: string | null;
  sub_skill_id: string | null;
  active_check?: WisdomMicroCheckPublic | null;
  hypotheses_json: Record<string, unknown>[];
  evidence_trail_json: Record<string, unknown>[];
  started_at: string;
  expires_at: string | null;
  updated_at: string;
}

export interface WisdomDiagnosisExitOut {
  id: string;
  session_id: string;
  phase: "closure";
  version: number;
  closure_status: DiagnosisClosureStatus;
  next_action: PedagogicalAction | string;
  updated_at: string;
}

export interface WisdomSubskillMergeOut {
  id: string;
  user_id: string;
  subject_id: string;
  source_skill_id: string;
  target_skill_id: string;
  similarity: number;
  contract_fingerprint: string;
  method: SubskillMergeMethod;
  snapshot_json: Record<string, unknown>;
  status: SubskillMergeStatus;
  created_at: string;
  reverted_at: string | null;
}

export interface WisdomClusterRunOut {
  subject_id: string;
  scanned_skills: number;
  auto_merged_count: number;
  alias_candidate_count: number;
  merges: WisdomSubskillMergeOut[];
  alias_candidates: Record<string, unknown>[];
}

export interface WisdomSubskillMergeRevertOut {
  merge_id: string;
  source_skill_id: string;
  target_skill_id: string;
  status: "reverted" | string;
  restored_node_links: number;
  restored_question_links: number;
  reverted_at: string;
}

export interface WisdomOverviewResponse {
  subject_id: string | null;
  subjects: WisdomSubjectSummary[];
  nodes: WisdomNodeView[];
  document_profiles: DocumentProfileView[];
  urgent_count: number;
  links?: WisdomLinkOut[];
}

export interface WisdomRebuildSpineResponse {
  subject_id: string;
  node_count: number;
  cycle_warnings: string[];
}

export interface WisdomMicroCheckIssueInput {
  session_id?: string | null;
  subject_id?: string | null;
  wisdom_node_id?: string | null;
  sub_skill_id?: string | null;
  knowledge_point_id?: string | null;
  prompt_hint?: string | null;
}
export type MicroCheckIssueRequest = WisdomMicroCheckIssueInput;

export interface MicroCheckOption {
  key: string;
  text: string;
}

/** 公开微检验载荷（前端永不接收或假设任何答案字段）。 */
export interface WisdomMicroCheckPublic {
  check_id: string;
  session_id: string;
  knowledge_point_id: string | null;
  direct_subskill_id: string | null;
  family_id: string;
  prompt_version: string;
  public_prompt: string;
  kind: GradingContractKind | string;
  options: MicroCheckOption[];
  status: MicroCheckStatus | string;
  outcome?: MicroCheckOutcome | null;
  expires_at: string;
  created_at?: string;
}

export interface WisdomMicroCheckSubmitInput {
  raw_answer: string;
  idempotency_key: string;
  used_hint?: boolean;
  self_reported_guess?: boolean;
}
export type MicroCheckSubmitRequest = WisdomMicroCheckSubmitInput;

export interface WisdomMicroCheckSubmitResponse {
  check_id: string;
  status?: MicroCheckStatus | string;
  outcome: MicroCheckOutcome;
  matched_signature: string | null;
  evidence_id?: string | null;
  reason_code: string;
  feedback: string;
  subskill_status: SubskillMasteryStatus | string | null;
  next_action: string;
  idempotent_replay: boolean;
  diagnosis_phase?: DiagnosisPhase | null;
  locked_root_cause?: string | null;
}
export type MicroCheckSubmitResult = WisdomMicroCheckSubmitResponse;

export interface WisdomMicroCheckHintResponse {
  check_id: string;
  hint: string;
  assisted: boolean;
}

export interface WisdomMicroCheckSkipResponse {
  check_id: string;
  status: "skipped" | string;
  next_action: string;
}

export interface WisdomStreamEvent {
  action: PedagogicalAction | string;
  reason_code: string;
  stage: string;
  subject_id: string | null;
  matched_document_ids: string[];
  degraded: boolean;
  degraded_reason: string | null;
  micro_check: WisdomMicroCheckPublic | null;
  diagnosis?: WisdomDiagnosisSummary | null;
}
