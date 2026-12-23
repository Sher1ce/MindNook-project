// API 客户端：documents 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { ApiError, checkDocumentImport, id, json, remove, request } from "./core";
import type { ArchiveJob, AutoOrganizeApplyItem, AutoOrganizeApplyOut, AutoOrganizePreviewOut, Chapter, Classification, ClassificationSelection, Document, DocumentAssistantAnalyze, DocumentAssistantApply, DocumentContextOut, DocumentDetail, DocumentScope, DuplicateCandidates, ErrataPatch, OcrCapabilities, OcrMode, OcrPreview, ParseQueueOut, Question, Subject, UploadInspectResult, UploadSplitResult } from "../types";
import { registerSubjectColors } from "../../utils/colors";

export const documentRawUrl = (key: string) => `/api/documents/${id(key)}/raw`;

export async function documentPageImageBlob(documentId: string, pageNumber: number): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(`/api/documents/${id(documentId)}/pages/${pageNumber}/image`, {
      credentials: "same-origin",
    });
  } catch (cause) {
    throw new ApiError("加载 PDF 原图失败，请检查后端服务是否已启动。", 0, { cause });
  }
  if (!response.ok) {
    const error: { detail?: unknown } | null = await response.json().catch(() => null);
    const detail = typeof error?.detail === "string" ? error.detail : `请求失败（${response.status}）`;
    throw new ApiError(`加载 PDF 原图失败：${detail}`, response.status);
  }
  return response.blob();
}

export const archiveMarkdownUrl = (key: string) => `/api/archive/jobs/${id(key)}/markdown`;

export const startSubjectArchive = (subjectId: string, maxBatches?: number) =>
  request<ArchiveJob>(`/subjects/${id(subjectId)}/archive`, json("POST", maxBatches === undefined ? {} : { max_batches: maxBatches }));

export const getArchiveJob = (jobId: string) => request<ArchiveJob>(`/archive/jobs/${id(jobId)}`);

export const listSubjectArchives = (subjectId: string) => request<ArchiveJob[]>(`/subjects/${id(subjectId)}/archives`);

export const deleteArchiveJob = (jobId: string) => remove(`/archive/jobs/${id(jobId)}`);

export const ocrCapabilities = () => request<OcrCapabilities>("/ocr/capabilities");

export const ocrPreview = (file: File, mode: OcrMode = "fast"): Promise<OcrPreview> => {
  const body = new FormData();
  body.append("file", file);
  return request<OcrPreview>(`/ocr/preview?mode=${encodeURIComponent(mode)}`, { method: "POST", body });
};

export type SubjectInput = Pick<Subject, "name"> & Partial<Pick<Subject, "description" | "color" | "icon" | "notebook_mode">>;

export type KnowledgeSort = "mastery" | "importance" | "recent";

export const listDocuments = (params: { q?: string; tag?: string; subjectId?: string } = {}) => {
  const query = new URLSearchParams();
  if (params.q) query.set("q", params.q);
  if (params.tag) query.set("tag", params.tag);
  if (params.subjectId) query.set("subject_id", params.subjectId);
  return request<Document[]>(`/documents?${query}`);
};

/** 资料归属（学科 → 课程 → 讲次）：后端启发式反推，批量上限 50。 */
export async function documentScopes(params: { subjectId?: string; limit?: number } = {}): Promise<DocumentScope[]> {
  const query = new URLSearchParams();
  if (params.subjectId) query.set("subject_id", params.subjectId);
  if (params.limit) query.set("limit", String(params.limit));
  const suffix = query.toString();
  const data = await request<DocumentScope[]>(`/documents/scopes${suffix ? `?${suffix}` : ""}`);
  return Array.isArray(data) ? data : [];
}

export async function documentContext(
  documentId: string,
  params: { page?: number | null; chunk_id?: string | null; quote?: string | null } = {},
): Promise<DocumentContextOut> {
  const query = new URLSearchParams();
  if (typeof params.page === "number" && Number.isFinite(params.page) && params.page >= 1) {
    query.set("page", String(Math.floor(params.page)));
  }
  if (params.chunk_id && params.chunk_id.trim()) {
    query.set("chunk_id", params.chunk_id.trim());
  }
  if (params.quote && params.quote.trim()) {
    query.set("quote", params.quote.trim().slice(0, 480));
  }
  const qs = query.toString();
  return request<DocumentContextOut>(`/documents/${id(documentId)}/context${qs ? `?${qs}` : ""}`);
}

export async function documentContent(id: string): Promise<{
  text: string;
  /** 净化后正文；后端尚未提供该字段时缺席，页面回退到原文并提示。 */
  text_clean?: string | null;
  char_count: number;
  chunk_count: number;
  truncated: boolean;
  source_type: string;
  filename: string | null;
}> {
  return request(`/documents/${id}/content`);
}
type UploadOptions = { chapter_id?: string; auto_classify?: boolean; background?: boolean; aiEnhance?: boolean };
const enhancedUploads = new WeakSet<File>();

// Scope the option to this batch while the shared Library upload queue processes it.
export async function withAiEnhancedUploads(files: File[], upload: (files: File[]) => Promise<void>) {
  files.forEach((file) => enhancedUploads.add(file));
  try {
    await upload(files);
  } finally {
    files.forEach((file) => enhancedUploads.delete(file));
  }
}

function uploadFormData(file: File, tags = "", subjectId?: string, options: UploadOptions = {}) {
  const { chapter_id, auto_classify, background, aiEnhance = enhancedUploads.has(file) } = options;
  const formData = new FormData();
  formData.append("file", file);
  formData.append("tags", tags);
  if (auto_classify !== undefined) formData.append("auto_classify", String(auto_classify));
  if (background !== undefined) formData.append("background", String(background));
  if (chapter_id) formData.append("chapter_id", chapter_id);
  if (subjectId && subjectId !== "none") formData.append("subject_id", subjectId);
  formData.append("ai_enhance", String(Boolean(aiEnhance)));
  return formData;
}

function uploadDocument(file: File, tags = "", subjectId?: string, options: UploadOptions = {}) {
  return request<Document>("/documents/upload", {
    method: "POST",
    body: uploadFormData(file, tags, subjectId, options),
  }).then(checkDocumentImport);
}

function inspectUpload(file: File) {
  const formData = new FormData();
  formData.append("file", file);
  return request<UploadInspectResult>("/documents/inspect-upload", { method: "POST", body: formData });
}

async function uploadSplit(file: File, tags = "", subjectId?: string, options: UploadOptions = {}) {
  const result = await request<UploadSplitResult>("/documents/upload-split", {
    method: "POST",
    body: uploadFormData(file, tags, subjectId, options),
  });
  return { ...result, parts: result.parts.map(checkDocumentImport) };
}

export const documentsApi = {
  documentScopes,
  startSubjectArchive,
  getArchiveJob,
  listSubjectArchives,
  deleteArchiveJob,
  archiveMarkdownUrl,
  listChapters: (subjectId?: string) => request<Chapter[]>(`/chapters${subjectId ? `?${new URLSearchParams({ subject_id: subjectId })}` : ""}`),
  createChapter: (body: { subject_id: string; name: string }) => request<Chapter>("/chapters", json("POST", body)),
  classifyText: (body: { text: string; hint: "document" | "question" | "image" }) => request<Classification>("/classify", json("POST", body)),
  updateQuestion: (key: string, body: Partial<ClassificationSelection>) => request<Question>(`/questions/${id(key)}`, json("PATCH", body)),
  listSubjects: async () => {
    const subjects = await request<Subject[]>("/subjects");
    registerSubjectColors(subjects);
    return subjects;
  },
  createSubject: (body: SubjectInput) => request<Subject>("/subjects", json("POST", body)),
  updateSubject: (key: string, body: Partial<SubjectInput>) => request<Subject>(`/subjects/${id(key)}`, json("PATCH", body)),
  deleteSubjectsWithDocuments: (ids: string[], count: number) =>
    request<{ ok: boolean }>("/subjects/delete-with-documents", json("POST", { ids, expected_document_count: count })),
  listDocuments,
  documents: (q = "", tag = "") => listDocuments({ q, tag }),
  document: (key: string) => request<DocumentDetail>(`/documents/${id(key)}`),
  documentContext,
  inspectUpload,
  upload: uploadDocument,
  uploadDocument,
  uploadSplit,
  text: (title: string, text: string, tags: string[] = [], subjectId?: string, options: { chapter_id?: string; auto_classify?: boolean; source_url?: string } = {}) => request<Document>("/documents/text", json("POST", { title, text, tags, subject_id: subjectId, ...options })).then(checkDocumentImport),
  ingestUrl: (url: string, tags: string[] = [], subjectId?: string, options: { chapter_id?: string; auto_classify?: boolean } = {}) => request<Document>("/documents/ingest-url", json("POST", { url, tags, subject_id: subjectId, ...options })).then(checkDocumentImport),
  ingestArxiv: (pdf_url: string, title?: string, subjectId?: string) => request<Document>("/documents/ingest-arxiv", json("POST", { pdf_url, title, subject_id: subjectId })).then(checkDocumentImport),
  updateDocument: (key: string, { subjectId, ...body }: { title?: string; tags?: string[]; subjectId?: string | null } & Partial<ClassificationSelection>) =>
    request<Document>(`/documents/${id(key)}`, json("PATCH", { ...body, ...(subjectId === undefined ? {} : { subject_id: subjectId }) })),
  reindex: (key: string) => request<Document>(`/documents/${id(key)}/reindex`, json("POST")).then(checkDocumentImport),
  reparse: (key: string) => request<Document>(`/documents/${id(key)}/reparse`, json("POST")).then(checkDocumentImport),
  reparseBackground: (key: string) =>
    request<Document>(`/documents/${id(key)}/reparse?background=true`, json("POST")).then(checkDocumentImport),
  retryDocumentOcr: (key: string, pages?: number[]) =>
    request<Document>(`/documents/${id(key)}/ocr/retry`, json("POST", pages && pages.length > 0 ? { pages } : {})),
  parseQueue: () => request<ParseQueueOut>("/documents/parse-queue"),
  reorderParseQueue: (documentIds: string[]) =>
    request<ParseQueueOut>("/documents/parse-queue/reorder", json("POST", { document_ids: documentIds })),
  batchDeleteParseQueue: (documentIds: string[]) =>
    request<{ deleted_ids: string[] }>("/documents/parse-queue/batch-delete", json("POST", { document_ids: documentIds })),
  mergeParseDocuments: (documentIds: string[], title: string) =>
    request<Document>("/documents/merge-parse", json("POST", { document_ids: documentIds, title })).then(checkDocumentImport),
  documentWeakPages: (documentId: string) =>
    request<{ document_id: string; weak_pages: number[]; warnings: string[] }>(`/documents/${id(documentId)}/weak-pages`),
  documentPageImageBlob,
  repairWeakPages: (documentId: string, body?: { page_numbers?: number[]; max_pages?: number; use_vision?: boolean }) =>
    request<{ document_id: string; repaired_pages: number[]; remaining_weak_pages: number[]; warnings: string[]; chunks_updated: number }>(
      `/documents/${id(documentId)}/repair-weak-pages`, json("POST", body ?? { max_pages: 10, use_vision: false }),
    ),
  duplicateCandidates: (subjectId?: string) =>
    request<DuplicateCandidates>(`/documents/duplicates/candidates${subjectId && subjectId !== "none" ? `?${new URLSearchParams({ subject_id: subjectId })}` : ""}`),
  mergeDocuments: (body: { primary_id: string; duplicate_ids: string[]; new_title?: string }) =>
    request<{ primary: Document; duplicate_ids: string[] }>("/documents/merge", json("POST", body)),
  unfoldDocument: (key: string) =>
    request<Document>(`/documents/${id(key)}/unfold`, json("POST")),
  assistantAnalyzeDocument: (key: string) =>
    request<DocumentAssistantAnalyze>(`/documents/${id(key)}/assistant-analyze`, json("POST")),
  assistantApplyDocument: (key: string, body: { base_hash: string; title?: string | null; doc_role?: string | null; errata_patches: ErrataPatch[] }) =>
    request<DocumentAssistantApply>(`/documents/${id(key)}/assistant-apply`, json("POST", body)),
  autoOrganizePreview: (body: { subject_id?: string | null; max_analyze?: number } = {}) =>
    request<AutoOrganizePreviewOut>("/documents/auto-organize/preview", json("POST", body)),
  autoOrganizeApply: (body: { merge_groups: { primary_id: string; duplicate_ids: string[] }[]; doc_fixes: AutoOrganizeApplyItem[] }) =>
    request<AutoOrganizeApplyOut>("/documents/auto-organize/apply", json("POST", body)),
  deleteDocument: (key: string) => remove(`/documents/${id(key)}`),
};
