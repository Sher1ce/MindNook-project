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

export interface LLMConfig {
  can_edit?: boolean;
  configured: boolean;
  api_key_masked: string;
  base_url: string;
  model: string;
  fast_model?: string;
  vision_enabled: boolean;
  vision_model: string;
  tavily_configured: boolean;
  tavily_key_masked: string;
  data_dir: string;
}

export interface LLMConfigUpdate {
  api_key?: string | null;
  clear_api_key?: boolean;
  base_url: string;
  model: string;
  fast_model?: string;
  vision_enabled: boolean;
  tavily_api_key?: string | null;
  clear_tavily_key?: boolean;
}

export interface TrialStatus {
  active: boolean;
  expired: boolean;
  expires_at?: string | null;
  days_left?: number | null;
  label?: string | null;
}
