import type { VizTeachExtensionV1 } from "../../components/visualization/spec";
// 共享类型：learning 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
import type { Course, CourseLesson } from "./course";
import type { Subject } from "./document";

// ---- 学习闭环 ----
export interface LearningAssistantStyle {
  detail?: string;
  answer_policy?: string;
  practice_mode?: string;
  [key: string]: unknown;
}

/** 学科助教人设卡片；PUT 为部分更新。 */
export interface LearningAssistant {
  subject_id: string;
  persona: string;
  style: LearningAssistantStyle;
  contract: string;
  version: number;
  updated_at?: string | null;
}

export interface LearningBlockSummary {
  id: string;
  title: string;
  order_index: number;
  has_teaching: boolean;
}

export interface LearningProgress {
  done: number;
  total: number;
}

/** GET /learning/start 的可学习入口。 */
export interface LearningStart {
  subject: Subject;
  course: Course | null;
  lesson: CourseLesson | null;
  assistant: LearningAssistant | null;
  blocks: LearningBlockSummary[];
  progress: LearningProgress;
}

/** 题目结构以接口实际返回为准，展示前统一做兼容归一化。 */
export interface LearningQuestion {
  id: string;
  stem: string;
  type: string;
  options?: unknown;
}

export type LearningDepth = "concise" | "standard" | "deep" | "auto";

export type LearningStyle = "default" | "analogy_first" | "example_first" | "formal_first";

export interface LearningCheckpoint {
  id: string;
  /** 讲义按空行分段后的段号，包含标题，从 1 开始。 */
  after_paragraph?: number;
  prompt: string;
  hint?: string;
  options?: unknown;
}

export interface LearningCheckpointResult {
  correct?: boolean | null;
  feedback?: string;
  hint?: string;
}

export interface LearningRemedy {
  type?: string;
  advice?: string;
  next_action?: string;
}

export interface LearningTeach extends Partial<VizTeachExtensionV1> {
  block_id?: string;
  lecture_md: string;
  questions: LearningQuestion[];
  depth?: LearningDepth;
  style?: LearningStyle;
  checkpoints?: LearningCheckpoint[];
  used_analogies?: { id: string; concept: string }[];
}

/** 旧版讲义块接口，teach 暂不可用时用于读取已生成内容。 */
export interface LearningBlockDetail {
  id: string;
  course_id?: string;
  lesson_id?: string;
  order_index?: number;
  title: string;
  content_md: string;
  questions?: unknown;
  [key: string]: unknown;
}

export interface LearningSubmitInput {
  answer: string;
  question_id?: string | null;
  used_hint: boolean;
  duration_ms: number;
  idempotency_key: string;
}

export interface LearningSubmitResult {
  correct: boolean | null;
  feedback: string;
  explanation?: string | null;
  reason?: string | null;
  pitfall?: string | null;
  event_id?: string | null;
  next_block_id?: string | null;
  remedy?: LearningRemedy | null;
}

export interface LearningEvent {
  id: string;
  subject_id: string | null;
  kind: string;
  knowledge_point_id: string | null;
  block_id: string | null;
  question_id: string | null;
  correct: boolean | null;
  score: number | null;
  duration_ms: number | null;
  detail: Record<string, unknown>;
  idempotency_key: string | null;
  created_at: string;
}

/** 归纳师草稿：确认前只存在于待整理面板，不写入知识点。 */
export type LearningDraftStatus = "draft" | "confirmed" | "rejected";

export interface LearningDraft {
  id: string;
  name: string;
  essence: string;
  pitfall: string;
  source_block_id: string | null;
  status?: LearningDraftStatus;
  created_at?: string;
}

export interface LearningDraftsConfirmation {
  confirmed: number;
}

export interface LearningSummarizeResult {
  drafts: LearningDraft[];
  note_md: string;
  cached: boolean;
}

export interface LearningDraftDecision {
  draft_id: string;
  status: string;
  knowledge_point_id?: string | null;
  created?: boolean;
}

export interface LearningWeakPoint {
  knowledge_point_id: string;
  name: string;
  understanding_status: string;
  wrong: number;
  mastery: number;
}

export interface LearningDailyInsight {
  date: string;
  learned_blocks: number;
  answered: number;
  correct: number;
  duration_minutes: number;
  summary: string;
  suggestion: string;
  weak_points: LearningWeakPoint[];
}

export interface LearningWeeklyInsight {
  days_active: number;
  events: number;
  accuracy: number;
  weak_points: LearningWeakPoint[];
  summary: string;
  suggestion: string;
}
