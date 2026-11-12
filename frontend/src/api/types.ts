export interface KnowledgePack {
  id: string;
  name: string;
  description?: string | null;
  subject_hint?: string | null;
  doc_count?: number;
  installed?: boolean;
  tags?: string[];
}
export interface PackPreview {
  title?: string;
  preview?: string;
  content?: string;
}
export interface PackInstallResult {
  created?: number;
  skipped?: number;
}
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
export interface WritingDimension {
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
export interface Health {
  status: string;
  version: string;
  llm: { configured: boolean; model: string };
  search: { tavily_configured: boolean };
  embeddings: { mode: "hybrid" | "fts"; model: string };
}
export interface Stats {
  knowledge_points?: number;
  subjects?: number;
  documents: number;
  chunks: number;
  quizzes: number;
  review_due: number;
  cards: number;
}
export interface Chapter {
  id: string;
  subject_id: string;
  name: string;
  order_index: number;
  document_count: number;
  knowledge_point_count: number;
}
export interface ClassificationCandidates {
  subjects: { id: string; name: string }[];
  chapters: { id: string; name: string; subject_id: string }[];
  knowledge_points: { id: string; name: string; subject_id: string | null }[];
}
export interface ClassificationSelection {
  subject_id: string | null;
  chapter_id: string | null;
  knowledge_point_ids: string[];
}
export interface Classification extends Partial<ClassificationSelection> {
  auto?: boolean;
  subject_name?: string | null;
  chapter_name?: string | null;
  knowledge_points?: { id: string; name: string }[];
  confidence?: number;
  reason?: string;
  needs_confirmation?: boolean;
  candidates?: ClassificationCandidates;
}
export interface ClassificationResponse {
  classification?: Classification | null;
  needs_confirmation?: boolean;
  candidates?: ClassificationCandidates;
}
export interface Document extends ClassificationResponse {
  warnings?: string[];
  chapter_id?: string | null;
  chapter_name?: string | null;
  summary_status: "none" | "ready" | "failed";
  raw_available?: boolean;
  subject_id?: string | null;
  subject_name?: string | null;
  id: string;
  title: string;
  filename: string | null;
  source_type: "pdf" | "docx" | "md" | "txt" | "html" | "url" | "text" | "arxiv" | "image" | "archive" | "pack";
  source_url: string | null;
  tags: string[];
  status: "processing" | "ready" | "failed";
  chunk_count: number;
  char_count: number;
  error: string | null;
  created_at: string;
}
export interface OcrPreview {
  calibrated?: boolean;
  blocks?: { type: "text" | "code"; text: string }[];
  text: string;
  line_count: number;
  elapsed_ms: number;
  width: number;
  height: number;
}
export interface ArchiveJob {
  id: string;
  subject_id: string;
  subject_name: string;
  status: "queued" | "running" | "ready" | "failed";
  progress: number;
  stage: string;
  doc_count: number;
  chunk_count: number;
  error: string | null;
  document_id: string | null;
  elapsed_ms: number;
  created_at: string;
  updated_at: string;
}
export interface Subject {
  id: string;
  name: string;
  description: string;
  color: string;
  icon: string;
  document_count: number;
  chunk_count: number;
  created_at: string;
}
export interface DocumentDetail extends Document {
  preview: string;
}
export interface ChatSession {
  id: string;
  title: string;
  document_ids: string[];
  created_at: string;
  updated_at: string;
  message_count: number;
}
export interface Citation {
  index: number;
  document_id: string;
  document_title: string;
  locator?: string | null;
  quote: string;
}
/** 流式接口接受的联网策略：off 不联网；auto 由后端按覆盖度判定；fallback 为旧版「联网兜底」取值。 */
export type WebSearchMode = "auto" | "off" | "fallback";
/** 旧版非流式接口仍只接受 off / fallback。 */
export type LegacyWebSearchMode = "off" | "fallback";
export type ResearchMode = "auto" | "material" | "tutor";
export type ResearchStageName = "local_search" | "query_rewrite" | "web_search" | "fetch" | "generate";
export interface ResearchStage {
  stage: ResearchStageName | string;
  detail?: string;
  current?: number;
  total?: number;
  page?: number;
  at?: number;
}
export interface SuggestIngest {
  url: string;
  title?: string;
  domain?: string;
  snippet?: string;
  reason?: string;
  subject_id?: string | null;
  subject_name?: string | null;
}
export interface ResearchMeta {
  web_search_used?: boolean;
  web_searches?: number;
  pages_read?: number;
  coverage?: number;
  skip_reason?: string | null;
  usage_today?: number;
  usage_limit?: number;
  suggest_ingest?: SuggestIngest[];
  /** 后端实际生效的回答模式；旧后端可能不返回。 */
  mode_used?: ResearchMode;
}
/**
 * 「问 AI」随消息提交的页面上下文。只携带 id 与页面标识，不携带正文；
 * 具体校验与去重由后端负责，前端不做假设。
 */
export type ChatContextPage = "library" | "subjects" | "knowledge" | "courses" | "lesson"
  | "english" | "cram" | "chat" | "quiz" | "ocr" | "review" | "cards" | "today" | "papers";
export interface ChatContext {
  page: ChatContextPage;
  subject_id?: string;
  knowledge_point_id?: string;
  question_id?: string;
  course_id?: string;
  lesson_id?: string;
}
export interface SendMessageInput {
  content: string;
  document_ids: string[];
  web_search?: WebSearchMode;
  mode?: ResearchMode;
  context?: ChatContext;
}
export interface LegacySendMessageInput {
  content: string;
  document_ids: string[];
  web_search?: LegacyWebSearchMode;
  mode?: ResearchMode;
  context?: ChatContext;
}
export interface WebCitation {
  index: number;
  title: string;
  url: string;
  domain: string;
  fetched_at: string;
}
export interface ChatMessage {
  saved_targets?: ("note" | "knowledge_point")[];
  id: string;
  session_id: string;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  web_citations?: WebCitation[];
  web_search_used?: boolean;
  web_search_skipped_reason?: string | null;
  /** 研究过程与额度由流式事件补充，历史消息可能没有这些字段。 */
  stages?: ResearchStage[];
  suggest_ingest?: SuggestIngest[];
  web_searches?: number;
  pages_read?: number;
  coverage?: number;
  usage_today?: number;
  usage_limit?: number;
  stream_error?: string;
  /** 回答实际采用的模式（本地发送时记录，或由后端 meta 补全）。 */
  mode_used?: ResearchMode;
  created_at: string;
}
export interface SendMessageResponse {
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  web_search_used?: boolean;
  web_search_skipped_reason?: string | null;
}
export interface ResearchIngestInput {
  url: string;
  subject_id?: string | null;
  tags?: string[];
}
/** 契约是 Document + classification；同时兼容 {document, classification} 包装。 */
export interface ResearchIngestResult extends Partial<Document> {
  document?: Document;
  classification?: Classification | null;
  already_exists?: boolean;
}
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
export interface QuizAttempt extends QuizResult {
  id: string;
  submitted_at: string;
  answers: Record<string, string>;
  snapshot_available: boolean;
}
export interface ReviewItem {
  subject_id: string | null;
  subject_name: string | null;
  consecutive_correct: number;
  reviews_today: number;
  kp_analysis?: string;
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
export interface ReviewAttempt {
  correct: boolean;
  next_due_at: string;
  interval_days: number;
  ease: number;
  status: "learning" | "mastered";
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
export interface WebResult {
  title: string;
  url: string;
  snippet: string;
  score: number;
}
export interface ArxivResult {
  title: string;
  authors: string[];
  summary: string;
  pdf_url: string;
  abs_url: string;
  published: string;
}
/** 六档掌握度：知识点接口使用的新契约。 */
export type MasteryStatus = "没接触过" | "见过" | "能跟做" | "能独立做" | "熟练稳定" | "能讲明白";
/** 旧五级理解状态：热力图等尚未迁移的接口仍在用，仅用于兼容读取。 */
export type UnderstandingStatus = "未接触" | "初步理解" | "掌握中" | "基本掌握" | "熟练掌握";
/** 知识点接口可能同时收到新旧两套取值，展示前统一归一化。 */
export type KnowledgePointStatus = MasteryStatus | UnderstandingStatus;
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
export interface MasteryMapWeakPoint {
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
}
export type EvidenceSource = "quiz" | "photo" | "lesson" | "self" | "review" | "variant" | "explain" | "correction";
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
  last_activity_at: string | null;
  created_at: string;
}
export interface KpDetail extends KnowledgePoint {
  documents: { id: string; title: string }[];
  questions: { id: string; stem: string; type: QuestionType; wrong_count: number }[];
}
export interface CramKnowledgeItem {
  type?: "knowledge_point";
  knowledge_point: KnowledgePoint;
  priority: number;
  mastery: number;
  wrong_count: number;
  importance: number;
  reason: string;
}
export interface CramWordItem {
  type: "word";
  word: UserWord;
  priority: number;
  mastery: number;
  reason: string;
}
export type CramItem = CramKnowledgeItem | CramWordItem;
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
  question: { id: string; stem: string; type: QuestionType; answer: string; explanation: string; kp_analysis: string };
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
export interface TodayCategory {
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

export interface ProfileInsights {
  window_days: number;
  weak_points: { id: string; name: string; mastery: number; wrong_count: number; last_activity_at: string }[];
  recent_mistakes: { question_id: string; stem: string; wrong_count: number; last_activity_at: string }[];
}
export interface PaperContent {
  research_question: string;
  methods: string;
  data_and_experiments: string;
  main_findings: string[];
  limitations: string[];
  reproducibility: string[];
  glossary: { term: string; explanation: string }[];
  key_formulas: { formula: string; explanation: string; variables: string }[];
}
export interface PaperAnalysis {
  id: string;
  document_id: string | null;
  title: string;
  source_url: string;
  subject_id: string | null;
  analysis: PaperContent;
  warnings: string[];
  quiz_id: string | null;
  created_at: string;
}
export interface PaperCheckQuestion {
  type: QuestionType;
  stem: string;
  options: Option[];
  answer: string;
  explanation: string;
  source_document_id: string;
  source_quote: string;
}
export interface PaperChecks {
  questions: PaperCheckQuestion[];
  quiz: Quiz | null;
}

export type CompareFieldKey = "research_question" | "methods" | "data" | "metrics" | "conclusions" | "limitations";
export interface PaperEvidence {
  ref_no: number;
  locator: string;
  quote: string;
}
export interface CompareCell {
  ref_no: number;
  text: string;
  status: "reported" | "missing" | "inferred";
  comparability: "comparable" | "not_comparable" | "unknown";
  reason: string | null;
  evidence: PaperEvidence[];
  metric_context: Record<"metric" | "dataset" | "split" | "task" | "unit" | "direction" | "setting", string> | null;
}
export interface CompareClaim {
  text: string;
  ref_nos: number[];
  evidence: PaperEvidence[];
  kind: "reported" | "inferred";
}
export interface PaperComparison {
  id: string;
  title: string;
  subject_id: string | null;
  created_at: string;
  papers: {
    ref_no: number;
    analysis_id: string;
    document_id: string | null;
    title: string;
    source_url: string;
    source_available: boolean;
    warnings: string[];
    analysis_snapshot: Record<string, unknown>;
  }[];
  rows: { key: CompareFieldKey; label: string; cells: CompareCell[] }[];
  review: { differences: CompareClaim[]; consensus: CompareClaim[]; applicability: CompareClaim[] };
  review_md: string;
  warnings: string[];
  note_document_id: string | null;
}

// ---- 课程生成（S2） ----
// 后端契约见 docs/tasks/T32_course_generation.md；字段按契约定义，缺失时前端兜底。
export type CourseStatus = "draft" | "active" | "completed";
export type LessonStatus = "not_started" | "in_progress" | "completed" | "needs_review";

export interface CourseLesson {
  stable_version?: number;
  progress?: CourseProgress | null;
  id: string;
  course_id?: string;
  order_index: number;
  title: string;
  objectives: string[];
  content_md: string;
  status: LessonStatus;
  quiz_id: string | null;
  estimated_minutes: number | null;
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
  lessons?: CourseLesson[];
  created_at?: string | null;
  updated_at?: string | null;
}

export interface CourseGenerateInput {
  request_id?: string;
  document_ids: string[];
  subject_id?: string | null;
  goal?: string | null;
  duration_hours?: number;
}

/** 课时练习：兼容返回 Quiz 本体、{quiz_id} 或 {quiz, questions} 三种形态。 */export interface CourseExercise {
  quiz_id: string | null;
  quiz: Quiz | null;
  questions: Question[];
}

export interface CourseTutorInput {
  lesson_id: string;
  question: string;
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

export interface LearningTeach {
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

// ---- 今日名言 ----
export type QuoteCategory = "inspiration" | "reflection";
export type QuoteCategoryFilter = QuoteCategory | "all";

export interface Quote {
  id: string;
  text: string;
  author: string;
  source: string;
  category: QuoteCategory;
}

export interface TodayQuote {
  date: string;
  quote: Quote | null;
  favorite: boolean;
}

export interface QuotePreferences {
  quote_enabled: boolean;
  quote_categories: QuoteCategoryFilter;
}

export interface QuoteFavoriteResult {
  quote_id: string;
  favorite: boolean;
}
export type SearchType = "documents" | "knowledge" | "quiz" | "courses" | "events" | "chat";
export interface SearchResult {
  session_id?: string | null;
  type: SearchType;
  id: string;
  title: string;
  snippet: string;
  subject_id: string | null;
  subject_name: string | null;
  understanding_status: string | null;
  quiz_id: string | null;
  kind: string | null;
  created_at: string | null;
}
export interface LearningEventsPage {
  items: LearningEvent[];
  total: number;
}
export interface LearningEventFilters {
  since?: string;
  until?: string;
  kind?: string[];
  knowledge_point_id?: string;
  q?: string;
  offset?: number;
}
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

export interface WeeklyReportStats {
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
export interface RetentionFailedItem {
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

export interface RetentionScheduleInput {
  block_id: string;
  question?: string;
  question_id?: string;
  knowledge_point_id?: string;
  subject_id?: string;
}

/** 错题排期结果；缺少可复测的题目或讲义块时 scheduled=false。 */
export interface RetentionScheduleResult {
  scheduled: boolean;
  reason: "missing_block" | "missing_question" | null;
  event_id: string | null;
  due_at: string | null;
}

/* ------------------------------------------------------------------ *
 * B2：错题三态（pending / corrected / redo_passed）
 * 接口由后端并行开发，状态字段一律按可选处理，缺字段时前端降级展示。
 * ------------------------------------------------------------------ */

export type MistakeStatus = "pending" | "corrected" | "redo_passed";

/** 资料定位：doc + chunk 或物理页；后端提供 url 时前端直接跳转。 */
export interface SourceRef {
  doc_id?: string | null;
  doc_title?: string | null;
  chunk_id?: string | null;
  /** 1 起物理页。 */
  page_no?: number | null;
  url?: string | null;
  label?: string | null;
}

/** 题源引用；kind=manual / quiz_attempt / review_history / learning_event。 */
export interface AttemptRef {
  kind?: string | null;
  id?: string | null;
  question_key?: string | null;
}

export interface MistakeOriginSnapshot {
  stem?: string | null;
  /** 用户原始作答；手录错题时为 my_answer。 */
  answer?: string | null;
  reference_answer?: string | null;
  explanation?: string | null;
  graded?: boolean | null;
  correct?: boolean | null;
  independent?: boolean | null;
  source?: string | null;
  occurred_at?: string | null;
  attempt_key?: string | null;
}

export interface MistakeTransition {
  id?: string | null;
  from?: string | null;
  to?: string | null;
  at?: string | null;
  created_at?: string | null;
  cause?: string | null;
  fix?: string | null;
  note?: string | null;
  rejection_reason?: string | null;
}

export interface MistakeState {
  id: string;
  item_key?: string;
  status?: MistakeStatus | string;
  question_id?: string | null;
  block_id?: string | null;
  question_key?: string | null;
  subject_id?: string | null;
  subject_name?: string | null;
  point_ids?: string[] | null;
  point_names?: string[] | null;
  stem?: string | null;
  cause?: string | null;
  fix?: string | null;
  cycle?: number | null;
  version?: number | null;
  origin_ref?: AttemptRef | null;
  last_attempt_ref?: AttemptRef | null;
  last_wrong_ref?: AttemptRef | null;
  last_wrong_at?: string | null;
  source?: SourceRef | null;
  origin_snapshot?: MistakeOriginSnapshot | null;
  corrected_at?: string | null;
  redo_at?: string | null;
  redone_at?: string | null;
  calibration_reason?: string | null;
  transitions?: MistakeTransition[] | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface MistakeStateList {
  items: MistakeState[];
  total: number;
}

export interface MistakeCorrectionInput {
  cause: string;
  fix: string;
  version: number;
  idempotency_key: string;
}

export interface MistakeCorrectionResult {
  mistake: MistakeState;
  transition_id?: string | null;
}

export interface MistakeRedoVerificationInput {
  attempt_ref: AttemptRef;
  version: number;
  idempotency_key: string;
}

export interface MistakeRedoVerificationResult {
  mistake: MistakeState;
  verified: boolean;
  rejection_reason?: string | null;
  evidence_ids?: string[] | null;
}

/* ------------------------------------------------------------------ *
 * B2：每日任务理由链（GET /learning/plan）
 * 每条任务必须能解释为什么选它；预算与配对字段可能尚未就绪，全部可选。
 * ------------------------------------------------------------------ */

export type PlanTaskKind = "watch" | "practice" | "review" | "redo";

export interface DailyPlanTask {
  id: string;
  kind: PlanTaskKind;
  pair_id?: string | null;
  /** 一句话说明证据缺口 / 到期原因 / 为什么选这份材料这段。 */
  reason?: string | null;
  source?: SourceRef | null;
  target_point?: string | null;
  target_point_name?: string | null;
  point_name?: string | null;
  minutes?: number | null;
  course_id?: string | null;
  lesson_id?: string | null;
  block_id?: string | null;
  subject_id?: string | null;
  question_refs?: AttemptRef[] | null;
  /** basic / guided / variant / mixed。 */
  level?: string | null;
  due_at?: string | null;
  prerequisite_point_ids?: string[] | null;
  task_token?: string | null;
  status?: "pending" | "completed" | string;
  completed?: boolean;
  /** 知识点当前掌握档位（六档）。 */
  stage?: string | null;
  current_stage?: string | null;
  target_stage?: string | null;
  /** 后端标注的越档提示；字符串为具体原因，true 为通用提示。 */
  stage_warning?: string | boolean | null;
  over_stage?: boolean | null;
  stage_exceeded?: boolean | null;
  completed_minutes?: number | null;
}

export interface DailyPlanDeferred {
  candidate_id?: string | null;
  reason_code?: string | null;
  required_minutes?: number | null;
  reason?: string | null;
}

export interface DailyPlan {
  day?: string | null;
  timezone?: string | null;
  minutes_budget?: number | null;
  total_minutes?: number | null;
  completed_minutes?: number | null;
  remaining_minutes?: number | null;
  tasks?: DailyPlanTask[];
  deferred?: DailyPlanDeferred[];
}
