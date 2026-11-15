// 共享类型：Q1 单词目标与两阶段会话（决策 §17 / q1-word-plan-design）。统一由 ../types 导出。
export type WordRating = "known" | "fuzzy" | "forgot";
export type WordGroupState = "not_started" | "in_progress" | "completed" | string;

export interface WordGoal {
  id: string;
  book: string;
  target_per_week: number;
  start_date?: string | null;
  deadline?: string | null;
  status?: string;
}

export interface WordPlanWord {
  word_id: string;
  word: string;
  phonetic?: string | null;
  translation: string[];
  examples?: { en: string; zh?: string | null }[];
}

export interface WordPlanGroup {
  index: number;
  words: WordPlanWord[];
  state: WordGroupState;
  session_id?: string | null;
  accuracy?: number | null;
}

export interface WordStageQuiz { id: string; week_start?: string | null; status?: string; session_id?: string | null }

export interface WordPlan {
  goal: WordGoal;
  date?: string;
  daily_quota: number;
  done: { words_done: number; groups_done: number };
  groups: WordPlanGroup[];
  stage_quiz?: WordStageQuiz | null;
}

export interface WordQuestionOption { key: string; text: string }
export interface WordQuestion { word_id: string; stem: string; options: WordQuestionOption[] }

export interface WordSessionWord extends WordPlanWord { rating?: WordRating | null }

export interface WordSessionSummary {
  session_id: string;
  words_done: number;
  tested: number;
  correct_count: number;
  wrong_words: { word_id: string; word: string }[];
  accuracy: number;
}

export interface WordSession {
  id: string;
  goal_id: string;
  date?: string;
  group_index: number;
  kind: "group" | "stage_quiz" | string;
  stage: "flashcard" | "choice" | "finished";
  words: WordSessionWord[];
  questions: WordQuestion[];
  answers: { word_id: string; option: string; correct?: boolean }[];
  summary?: WordSessionSummary | null;
}

export interface WordAnswerResult {
  correct: boolean;
  correct_option?: string;
  evidence_id?: string | null;
  next_due_at?: string | null;
}
