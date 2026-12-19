// 共享类型：quiz 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
import type { Citation } from "./chat";

export type QuestionType = "single_choice" | "true_false" | "short_answer" | "calculation";

export interface Option {
  key: string;
  text: string;
}

export interface Question {
  subject_id?: string | null;
  chapter_id?: string | null;
  chapter_name?: string | null;
  knowledge_points?: { id: string; name: string }[];
  id: string;
  ordinal: number;
  type: QuestionType;
  stem: string;
  options: Option[];
  source_document_id: string;
  source_quote: string;
}

export interface Quiz {
  id: string;
  title: string;
  created_at: string;
  /** summative 且未开考时后端不返回题目；客户端 normalizeQuiz 统一补成 []，以 question_count 为准。 */
  questions: Question[];
  /** summative 时后端给的是考试进度而非旧版作答，客户端归一化为 null（由考试会话自行恢复）。 */
  last_attempt: QuizAttempt | null;
  activity_kind?: "practice" | "summative" | string;
  question_count?: number;
  active_attempt_id?: string | null;
}

export interface QuizSummary {
  id: string;
  title: string;
  created_at: string;
  question_count: number;
  last_score: number | null;
}

export interface QuestionVariant {
  id: string;
  quiz_id: string;
  original_question_id: string;
  question: Question;
  last_attempt: QuizAttempt | null;
}

export type LessonGuidanceAction = "review_concept" | "worked_example" | "transfer_practice" | "continue";

export interface LessonGuidance {
  action: LessonGuidanceAction;
  question_id?: string | null;
}

export interface QuizResult {
  auto_retest_scheduled?: import("./automation").AutoRetestScheduled | null;
  mastery_transition?: import("./automation").ReviewMasteryTransition | null;
  quiz_id: string;
  score: number;
  correct_count: number | null;
  total: number;
  attempt_id?: string;
  graded_count?: number;
  pending_count?: number;
  lesson_guidance?: LessonGuidance | null;
  results: {
    question_id: string;
    correct: boolean;
    your_answer: string;
    my_answer: string;
    score: number | null;
    grading_status?: "graded" | "pending";
    reference_answer?: string;
    answer_source?: "official" | "ai" | "none" | "user" | "builtin";
    reference_citations?: Citation[];
    reference_steps?: string[];
    reference_confidence?: "high" | "medium" | "low";
    reference_warnings?: string[];
    correct_answer: string;
    explanation: string;
    source_quote: string | null;
  }[];
}

interface QuizAttempt extends QuizResult {
  id: string;
  submitted_at: string;
  answers: Record<string, string>;
  snapshot_available: boolean;
}

/* ---------------- 考试模式（服务端权威计时 / 草稿 / 封卷） ---------------- */
export type ExamTimingChoice = "suggested" | "custom" | "strict";
export type ExamStatus = "in_progress" | "submitted" | "expired" | "closed" | string;
export type ExamGradingStatus = "graded" | "pending" | "unanswered";

export interface ExamEstimate {
  suggested_seconds: number;
  basis: { type: string; difficulty: string | null; count: number; per_question_seconds: number; note?: string | null }[];
  buffer_seconds: number;
  duration_rule_version: number;
}

export type ExamStartInput =
  | { timing_choice: "suggested" }
  | { timing_choice: "custom" | "strict"; time_limit_seconds: number };

export interface ExamAnswerInput {
  question_id: string;
  answer: string;
  used_hint?: boolean;
  used_answer?: boolean;
}

export interface ExamResultItem {
  question_id: string;
  your_answer?: string;
  grading_status: ExamGradingStatus;
  correct: boolean | null;
  score: number | null;
  correct_answer?: string;
  explanation?: string;
  source_quote?: string | null;
  reference_answer?: string;
  reference_steps?: string[];
}

/** 进行中进度（active 接口不含 questions / draft）；封卷后附带结果字段。 */
export interface ExamProgress {
  quiz_id: string;
  attempt_id: string;
  status: ExamStatus;
  mode?: "normal" | "strict";
  timing_choice?: ExamTimingChoice | null;
  time_limit_seconds?: number | null;
  started_at: string;
  deadline_at: string | null;
  submitted_at?: string | null;
  server_now: string;
  elapsed_seconds: number;
  remaining_seconds: number | null;
  draft_revision: number;
  draft?: Record<string, string>;
  questions?: Pick<Question, "id" | "ordinal" | "type" | "stem" | "options">[];
  locks?: { ask: boolean; visualization: boolean };
  submitted_mode?: "manual" | "timeout" | string | null;
  grading_state?: "complete" | "pending" | "partial" | string | null;
  score?: number | null;
  total?: number;
  correct_count?: number;
  wrong_count?: number;
  unanswered_count?: number;
  answered_count?: number;
  graded_count?: number;
  pending_count?: number;
  accuracy?: number | null;
  timeout_unanswered?: number;
  message?: string | null;
  results?: ExamResultItem[];
  late_payload_ignored?: boolean;
}
