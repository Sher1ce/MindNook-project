// 共享类型：search 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
import type { LearningEvent } from "./learning";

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
