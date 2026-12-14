// 共享类型：course 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
import type { Citation } from "./chat";
import type { Question, Quiz } from "./quiz";

// ---- 课程生成（S2） ----
// 后端契约见 docs/tasks/T32_course_generation.md；字段按契约定义，缺失时前端兜底。
export type CourseStatus = "draft" | "active" | "completed";

export type LessonStatus = "not_started" | "in_progress" | "completed" | "needs_review";

export type CoursePace = "quick" | "standard" | "deep" | "custom" | "adaptive";

export interface CourseFocusConstraints {
  tags: string[];
  notes: string;
  chapter_ids: string[];
}

export interface CourseSpecInput {
  learner_level?: string | null;
  goal_type?: string | null;
  teaching_style?: string | null;
  pace?: CoursePace | null;
  target_lessons?: number | null;
  duration_hours?: number | null;
  focus_constraints?: CourseFocusConstraints;
}

export interface CourseSpec {
  learner_level: string;
  goal_type: string;
  teaching_style: string;
  pace: CoursePace;
  target_lessons: number | null;
  duration_hours: number;
  focus_constraints: CourseFocusConstraints;
}

export type GenerationStatus = "pending" | "researching" | "generating" | "ready" | "failed";

export interface GenerationError {
  code: string;
  message: string;
  retryable: boolean;
}

export interface LessonGeneration {
  lesson_id: string;
  order_index: number;
  status: GenerationStatus;
  attempt: number;
  error: GenerationError | null;
  notice: string | null;
  retryable: boolean;
}

export interface GenerationCounts {
  pending: number;
  researching: number;
  generating: number;
  ready: number;
  failed: number;
}

export interface CourseGenerationSnapshot {
  course_id: string;
  engine_version: 3 | 4;
  generation_version: number;
  counts: GenerationCounts;
  has_active: boolean;
  lessons: LessonGeneration[];
}

export interface CourseGenerationRetryOut {
  generation_version: number;
  lesson: LessonGeneration;
}

export type CourseSpecDraftStatus = "pending" | "creating" | "created" | "expired";

export interface CourseSpecDraft {
  id: string;
  version: number;
  status: CourseSpecDraftStatus;
  title: string | null;
  goal: string | null;
  subject_id: string | null;
  document_ids: string[];
  course_spec: CourseSpecInput | CourseSpec | null;
  course_id: string | null;
}

export interface CourseSpecDraftConfirmInput {
  expected_version: number;
  mode: "custom" | "defaults";
  course_spec?: CourseSpecInput;
}

export interface CourseLectureBlock {
  id: string;
  block_kind: "concept_explain" | "worked_example" | "pitfall_warning" | "micro_check";
  title: string;
  content_md: string;
  order_index: number;
  version: number;
}

export interface CourseBlockRegenerateInput {
  expected_version: number;
  mode: "rewrite" | "expand";
}

export interface CourseLesson {
  stable_version?: number;
  progress?: CourseProgress | null;
  id: string;
  course_id?: string;
  order_index: number;
  title: string;
  chapter?: string | null;
  objectives: string[];
  content_md: string;
  status: LessonStatus;
  quiz_id: string | null;
  estimated_minutes: number | null;
  grounding_mode?: "grounded" | "outline_only" | "exam_reverse" | "hybrid" | "general" | string;
  grounding_notice?: string | null;
  exam_weight?: "high" | "medium" | "low" | string | null;
  question_types?: string[];
  attached_document_ids?: string[];
  generation?: LessonGeneration | null;
  lecture_blocks?: CourseLectureBlock[];
  created_at?: string | null;
}

/** GET /courses/{id}/progress 的返回，字段可能缺席。 */
export interface CourseProgress {
  stable_version?: number;
  course_id?: string;
  total?: number;
  completed?: number;
  in_progress?: number;
  not_started?: number;
  needs_review?: number;
  percent?: number;
  next_lesson?: { id: string; order_index?: number; title?: string; status?: LessonStatus } | null;
  status?: CourseStatus;
  /** 兼容其他命名（列表进度对象）。 */
  completed_lessons?: number;
  total_lessons?: number;
  next_lesson_id?: string | null;
  next_lesson_title?: string | null;
}

export interface Course {
  stable_version?: number;
  engine_version?: 3 | 4;
  generation_version?: number;
  course_spec?: CourseSpec | null;
  id: string;
  title: string;
  description: string | null;
  subject_id: string | null;
  subject_name: string | null;
  goal: string | null;
  status: CourseStatus;
  source_document_ids: string[];
  total_lessons: number;
  completed_lessons: number;
  /** 课程进度百分数（后端 percent 字段，0–100）。 */
  percent?: number | null;
  /** 列表接口的进度也可能是 0–1 比例或对象；统一用 coursePercent() 读。 */
  progress?: number | CourseProgress | null;
  progress_percent?: number | null;
  next_lesson_id?: string | null;
  grounding_mode?: "grounded" | "outline_only" | "exam_reverse" | "hybrid" | "general" | string;
  grounding_notice?: string | null;
  bootstrap_meta?: {
    degraded?: boolean;
    partial_fallback?: boolean;
    general_knowledge?: boolean;
    scope_boundary?: string;
    coverage_gaps?: string[];
  };
  lessons?: CourseLesson[];
  created_at?: string | null;
  updated_at?: string | null;
}

export interface CourseGenerateInput {
  request_id?: string;
  title?: string;
  document_ids: string[];
  subject_id?: string | null;
  goal?: string | null;
  learner_level?: string;
  duration_hours?: number;
  allow_reading_draft?: boolean;
  engine_version?: 3 | 4;
  course_spec?: CourseSpecInput;
}

/** 课时练习：兼容返回 Quiz 本体、{quiz_id} 或 {quiz, questions} 三种形态。 */
export interface CourseExercise {
  quiz_id: string | null;
  quiz: Quiz | null;
  questions: Question[];
}

export interface CourseTutorInput {
  lesson_id: string;
  block_id?: string;
  question: string;
}

export interface CourseDiscussion {
  id: string;
  lesson_id: string;
  block_id: string | null;
  question: string;
  answer: string;
  created_at: string;
}

export interface CourseTutorReply {
  answer: string;
  citations: Citation[];
}

/** start / complete 接口返回的课时状态与最新进度。 */
export interface CourseLessonState {
  stable_version?: number;
  lesson: CourseLesson | null;
  progress: CourseProgress | null;
}

export type BootstrapMode = "outline_only" | "exam_reverse" | "hybrid";

export interface CourseBootstrapInput {
  request_id?: string;
  subject_id?: string | null;
  mode: BootstrapMode;
  title?: string | null;
  textbook_title?: string | null;
  isbn?: string | null;
  toc_text?: string | null;
  exam_text?: string | null;
  document_ids?: string[];
  goal?: string | null;
  duration_hours?: number;
}

export interface CourseBootstrapOut extends Course {
  mode: string;
  scope_boundary: string;
  coverage_gaps: string[];
  created_knowledge_points: { id: string; name: string; lesson_id: string; importance: number }[];
}

export interface AttachMaterialOut {
  course_id: string;
  lesson: CourseLesson;
  course_grounding_mode: string;
  attached_document_ids: string[];
  upgraded_blocks: number;
}

export type SlopeTransferKind = "slope_sign" | "slope_value";

export interface SlopeTransferBoardConfig {
  id: "calculus_tangent";
  function?: "square";
  initial_x?: number;
  min_x?: number;
  max_x?: number;
  step?: number;
  [key: string]: unknown;
}

export interface SlopeTransferStartOut {
  transfer_token: string;
  kind: SlopeTransferKind;
  prediction: {
    prompt?: string;
    stem?: string;
    options?: { key: string; text: string }[];
  };
  board: SlopeTransferBoardConfig;
  question: {
    stem: string;
    options: { key: string; text: string }[];
  };
  evidence_eligible: boolean;
}

export interface SlopeTransferAttemptIn {
  transfer_token: string;
  answer: string;
  used_hint?: boolean;
  used_answer?: boolean;
  self_reported_guess?: boolean;
}

export interface SlopeTransferAttemptOut {
  correct: boolean;
  evidence_recorded: boolean;
  source_document_id?: string | null;
  source_locator?: string | null;
  feedback?: string | null;
}
