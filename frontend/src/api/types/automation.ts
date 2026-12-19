// 共享类型：S3pro 轻量化自动化域（微课提议、备课草稿、考期策略、24h 复测、跃迁反馈、事件流）。
// 统一由 ../types（barrel）对外导出；所有字段均兼容旧后端优雅降级。

export type TeachingSuggestionKind = "micro_lesson" | "course_draft" | "retest" | "exam_sprint" | string;

export type TeachingSuggestionStatus = "pending" | "accepted" | "dismissed" | string;

export interface MicroLessonProposal {
  id?: string;
  suggestion_id?: string;
  title: string;
  knowledge_point_name?: string | null;
  subject_id?: string | null;
  subject_name?: string | null;
  reason?: string | null;
  diagnose_minutes?: number | null;
  explain_minutes?: number | null;
  verify_minutes?: number | null;
  total_minutes?: number | null;
  course_id?: string | null;
  lesson_id?: string | null;
  session_id?: string | null;
  action_href?: string | null;
  status?: TeachingSuggestionStatus;
}

export interface CourseDraftSuggestion {
  id: string;
  suggestion_id?: string;
  title: string;
  subject_id?: string | null;
  subject_name?: string | null;
  document_id?: string | null;
  document_title?: string | null;
  course_id?: string | null;
  lesson_count?: number | null;
  estimated_minutes?: number | null;
  reason?: string | null;
  action_href?: string | null;
  status?: TeachingSuggestionStatus;
  created_at?: string | null;
}

export interface TeachingSuggestion {
  id: string;
  kind: TeachingSuggestionKind;
  title: string;
  summary?: string | null;
  reason?: string | null;
  status: TeachingSuggestionStatus;
  subject_id?: string | null;
  subject_name?: string | null;
  document_id?: string | null;
  document_title?: string | null;
  course_id?: string | null;
  lesson_id?: string | null;
  lesson_count?: number | null;
  action_href?: string | null;
  payload?: Record<string, unknown> | null;
  created_at?: string | null;
}

export interface TeachingSuggestionActionResult {
  draft_id?: string;
  ok?: boolean;
  id?: string;
  status?: TeachingSuggestionStatus;
  course_id?: string | null;
  lesson_id?: string | null;
  session_id?: string | null;
  action_href?: string | null;
  route?: string | null;
}

export type ExamPolicyMode = "normal" | "sprint" | "auto";

export interface ExamPolicyState {
  subject_id: string;
  subject_name?: string | null;
  days_left?: number | null;
  sprint_active: boolean;
  policy_mode?: ExamPolicyMode | string | null;
  ranking_mode?: "normal" | "exam_sprint" | string | null;
  exam_date?: string | null;
  message?: string | null;
}

export interface ExamPolicyUpdateInput {
  mode?: ExamPolicyMode;
  sprint_enabled?: boolean;
  ranking_mode?: "normal" | "exam_sprint";
}

export interface AutoRetestScheduled {
  retest_id?: string | null;
  scheduled?: boolean;
  due_at?: string | null;
  delay_hours?: number | null;
  label?: string | null;
  knowledge_point_name?: string | null;
}

export interface RetestItem {
  id: string;
  subject_id?: string | null;
  subject_name?: string | null;
  question_id?: string | null;
  knowledge_point_id?: string | null;
  knowledge_point_name?: string | null;
  title?: string | null;
  stem?: string | null;
  status: "pending" | "due" | "started" | "completed" | string;
  due_at?: string | null;
  created_at?: string | null;
}

export interface RetestStartResult {
  ok?: boolean;
  id?: string;
  retest_id?: string;
  status?: string;
  route?: string | null;
  action_href?: string | null;
  review_item_id?: string | null;
}

export interface ReviewMasteryTransition {
  promoted?: boolean;
  before?: string;
  after?: string;
  from_level?: number | string | null;
  to_level?: number | string | null;
  from_label?: string | null;
  to_label?: string | null;
  knowledge_point_id?: string | null;
  knowledge_point_name?: string | null;
  reason?: string | null;
}

export interface ArchiveSessionNoteInput {
  reason?: "session_switch" | "session_end" | "manual" | string;
  force?: boolean;
}

export interface ArchiveSessionNoteResult {
  ok?: boolean;
  created?: boolean;
  skipped?: boolean;
  skip_reason?: string | null;
  note_id?: string | null;
  pending_auto_draft_count?: number | null;
}

export interface HomeAutomationSummary {
  event_cursor?: number;
  due_retests?: RetestItem[];
  course_drafts?: CourseDraftSuggestion[];
  exam_sprint?: ExamPolicyState | null;
  due_retest_count?: number;
  pending_auto_draft_count?: number;
}

export interface AutomationEvent {
  id: string;
  seq?: string | number | null;
  type: string;
  payload?: Record<string, unknown>;
  created_at?: string | null;
}
