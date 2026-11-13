// 共享类型：word 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
/** 例句由后端按需生成；source 缺失时也能正常展示。 */
export interface WordExample {
  en: string;
  zh: string;
  source?: "dictionary" | "llm";
}

export interface WordEntry {
  word: string;
  phonetic: string;
  phonetic_uk?: string;
  phonetic_us?: string;
  pos: string;
  translation: string[];
  definition: string[];
  levels: string[];
  in_wordbook: boolean;
  examples?: WordExample[];
}

export interface UserWord {
  word: string;
  phonetic: string;
  phonetic_uk?: string;
  phonetic_us?: string;
  examples?: WordExample[];
  translation: string[];
  status: "new" | "learning" | "mastered";
  interval_days: number;
  ease: number;
  due_at: string;
  review_count: number;
  correct_count: number;
  wrong_count: number;
  mastery: number;
  added_at: string;
}

export interface WordbookStats {
  total: number;
  due_today: number;
  new_today: number;
  mastered: number;
  cet4_total: number;
  cet6_total: number;
}

export interface TodayWord {
  word: WordEntry;
  user_word: UserWord | null;
  mode: "new" | "review";
}

export interface WordLookupResult {
  local: WordEntry | null;
  web: { title: string; url: string; snippet: string }[];
}

export interface WordReviewResult {
  next_due_at: string;
  interval_days: number;
  ease: number;
  status: UserWord["status"];
  mastery: number;
}

export interface WordExamplesResult {
  word: string;
  examples: WordExample[];
  cached: boolean;
}

export interface LearnerProfile {
  goal: "期末" | "四六级" | "考研";
  level: string;
  preference: "先思路" | "直接答案";
  daily_minutes: number;
}
