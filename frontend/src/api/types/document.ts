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

export interface CourseRecommendation {
  document_id: string;
  course_id: string | null;
  lesson_id: string | null;
  confidence: number;
  reason: string;
  course_title?: string | null;
  lesson_title?: string | null;
}

export interface Classification extends Partial<ClassificationSelection> {
  auto?: boolean;
  subject_name?: string | null;
  chapter_name?: string | null;
  knowledge_points?: { id: string; name: string }[];
  confidence?: number;
  reason?: string;
  needs_confirmation?: boolean;
  degraded?: boolean;
  candidates?: ClassificationCandidates;
  course_recommendation?: CourseRecommendation | null;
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
  source_type: "pdf" | "docx" | "pptx" | "md" | "txt" | "html" | "url" | "text" | "arxiv" | "image" | "archive" | "pack";
  source_url: string | null;
  tags: string[];
  status: "processing" | "ready" | "failed";
  chunk_count: number;
  char_count: number;
  error: string | null;
  /** 后端标记索引已过期（内容更新后未重建）；旧数据可能没有该字段。 */
  stale?: boolean;
  ocr_status?: string;
  total_pages?: number;
  indexed_pages?: number;
  pending_pages?: number[];
  doc_role?: string | null;
  superseded_by?: string | null;
  folded_count?: number;
  created_at: string;
}

export interface DuplicatePair {
  left_id: string;
  right_id: string;
  exact_match: boolean;
  jaccard_similarity: number;
  sequence_similarity: number;
  left_coverage: number;
  right_coverage: number;
  recommended_primary_id: string;
}

export interface DuplicateCluster {
  document_ids: string[];
  recommended_primary_id: string;
}

export interface DuplicateCandidates {
  pairs: DuplicatePair[];
  clusters: DuplicateCluster[];
}

export interface ErrataPatch {
  locator: string;
  original: string;
  correction: string;
}

export interface ErrataFinding extends ErrataPatch {
  reason: string;
}

export interface DocumentAssistantAnalyze {
  suggested_title: string | null;
  suggested_role: string | null;
  errata_findings: ErrataFinding[];
  layout_summary: string;
  base_hash: string;
  degraded: boolean;
}

export interface DocumentAssistantApply {
  document: Document;
  version_id: string | null;
  base_hash: string;
}

export interface AutoOrganizeDocSuggestion {
  document_id: string;
  current_title: string;
  suggested_title: string | null;
  suggested_role: string | null;
  base_hash: string;
  errata: ErrataFinding[];
  warnings: string[];
  degraded: boolean;
}

export interface AutoOrganizePreviewOut {
  duplicate_groups: DuplicateCluster[];
  doc_suggestions: AutoOrganizeDocSuggestion[];
  total_candidates: number;
}

export interface AutoOrganizeApplyItem {
  document_id: string;
  base_hash: string;
  suggested_title: string | null;
  apply_title: boolean;
  errata_indices: number[];
}

export interface AutoOrganizeApplyOut {
  merged_groups: number;
  folded_documents: number;
  fixed_documents: number;
  applied_errata_count: number;
  skipped: string[];
}

/** GET /documents/scopes 的一项：后端按现有事实反推的课程/讲次归属（不落库）。 */
export interface DocumentScope {
  document_id: string;
  course_id: string | null;
  lesson_id: string | null;
  /** 0–1，越低越可能是猜的；reason 说明依据。 */
  confidence: number;
  reason: "course_source" | "lesson_marker" | "title_match" | "chapter_marker" | "chapter_match"
    | "ambiguous" | "unidentified" | "no_subject" | "subject_mismatch" | string;
}

export type OcrMode = "fast" | "vision";

export type ParseQueueStatus = "queued" | "processing" | "failed" | "ready";

export interface ParseQueueItem {
  document_id: string;
  title: string;
  filename: string | null;
  size_bytes: number | null;
  status: ParseQueueStatus;
  position: number | null;
  error: string | null;
  updated_at: string;
}

export interface ParseQueueOut {
  concurrency: number;
  items: ParseQueueItem[];
}

export interface OcrCapabilities {
  vision_available: boolean;
  vision_model: string | null;
}

export interface OcrPreview {
  calibrated?: boolean;
  blocks?: { type: "text" | "code"; text: string }[];
  text: string;
  line_count: number;
  elapsed_ms: number;
  width: number;
  height: number;
  mode_used?: OcrMode;
  avg_confidence?: number | null;
  low_confidence?: boolean;
  vision_available?: boolean;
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
  notebook_mode?: "study" | "project";
  document_count: number;
  chunk_count: number;
  created_at: string;
}

export interface DocumentDetail extends Document {
  preview: string;
  /** Q4 清洗层：老数据没有 content_clean 时为 false。 */
  has_clean?: boolean;
  /** 清洗统计（干净正文的删减计数与未识别字形位置）；老数据可能为 null。 */
  clean_stats?: {
    removed_emoji?: number;
    removed_decor?: number;
    removed_headers?: number;
    unknown_glyphs?: number;
    chars_before?: number;
    chars_after?: number;
    unknown_positions?: { page?: number; line?: number; column?: number; glyph?: string }[];
  } | null;
}

export interface UploadInspectResult {
  filename: string;
  size_bytes: number;
  page_count: number | null;
  large_warning: boolean;
  needs_split: boolean;
  exceeds_single_limit: boolean;
  recommended_parts: number;
  estimated_minutes: number;
  warning: string | null;
}

export interface DocumentBBox {
  page: number;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface DocumentContextChunk {
  chunk_id: string;
  ordinal: number;
  locator: string | null;
  page: number | null;
  text: string;
  target: boolean;
  highlight?: { start: number; end: number } | null;
}

export interface DocumentContextOut {
  document_id: string;
  chunks: DocumentContextChunk[];
  has_pdf?: boolean;
  pdf_url?: string | null;
  bboxes?: DocumentBBox[];
}

export interface UploadSplitResult {
  parts: Document[];
  total_pages: number;
  split_count: number;
}
