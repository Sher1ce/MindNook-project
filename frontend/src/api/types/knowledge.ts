// 共享类型：knowledge 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
import type { ClassificationResponse } from "./document";
import type { QuestionType } from "./quiz";
import type { UserWord } from "./word";

/** 六档掌握度：知识点接口使用的新契约。 */
export type MasteryStatus = "没接触过" | "见过" | "能跟做" | "能独立做" | "熟练稳定" | "能讲明白";

/** 旧五级理解状态：热力图等尚未迁移的接口仍在用，仅用于兼容读取。 */
export type UnderstandingStatus = "未接触" | "初步理解" | "掌握中" | "基本掌握" | "熟练掌握";

/** 知识点接口可能同时收到新旧两套取值，展示前统一归一化。 */
export type KnowledgePointStatus = MasteryStatus | UnderstandingStatus;

/** 六档掌握度计数（决策 §24）：没接触过 / 见过 / 能跟做 / 能独立做 / 熟练稳定 / 能讲明白。 */
export type MasteryStageCounts = Record<MasteryStatus, number>;

export interface MasterySubjectRow {
  subject_id: string | null;
  subject_name: string;
  total: number;
  counts: MasteryStageCounts;
  ratios: MasteryStageCounts;
  /** 后三档（能独立做及以上）知识点数。 */
  mastered: number;
  /** 近 14 天有证据的知识点数。 */
  changed_recently: number;
}

export interface MasteryOverview {
  subjects: MasterySubjectRow[];
  summary: { total: number; mastered: number; changed_recently: number; pending_learn: number };
}

export interface ErrorTagCount {
  tag: string;
  label: string;
  count: number;
}

export interface KnowledgePrerequisite {
  id: string;
  point_id: string;
  prerequisite_id: string;
  created_at: string;
}

export interface KnowledgePathPoint {
  id: string;
  name: string;
  subject_id: string | null;
  importance: number;
  wrong_count: number;
  understanding_status: MasteryStatus;
  is_weak: boolean;
  progress_percent: number;
}

export interface KnowledgeLearningPath {
  target: KnowledgePathPoint;
  steps: KnowledgePathPoint[];
  truncated: boolean;
}

export interface KnowledgePathRecommendation extends KnowledgePathPoint {
  blocked_weak_count: number;
  blocked_targets: KnowledgePathPoint[];
}

export interface MasteryWeakItem {
  point_id: string;
  name: string;
  subject: string;
  course: string | null;
  stage: MasteryStatus;
  wrong_count: number;
  error_cause_summary: string | null;
  error_tags?: ErrorTagCount[];
  last_at: string | null;
}

export interface MasteryWeakGroup {
  subject_id: string | null;
  subject_name: string;
  /** 该学科真薄弱总数（可能大于 items.length）。 */
  total_weak: number;
  top_error_tags?: ErrorTagCount[];
  items: MasteryWeakItem[];
}

export interface MasteryWeak {
  per_subject: number;
  pending_learn_count: number;
  groups: MasteryWeakGroup[];
}

export interface MasteryMapSubject {
  id: string | null;
  name: string;
  total: number;
  levels: Record<UnderstandingStatus, number>;
}

export interface MasteryMapPoint {
  id: string;
  name: string;
  subject_id: string | null;
  subject_name: string;
  status: UnderstandingStatus;
  evidence_count: number;
  wrong_count: number;
  last_activity_at: string | null;
  heat: 0 | 1 | 2 | 3 | 4;
}

interface MasteryMapWeakPoint {
  id: string;
  name: string;
  subject_name: string;
  status: UnderstandingStatus;
  wrong_count: number;
  reason: string;
}

export interface MasteryMap {
  subjects: MasteryMapSubject[];
  points: MasteryMapPoint[];
  weak: MasteryMapWeakPoint[];
  summary: {
    total: number;
    mastered: number;
    learning: number;
    untouched: number;
    /** Percentage (0–100), null when no graded evidence exists in the last 7 days. */
    accuracy_7d: number | null;
  };
}

export interface EvidenceContext {
  used_hint?: boolean;
  used_answer?: boolean;
  duration_ms?: number;
  difficulty?: "easy" | "medium" | "hard";
  confidence_level?: "solid" | "eliminated" | "guessed";
  self_note?: string;
}

type EvidenceSource = "quiz" | "photo" | "lesson" | "self" | "review" | "variant" | "explain" | "correction";

export interface KnowledgeEvidence {
  id: string;
  user_id?: string;
  knowledge_point_id?: string;
  question_id?: string | null;
  /** 新契约必填；旧后端可能返回 null，展示时按「未判分」兜底。 */
  correct?: boolean | null;
  /** 新契约：是否独立完成（未用提示 / 答案）。 */
  independent?: boolean | null;
  used_hint?: boolean;
  used_answer?: boolean;
  source: EvidenceSource;
  created_at: string;
  /** 新契约题干摘要；兼容后端实际字段 question_summary。 */
  question_stem?: string | null;
  question_summary?: string | null;
  duration_ms?: number | null;
  difficulty?: string | null;
}

/** 「能讲明白」四锚点提交体。 */
export interface ExplainAnchors {
  method: string;
  reason: string;
  boundary: string;
  example: string;
}

export interface ExplainResult {
  ok?: boolean;
  knowledge_point_id?: string;
  understanding_status?: MasteryStatus | UnderstandingStatus;
  evidence_count?: number;
  calibrated?: boolean;
  [key: string]: unknown;
}

export interface KnowledgePoint {
  chapter_id?: string | null;
  chapter_name?: string | null;
  id: string;
  name: string;
  summary: string;
  detail: string;
  importance: number;
  mastery: number;
  /** 六档掌握度；后端并行开发中，旧五级取值也会被展示层归一化。 */
  understanding_status?: KnowledgePointStatus;
  /** 证据条数与校准状态为可选字段，缺失时按旧数据兜底。 */
  evidence_count?: number;
  calibrated?: boolean;
  explained_at?: string | null;
  status_reason?: string | null;
  subject_id: string | null;
  subject_name: string | null;
  wrong_count: number;
  review_count: number;
  document_ids: string[];
  chapter_ids?: string[];
  grouped_records?: { id: string; name: string }[];
  last_activity_at: string | null;
  created_at: string;
}

export interface KpDetail extends KnowledgePoint {
  documents: { id: string; title: string }[];
  questions: { id: string; stem: string; type: QuestionType; wrong_count: number }[];
}

interface CramKnowledgeItem {
  type?: "knowledge_point";
  knowledge_point: KnowledgePoint;
  priority: number;
  mastery: number;
  wrong_count: number;
  importance: number;
  reason: string;
}

interface CramWordItem {
  type: "word";
  word: UserWord;
  priority: number;
  mastery: number;
  reason: string;
}

type CramItem = CramKnowledgeItem | CramWordItem;

export interface CramToday {
  generated_at: string;
  items: CramItem[];
  summary: { total: number; weak: number; critical: number };
}

export interface DocumentSummary {
  summary: string | null;
  status: "none" | "ready" | "failed";
  knowledge_points: KnowledgePoint[];
}

export interface MistakeInput {
  chapter_id?: string | null;
  question_text: string;
  my_answer?: string;
  correct_answer?: string;
  subject_id?: string | null;
  document_id?: string | null;
  image_document_id?: string | null;
}

export interface MistakeResult extends ClassificationResponse {
  good_question_scan?: GoodQuestionScan | null;
  question: { id: string; stem: string; type: QuestionType; answer: string; explanation: string };
  knowledge_points: KnowledgePoint[];
  review_item: { id: string; due_at: string; interval_days: number };
}

export type GoodQuestionCategory = "classic" | "comprehensive" | "trap";

export interface GoodQuestion {
  id: string;
  question_id: string;
  quiz_id: string;
  subject_id: string | null;
  knowledge_point_id: string | null;
  category: GoodQuestionCategory;
  reason: string;
  score: number;
  version: string;
  status: "suggested" | "accepted" | "rejected";
  created_at: string;
  stem: string;
}

export interface GoodQuestionScan {
  scanned: number;
  suggested: number;
  version: string;
  decisions: { question_id: string; outcome: "skipped" | "suggested"; reason: string; id?: string }[];
}

export interface TodayTask {
  id: string;
  title: string;
  entry_url: string;
}

interface TodayCategory {
  count: number;
  estimated_minutes: number;
  entry_url: string;
  items: TodayTask[];
}

export interface TodaySummary {
  date: string;
  generated_at: string;
  total: number;
  estimated_minutes: number;
  reviews: TodayCategory;
  words: TodayCategory;
  knowledge_points: TodayCategory;
  completed: boolean;
}
