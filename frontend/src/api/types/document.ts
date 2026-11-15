// 共享类型：document 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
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
  /** 后端标记索引已过期（内容更新后未重建）；旧数据可能没有该字段。 */
  stale?: boolean;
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
