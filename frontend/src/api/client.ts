import type {
  KnowledgePack, PackPreview, PackInstallResult,
  ArchiveJob,
  Chapter, Classification, ClassificationSelection, Question,
  WritingTask, WritingType, WritingLevel, WritingReport, WritingSubmission, WritingStats,
  WordEntry, UserWord, WordbookStats, TodayWord, WordLookupResult, WordReviewResult,
  KnowledgePoint, KpDetail, CramToday, DocumentSummary, MistakeInput, MistakeResult,
  Health,
  OcrPreview,
  Subject,
  Stats,
  Document,
  DocumentDetail,
  ChatSession,
  ChatMessage,
  SendMessageInput,
  SendMessageResponse,
  WebSearchMode,
  Quiz,
  QuizSummary,
  QuizResult,
  QuestionType,
  ReviewItem,
  ReviewStats,
  ReviewAttempt,
  Card,
  WebResult,
  ArxivResult,
} from "./types";
export class ApiError extends Error {
  constructor(
    public detail: string,
    public status: number,
    options?: ErrorOptions,
  ) {
    super(detail, options);
    this.name = "ApiError";
  }
}
export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError("无法连接后端，请检查服务是否已启动。", 0);
  }
  let data: unknown;
  try {
    data = await response.json();
  } catch (cause) {
    throw new ApiError(
      response.ok ? "服务响应异常：无法解析 JSON 数据，请稍后重试。" : `请求失败（${response.status}）：服务未返回有效 JSON，请稍后重试。`,
      response.status,
      { cause },
    );
  }
  if (!response.ok) {
    const detail =
      data && typeof data === "object" && "detail" in data && typeof data.detail === "string"
        ? data.detail
        : `请求失败（${response.status}）`;
    throw new ApiError(detail, response.status);
  }
  if (data === null || typeof data !== "object") {
    throw new ApiError("服务响应异常：返回的数据格式不正确，请稍后重试。", response.status);
  }
  return data as T;
}
export function checkDocumentImport(document: Document): Document {
  if (document.status === "failed") {
    throw new ApiError(`资料导入失败：${document.error || "处理失败，请重试。"}`, 200);
  }
  return document;
}
const json = (method: string, body?: unknown): RequestInit => ({
  method,
  ...(body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
});
const id = encodeURIComponent;
const remove = (path: string) => request<{ ok: boolean }>(path, json("DELETE"));
type WritingTaskInput = Pick<WritingTask, "type" | "level" | "prompt"> & Partial<Pick<WritingTask, "direction">>;
type WritingInput = { content: string; image_document_id?: string | null } & ({ task_id: string } | WritingTaskInput);
async function writingRequest<T>(path: string, body: unknown, timeout: number): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    return await request<T>(path, { ...json("POST", body), signal: controller.signal });
  } catch (error) {
    if (controller.signal.aborted) throw new ApiError("请求超时，请稍后重试；作答内容已保留。", 408);
    throw error;
  } finally { clearTimeout(timer); }
}
export const documentRawUrl = (key: string) => `/api/documents/${id(key)}/raw`;
export const archiveMarkdownUrl = (key: string) => `/api/archive/jobs/${id(key)}/markdown`;
export const startSubjectArchive = (subjectId: string, maxBatches?: number) =>
  request<ArchiveJob>(`/subjects/${id(subjectId)}/archive`, json("POST", maxBatches === undefined ? {} : { max_batches: maxBatches }));
export const getArchiveJob = (jobId: string) => request<ArchiveJob>(`/archive/jobs/${id(jobId)}`);
export const listSubjectArchives = (subjectId: string) => request<ArchiveJob[]>(`/subjects/${id(subjectId)}/archives`);
export const deleteArchiveJob = (jobId: string) => remove(`/archive/jobs/${id(jobId)}`);
export const ocrPreview = (file: File): Promise<OcrPreview> => {
  const body = new FormData();
  body.append("file", file);
  return request<OcrPreview>("/ocr/preview", { method: "POST", body });
};
type SubjectInput = Pick<Subject, "name"> & Partial<Pick<Subject, "description" | "color" | "icon">>;
type KpInput = Pick<KnowledgePoint, "name"> & Partial<Pick<KnowledgePoint, "summary" | "detail" | "importance" | "subject_id">>;
export type KnowledgeSort = "mastery" | "importance" | "recent";
export const listDocuments = (params: { q?: string; tag?: string; subjectId?: string } = {}) => {
  const query = new URLSearchParams();
  if (params.q) query.set("q", params.q);
  if (params.tag) query.set("tag", params.tag);
  if (params.subjectId) query.set("subject_id", params.subjectId);
  return request<Document[]>(`/documents?${query}`);
};
export const api = {
  listPacks: () => request<KnowledgePack[]>("/packs"),
  previewPack: (key: string) => request<PackPreview>(`/packs/${id(key)}/preview`),
  installPack: (key: string, subjectId: string | null) => request<PackInstallResult>(`/packs/${id(key)}/install`, json("POST", { subject_id: subjectId })),
  startSubjectArchive, getArchiveJob, listSubjectArchives, deleteArchiveJob, archiveMarkdownUrl,
  listChapters: (subjectId?: string) => request<Chapter[]>(`/chapters${subjectId ? `?${new URLSearchParams({ subject_id: subjectId })}` : ""}`),
  createChapter: (body: { subject_id: string; name: string }) => request<Chapter>("/chapters", json("POST", body)),
  updateChapter: (key: string, body: { name?: string; order_index?: number }) => request<Chapter>(`/chapters/${id(key)}`, json("PATCH", body)),
  deleteChapter: (key: string) => remove(`/chapters/${id(key)}`),
  classifyText: (body: { text: string; hint: "document" | "question" | "image" }) => request<Classification>("/classify", json("POST", body)),
  updateQuestion: (key: string, body: Partial<ClassificationSelection>) => request<Question>(`/questions/${id(key)}`, json("PATCH", body)),
  generateWritingTask: (body: { type: WritingType; level: WritingLevel; topic?: string }) => writingRequest<WritingTask>("/writing/tasks/generate", body, 60000),
  createWritingTask: (body: WritingTaskInput) => request<WritingTask>("/writing/tasks", json("POST", body)),
  listWritingTasks: (params: { type?: WritingType; level?: WritingLevel; limit?: number } = {}) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => { if (value !== undefined) query.set(key, String(value)); });
    return request<WritingTask[]>(`/writing/tasks?${query}`);
  },
  submitWriting: (body: WritingInput) => writingRequest<WritingReport>("/writing/submissions", body, 120000),
  listWritingSubmissions: (limit = 20, taskId?: string) => request<WritingSubmission[]>(`/writing/submissions?${new URLSearchParams({ limit: String(limit), ...(taskId ? { task_id: taskId } : {}) })}`),
  getWritingSubmission: (key: string) => request<WritingReport>(`/writing/submissions/${id(key)}`),
  writingStats: () => request<WritingStats>("/writing/stats"),
  searchWords: (q: string, limit = 20) => request<{ local: WordEntry[]; source: string }>(`/words/search?${new URLSearchParams({ q, limit: String(limit) })}`),
  getWord: (word: string) => request<WordEntry>(`/words/${id(word)}`),
  lookupWord: (word: string) => request<WordLookupResult>("/words/lookup", json("POST", { word })),
  listWordbook: (params: { status?: UserWord["status"]; due?: boolean } = {}) => {
    const query = new URLSearchParams();
    if (params.status) query.set("status", params.status);
    if (params.due !== undefined) query.set("due", String(params.due));
    return request<UserWord[]>(`/wordbook?${query}`);
  },
  addWordbook: (word: string) => request<UserWord>("/wordbook", json("POST", { word })),
  removeWordbook: (word: string) => remove(`/wordbook/${id(word)}`),
  reviewWord: (word: string, result: "known" | "fuzzy" | "forgot") => request<WordReviewResult>(`/wordbook/${id(word)}/review`, json("POST", { result })),
  wordbookStats: () => request<WordbookStats>("/wordbook/stats"),
  wordbookToday: (newLimit = 10, reviewLimit = 20) => request<TodayWord[]>(`/wordbook/today?${new URLSearchParams({ new: String(newLimit), review: String(reviewLimit) })}`),
  listKnowledgePoints: (params: { q?: string; subject_id?: string; sort?: KnowledgeSort } = {}) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => { if (value) query.set(key, value); });
    return request<KnowledgePoint[]>(`/knowledge-points?${query}`);
  },
  getKnowledgePoint: (key: string) => request<KpDetail>(`/knowledge-points/${id(key)}`),
  createKp: (body: KpInput) => request<KnowledgePoint>("/knowledge-points", json("POST", body)),
  updateKp: (key: string, body: Partial<KpInput>) => request<KnowledgePoint>(`/knowledge-points/${id(key)}`, json("PATCH", body)),
  deleteKp: (key: string) => remove(`/knowledge-points/${id(key)}`),
  getDocumentSummary: (key: string) => request<DocumentSummary>(`/documents/${id(key)}/summary`),
  summarizeDocument: (key: string) => request<{ document_id: string; summary: string; knowledge_points: KnowledgePoint[]; elapsed_ms: number }>(`/documents/${id(key)}/summarize`, json("POST")),
  createMistake: (body: MistakeInput) => request<MistakeResult>("/mistakes", json("POST", body)),
  getCramToday: (limit?: number) => request<CramToday>(`/cram/today${limit === undefined ? "" : `?limit=${limit}`}`),
  listSubjects: () => request<Subject[]>("/subjects"),
  createSubject: (body: SubjectInput) => request<Subject>("/subjects", json("POST", body)),
  updateSubject: (key: string, body: Partial<SubjectInput>) => request<Subject>(`/subjects/${id(key)}`, json("PATCH", body)),
  deleteSubject: (key: string) => remove(`/subjects/${id(key)}`),
  listDocuments,
  health: () => request<Health>("/health"),
  stats: () => request<Stats>("/stats"),
  documents: (q = "", tag = "") => listDocuments({ q, tag }),
  document: (key: string) => request<DocumentDetail>(`/documents/${id(key)}`),
  upload: (file: File, tags = "", subjectId?: string, options: { chapter_id?: string; auto_classify?: boolean } = {}) => {
    const body = new FormData();
    body.append("file", file);
    body.append("tags", tags);
    if (options.auto_classify !== undefined) body.append("auto_classify", String(options.auto_classify));
    if (options.chapter_id) body.append("chapter_id", options.chapter_id);
    if (subjectId && subjectId !== "none") body.append("subject_id", subjectId);
    return request<Document>("/documents/upload", { method: "POST", body }).then(checkDocumentImport);
  },
  text: (title: string, text: string, tags: string[] = [], subjectId?: string, options: { chapter_id?: string; auto_classify?: boolean } = {}) => request<Document>("/documents/text", json("POST", { title, text, tags, subject_id: subjectId, ...options })).then(checkDocumentImport),
  ingestUrl: (url: string, tags: string[] = [], subjectId?: string, options: { chapter_id?: string; auto_classify?: boolean } = {}) => request<Document>("/documents/ingest-url", json("POST", { url, tags, subject_id: subjectId, ...options })).then(checkDocumentImport),
  ingestArxiv: (pdf_url: string, title?: string, subjectId?: string) => request<Document>("/documents/ingest-arxiv", json("POST", { pdf_url, title, subject_id: subjectId })).then(checkDocumentImport),
  updateDocument: (key: string, { subjectId, ...body }: { title?: string; tags?: string[]; subjectId?: string | null } & Partial<ClassificationSelection>) =>
    request<Document>(`/documents/${id(key)}`, json("PATCH", { ...body, ...(subjectId === undefined ? {} : { subject_id: subjectId }) })),
  reindex: (key: string) => request<Document>(`/documents/${id(key)}/reindex`, json("POST")).then(checkDocumentImport),
  deleteDocument: (key: string) => remove(`/documents/${id(key)}`),
  sessions: () => request<ChatSession[]>("/chat/sessions"),
  createSession: (document_ids: string[] = [], title = "新对话") =>
    request<ChatSession>("/chat/sessions", json("POST", { title, document_ids })),
  session: (key: string) => request<ChatSession>(`/chat/sessions/${id(key)}`),
  messages: (key: string) => request<ChatMessage[]>(`/chat/sessions/${id(key)}/messages`),
  send: (key: string, content: string, document_ids: string[], webSearch: WebSearchMode = "off") =>
    request<SendMessageResponse>(
      `/chat/sessions/${id(key)}/messages`,
      json("POST", { content, document_ids, web_search: webSearch } satisfies SendMessageInput),
    ),
  renameSession: (key: string, title: string) => request<ChatSession>(`/chat/sessions/${id(key)}`, json("PATCH", { title })),
  deleteSession: (key: string) => remove(`/chat/sessions/${id(key)}`),
  generateQuiz: (document_ids: string[], count: number, types: QuestionType[], difficulty: "easy" | "medium" | "hard") =>
    request<Quiz>("/quizzes/generate", json("POST", { document_ids, count, types, difficulty })),
  quizzes: () => request<QuizSummary[]>("/quizzes"),
  quiz: (key: string) => request<Quiz>(`/quizzes/${id(key)}`),
  submitQuiz: (key: string, answers: { question_id: string; answer: string }[]) =>
    request<QuizResult>(`/quizzes/${id(key)}/submit`, json("POST", { answers })),
  deleteQuiz: (key: string) => remove(`/quizzes/${id(key)}`),
  reviewItems: (due = true, limit = 50) => request<ReviewItem[]>(`/review/items?due=${due}&limit=${limit}`),
  reviewStats: () => request<ReviewStats>("/review/stats"),
  attempt: (key: string, answer: string, quality?: 5 | 3 | 1) => request<ReviewAttempt>(`/review/items/${id(key)}/attempt`, json("POST", { answer, ...(quality === undefined ? {} : { quality }) })),
  deleteReview: (key: string) => remove(`/review/items/${id(key)}`),
  cards: (document_id = "") => request<Card[]>(`/cards?${new URLSearchParams({ document_id })}`),
  generateCards: (document_ids: string[], count: number) => request<Card[]>("/cards/generate", json("POST", { document_ids, count })),
  deleteCard: (key: string) => remove(`/cards/${id(key)}`),
  searchWeb: (query: string) => request<{ results: WebResult[] }>("/search/web", json("POST", { query, max_results: 5 })),
  searchArxiv: (query: string) => request<{ results: ArxivResult[] }>("/search/arxiv", json("POST", { query, max_results: 5 })),
};
