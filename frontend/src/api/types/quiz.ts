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
  kp_analysis?: string;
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
  questions: Question[];
  last_attempt: QuizAttempt | null;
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

export interface QuizResult {
  quiz_id: string;
  score: number;
  correct_count: number | null;
  total: number;
  attempt_id?: string;
  graded_count?: number;
  pending_count?: number;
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
