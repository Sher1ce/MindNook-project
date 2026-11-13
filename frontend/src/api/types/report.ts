// 共享类型：report 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
import type { UnderstandingStatus } from "./knowledge";
import type { LearningWeakPoint } from "./learning";

export interface LearningReport {
  markdown: string;
  filename: string;
  stats: {
    since: string;
    until: string;
    learning_days: number;
    learned_blocks: number;
    answered: number;
    correct: number;
    wrong: number;
    pending: number;
    accuracy: number | null;
    duration_ms: number;
    new_knowledge_points: number;
    confirmed_drafts: number;
    status_distribution: Record<UnderstandingStatus, number>;
    practice_by_knowledge: { knowledge_point_id: string | null; name: string; questions: number; wrong: number }[];
  };
}

export interface LearningSuggestion {
  subject_id: string;
  subject_name: string;
  course_id: string;
  lesson_id: string;
  lesson_title: string;
  block_id: string | null;
  reason: string;
  kind: "weak_point" | "continue" | "new";
}

interface WeeklyReportStats {
  has_records: boolean;
  learning_days: number;
  learned_blocks: number;
  answered: number;
  correct: number;
  wrong: number;
  pending: number;
  accuracy: number | null;
  check_count: number;
  check_graded: number;
  check_passed: number;
  check_pass_rate: number | null;
  retention_count: number;
  retention_graded: number;
  retention_passed: number;
  retention_pass_rate: number | null;
  weak_points: (LearningWeakPoint & { subject_id: string })[];
}

export interface LearningWeeklyReport {
  markdown: string;
  stats: WeeklyReportStats & {
    since: string;
    until: string;
    previous_accuracy: number | null;
    accuracy_change: number | null;
    subjects: (WeeklyReportStats & { subject_id: string; subject_name: string })[];
  };
  highlights: string[];
  next_steps: string[];
}

/** 待复测题目；与 GET /retention/due 的返回一致。 */
export interface RetentionDueItem {
  event_id: string;
  block_id: string;
  question: string;
  due_at: string;
}

/** 近 7 天未通过的复测记录。 */
interface RetentionFailedItem {
  event_id: string;
  question: string;
  due_at: string | null;
}

export interface RetentionSummary {
  due_today: number;
  scheduled_total: number;
  /** 近 7 天复测通过率（百分比，0–100）；没有已判定结果时为空。 */
  passed_rate_7d: number | null;
  failed_recent: RetentionFailedItem[];
}

export interface RetentionAnswer {
  correct: boolean;
  feedback: string;
}

/** 错题排期结果；缺少可复测的题目或讲义块时 scheduled=false。 */
export interface RetentionScheduleResult {
  scheduled: boolean;
  reason: "missing_block" | "missing_question" | null;
  event_id: string | null;
  due_at: string | null;
}
