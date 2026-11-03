export interface Health {
  status: string;
  version: string;
  llm: { configured: boolean; model: string };
  search: { tavily_configured: boolean };
  embeddings: { mode: "hybrid" | "fts"; model: string };
}
export interface Stats {
  subjects?: number;
  documents: number;
  chunks: number;
  quizzes: number;
  review_due: number;
  cards: number;
}
export interface Document {
  raw_available?: boolean;
  subject_id?: string | null;
  subject_name?: string | null;
  id: string;
  title: string;
  filename: string | null;
  source_type: "pdf" | "docx" | "md" | "txt" | "html" | "url" | "text" | "arxiv" | "image";
  source_url: string | null;
  tags: string[];
  status: "processing" | "ready" | "failed";
  chunk_count: number;
  char_count: number;
  error: string | null;
  created_at: string;
}
export interface OcrPreview {
  text: string;
  line_count: number;
  elapsed_ms: number;
  width: number;
  height: number;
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
  locator: string;
  quote: string;
}
export interface ChatMessage {
  id: string;
  session_id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  created_at: string;
}
export type QuestionType = "single_choice" | "true_false" | "short_answer";
export interface Option {
  key: string;
  text: string;
}
export interface Question {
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
}
export interface QuizSummary {
  id: string;
  title: string;
  created_at: string;
  question_count: number;
  last_score: number | null;
}
export interface QuizResult {
  quiz_id: string;
  score: number;
  correct_count: number;
  total: number;
  results: {
    question_id: string;
    correct: boolean;
    your_answer: string;
    correct_answer: string;
    explanation: string;
    source_quote: string;
  }[];
}
export interface ReviewItem {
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
