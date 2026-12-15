// 共享类型：memory 域（四层分层会话记忆库与自我评述诊断）。统一由 ../types（barrel）对外导出。
export type MemoryTier = "core" | "subject" | "chapter" | "event";
export type MemoryEventKind = "questioning" | "training" | "practice" | "self_eval";
export type MemoryStatus = "active" | "resolved" | "superseded";
export type ConfidenceLevel = "solid" | "eliminated" | "guessed";

export interface LearnerMemory {
  id: string;
  tier: MemoryTier;
  event_kind?: MemoryEventKind | null;
  subject_id?: string | null;
  chapter_id?: string | null;
  knowledge_point_id?: string | null;
  question_id?: string | null;
  session_id?: string | null;
  title: string;
  summary: string;
  error_tag?: string | null;
  confidence_level?: ConfidenceLevel | null;
  self_note?: string | null;
  is_baseline: boolean;
  status: MemoryStatus;
  accuracy?: number | null;
  attempt_count: number;
  occurrence_count: number;
  source_ref?: string | null;
  detail: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface MemoryListOut {
  items: LearnerMemory[];
  total: number;
  by_tier: Record<string, number>;
}

export interface MemoryCreateInput {
  tier?: MemoryTier;
  event_kind?: MemoryEventKind | null;
  subject_id?: string | null;
  chapter_id?: string | null;
  knowledge_point_id?: string | null;
  title?: string;
  summary: string;
  error_tag?: string | null;
  confidence_level?: ConfidenceLevel | null;
  self_note?: string | null;
  is_baseline?: boolean;
  status?: MemoryStatus;
}

export interface MemoryUpdateInput {
  title?: string | null;
  summary?: string | null;
  error_tag?: string | null;
  confidence_level?: ConfidenceLevel | null;
  self_note?: string | null;
  status?: MemoryStatus | null;
}

export interface ConsolidateOut {
  promoted_subject: LearnerMemory[];
  promoted_core: LearnerMemory[];
  resolved_count: number;
  chapter_snapshot?: LearnerMemory | null;
}

export interface ArchiveSessionInput {
  session_id?: string | null;
  subject_id?: string | null;
  chapter_id?: string | null;
  knowledge_point_id?: string | null;
  questions: string[];
  error_tag?: string | null;
}

export interface MemoryMergeInput {
  source_ids: string[];
  target_id?: string | null;
  title?: string | null;
  summary?: string | null;
}

export interface MemoryTrait {
  dimension: string;
  description: string;
}

export interface MemoryMetric {
  label: string;
  score: number;
  max_score: number;
  note: string;
}

export interface MemoryLayer {
  level: number;
  title: string;
  subtitle: string;
}

export interface LearnerPortrait {
  headline: string;
  traits: MemoryTrait[];
  dimensions: MemoryMetric[];
  value_layers: MemoryLayer[];
  strengths: string[];
  bottlenecks: string[];
  next_actions: string[];
  memory_count: number;
  generated_at: string;
  disclaimer: string;
}

export interface SelfEvalVariant {
  type: "single_choice" | "short_answer" | "true_false";
  stem: string;
  options: { key: string; text: string }[];
  answer: string;
  explanation: string;
}

export interface SelfEvalDiagnoseInput {
  question_id?: string | null;
  subject_id?: string | null;
  chapter_id?: string | null;
  knowledge_point_id?: string | null;
  stem?: string | null;
  student_answer?: string;
  correct?: boolean;
  confidence_level: ConfidenceLevel;
  self_note?: string;
  error_tag?: string | null;
}

export interface SelfEvalDiagnoseOut {
  memory?: LearnerMemory | null;
  pseudo_mastery: boolean;
  srs_cap_interval_days?: number | null;
  diagnosis: string;
  probing_question: string;
  variants: SelfEvalVariant[];
  degraded: boolean;
}
