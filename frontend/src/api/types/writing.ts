// 共享类型：writing 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
export type WritingType = "essay" | "translation" | "sentence";

export type WritingLevel = "cet4" | "cet6";

export interface WritingTask {
  id: string;
  type: WritingType;
  level: WritingLevel;
  prompt: string;
  direction: "zh2en" | "en2zh";
  tips?: string | null;
  reference: string | null;
  source: "ai" | "user";
  created_at: string;
}

interface WritingDimension {
  name: string;
  score: number;
  max: number;
  comment: string;
}

export interface WritingReport {
  id: string;
  task: WritingTask | null;
  score: number;
  max_score: number;
  band: string;
  band_desc: string;
  dimensions: WritingDimension[];
  overall: string;
  sentence_fixes: { original: string; issue: string; suggestion: string }[];
  upgrades: { original: string; better: string; note: string }[];
  reference: string;
  content: string;
  word_count: number;
  created_at: string;
}

export interface WritingSubmission {
  id: string;
  task_id?: string | null;
  task_prompt?: string | null;
  task_type: WritingType;
  level: WritingLevel;
  score: number;
  band: string;
  word_count: number;
  created_at: string;
}

export interface WritingStats {
  total: number;
  avg_score: number;
  by_type: Record<WritingType, number>;
  trend: { date: string; score: number }[];
}
