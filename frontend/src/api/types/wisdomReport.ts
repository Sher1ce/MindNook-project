// 共享类型：R3 智慧报告、人机双向画像调节阀与双轨学科工作区。统一由 ../types（barrel）对外导出。
import type { EnglishStage, MineralTone, OnboardingGoalType, TeachingPreference } from "./home";

export type EvolutionActType =
  | "suspect_cause"
  | "cross_verify"
  | "reject_false_mastery"
  | "overturn_judgment"
  | "mastery_transition";

export type EvidenceSourceKind =
  | "quiz"
  | "retest"
  | "review"
  | "photo"
  | "ocr"
  | "micro_check"
  | "chat"
  | "other";

export interface EvolutionEvidenceItem {
  id?: string | null;
  source: EvidenceSourceKind;
  source_label: string;
  question_stem?: string | null;
  user_answer?: string | null;
  error_signature?: string | null;
  independent: boolean;
  used_hint: boolean;
  occurred_at?: string | null;
  locator?: string | null;
}

export interface CognitiveEvolutionItem {
  id: string;
  act: EvolutionActType;
  act_label: string;
  title: string;
  summary: string;
  subject_id?: string | null;
  subject_name?: string | null;
  knowledge_point_id?: string | null;
  knowledge_point_name?: string | null;
  from_state?: string | null;
  to_state?: string | null;
  created_at?: string | null;
  evidence: EvolutionEvidenceItem[];
}

export type KnowledgePointReportStatus = "active" | "disputed" | "resolved";

export interface ReportKnowledgePoint {
  id: string;
  name: string;
  subject_id?: string | null;
  subject_name?: string | null;
  status: KnowledgePointReportStatus;
  mastery_level: number;
  mastery_label: string;
  evidence_count: number;
  due_retest: boolean;
  last_evidence_at?: string | null;
  note?: string | null;
}

export interface WisdomReportSummary {
  active_weak_points: number;
  disputed_conflicts: number;
  mastered_transitions: number;
  due_retest_count: number;
  total_evidence_count: number;
}

export interface WisdomReportPayload {
  subject_id?: string | null;
  summary: WisdomReportSummary;
  timeline: CognitiveEvolutionItem[];
  knowledge_points: ReportKnowledgePoint[];
  updated_at?: string | null;
  degraded?: boolean;
}

export type ProfileAdjustmentAction = "lock" | "prefer" | "auto" | "dismiss" | "suppress";

export interface ProfileAdjustmentRecord {
  id: string;
  actor: "ai" | "user";
  action: ProfileAdjustmentAction;
  field: string;
  field_label: string;
  title: string;
  old_value?: string | null;
  new_value?: string | null;
  reason?: string | null;
  created_at?: string | null;
  undone: boolean;
  can_undo: boolean;
}

export interface ProfileCalibrationState {
  difficulty_level: number;
  primary_goal: OnboardingGoalType;
  teaching_preference: TeachingPreference;
  locked_fields: string[];
  adjustments: ProfileAdjustmentRecord[];
  updated_at?: string | null;
}

export interface ProfileAdjustmentCreatePayload {
  action: "lock" | "prefer" | "dismiss" | "suppress";
  field: string;
  scope?: "global" | "subject" | "course" | "knowledge_point";
  scope_id?: string | number | null;
  value?: string | number | boolean | null;
  target_id?: string | null;
  reason?: string | null;
}

export type SubjectTrackType =
  | "general_english"
  | "general_math"
  | "general_cs"
  | "general_other"
  | "custom";

export type SubjectLayoutModuleKey =
  | "learning_path"
  | "materials"
  | "formula_cards"
  | "mistake_retest"
  | "paper_reading"
  | "exam_countdown";

export interface SubjectLayoutModule {
  key: SubjectLayoutModuleKey;
  title: string;
  description?: string | null;
  enabled: boolean;
  order: number;
}

export interface SubjectStageModuleCard {
  id: string;
  title: string;
  subtitle: string;
  badge?: string | null;
  tone: MineralTone;
  metric?: string | null;
  action_label: string;
  action_href: string;
}

export interface SubjectWorkspaceCourse {
  id: string;
  title: string;
  progress_percent: number;
  completed_lessons: number;
  total_lessons: number;
  next_lesson_id?: string | null;
  next_lesson_title?: string | null;
  href: string;
}

export interface SubjectWorkspaceDocument {
  id: string;
  title: string;
  status: string;
  chunk_count: number;
  updated_at?: string | null;
}

export interface SubjectWorkspaceWeakPoint {
  id: string;
  name: string;
  status: KnowledgePointReportStatus;
  mastery_label: string;
  due_retest: boolean;
}

export interface SubjectQuickCard {
  id: string;
  title: string;
  content: string;
  tag?: string | null;
}

export type NotebookMode = "study" | "project";

export interface SubjectWorkspaceSession {
  id: string;
  title: string;
  updated_at: string;
  message_count: number;
  scope_mode?: string;
}

export interface SubjectWorkspaceMaterial {
  id: string;
  title: string;
  status: string;
  page_count?: number | null;
  has_pdf?: boolean;
  created_at: string;
}

export interface SubjectCountdownInfo {
  label: string;
  target_date?: string | null;
  days_left?: number | null;
}

export interface SubjectWorkspacePayload {
  subject_id: string;
  name: string;
  code?: string | null;
  description?: string | null;
  track_type: SubjectTrackType;
  is_general: boolean;
  stage?: EnglishStage | null;
  stage_label?: string | null;
  stage_progress_percent: number;
  available_stages: EnglishStage[];
  stage_modules: SubjectStageModuleCard[];
  layout: SubjectLayoutModule[];
  courses: SubjectWorkspaceCourse[];
  documents: SubjectWorkspaceDocument[];
  weak_points: SubjectWorkspaceWeakPoint[];
  quick_cards: SubjectQuickCard[];
  countdown?: SubjectCountdownInfo | null;
  notebook_mode?: NotebookMode;
  sessions?: SubjectWorkspaceSession[];
  materials?: SubjectWorkspaceMaterial[];
  notes_count?: number;
  ai_draft_notes_count?: number;
  degraded?: boolean;
}

export type SubjectWorkspace = SubjectWorkspacePayload;
