// 共享类型：review 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
import type { Option, QuestionType } from "./quiz";
import type { ReviewMasteryTransition } from "./automation";

export interface ReviewItem {
  subject_id: string | null;
  subject_name: string | null;
  consecutive_correct: number;
  reviews_today: number;
  knowledge_points?: { id: string; name: string }[];
  id: string;
  question_id: string;
  document_id: string;
  stem: string;
  type: QuestionType;
  options: Option[];
  correct_answer: string;
  explanation: string;
  wrong_count: number;
  interval_days: number;
  ease: number;
  due_at: string;
  status: "learning" | "mastered";
}

export interface ReviewStats {
  due_today: number;
  total: number;
  mastered: number;
  by_subject: ReviewSubject[];
  reviewed_today: number;
  quota: number;
}

export interface ReviewSubject {
  id: string | null;
  name: string;
  due_today: number;
}

export interface ReviewHistory {
  id: string;
  answer: string;
  correct: boolean;
  quality: number | null;
  interval_days: number;
  due_at: string;
  status: "learning" | "mastered";
  created_at: string;
}

export type ReviewErrorCause = "concept" | "step" | "condition" | "method" | "calculation";

export interface ReviewAttempt {
  correct: boolean;
  consecutive_correct?: number;
  next_due_at: string;
  interval_days: number;
  ease: number;
  status: "learning" | "mastered";
  attempt_ref?: { kind: string; id: string; question_key?: string } | null;
  evidence_recorded?: boolean | null;
  independent_count?: number | null;
  source_document_id?: string | null;
  source_locator?: string | null;
  error_cause?: ReviewErrorCause | string | null;
  mastery_transition?: ReviewMasteryTransition | null;
}

export interface Card {
  id: string;
  front: string;
  back: string;
  tags: string[];
  source_document_id: string;
  source_quote: string;
  created_at: string;
}
