// 共享类型：common 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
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
