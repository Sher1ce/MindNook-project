// API 客户端：quiz 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { ApiError, id, json, request } from "./core";
import { requestFile } from "./workspace";
import type { EvidenceContext, ExamAnswerInput, ExamEstimate, ExamProgress, ExamStartInput, QuestionType, QuestionVariant, Quiz, QuizResult, QuizSummary } from "../types";

/** 防御后端答案隔离：summative 未开考不返回 questions，且 last_attempt 是考试进度而非旧版作答。 */
export function normalizeQuiz(raw: Quiz): Quiz {
  const questions = Array.isArray(raw.questions) ? raw.questions : [];
  const summative = raw.activity_kind === "summative";
  return { ...raw, questions, question_count: raw.question_count ?? questions.length, last_attempt: summative ? null : raw.last_attempt ?? null };
}

export type QuizExportFormat = "docx" | "html" | "md";

export const quizApi = {
  generateQuiz: (document_ids: string[], count: number, types: QuestionType[], difficulty: "easy" | "medium" | "hard") =>
    request<Quiz>("/quizzes/generate", json("POST", { document_ids, count, types, difficulty })).then(normalizeQuiz),
  quizzes: (subjectId?: string) => request<QuizSummary[]>(subjectId ? `/quizzes?subject_id=${id(subjectId)}` : "/quizzes"),
  quiz: (key: string, signal?: AbortSignal) => request<Quiz>(`/quizzes/${id(key)}`, { signal }).then(normalizeQuiz),
  exportQuizBlob: (quizId: string, format: QuizExportFormat, includeAnswers: boolean) =>
    requestFile(`/quizzes/${id(quizId)}/export?format=${format}&include_answers=${includeAnswers}`, `试卷.${format}`),
  saveQuizToWorkspace: (quizId: string, body?: { format?: QuizExportFormat; include_answers?: boolean; subdir?: string }) =>
    request<{ path: string; size: number; format: string }>(
      `/quizzes/${id(quizId)}/save-to-workspace`,
      json("POST", { ...body, format: body?.format ?? "docx", include_answers: body?.include_answers ?? false }),
    ),
  submitQuiz: (key: string, answers: ({ question_id: string; answer: string } & EvidenceContext)[], source: "quiz" | "variant" = "quiz") =>
    request<QuizResult>(`/quizzes/${id(key)}/submit`, json("POST", { answers, source })),
  generateVariant: (quizId: string, questionId: string) =>
    request<QuestionVariant>(`/quizzes/${id(quizId)}/questions/${id(questionId)}/variant`, json("POST")),
  correctQuizAnswer: (key: string, questionId: string, answer: string, reason?: string) =>
    request<Partial<QuizResult["results"][number]>>(`/quizzes/${id(key)}/questions/${id(questionId)}/answer-correction`, json("POST", { answer, reason })),
};

// ---- 考试模式：自带 fetch 以保留 409 的结构化错误体、支持 Idempotency-Key 与 null 响应 ----
export class ExamApiError extends ApiError {
  constructor(detail: string, status: number, public code: string | null, public body: Record<string, unknown>) {
    super(detail, status);
    this.name = "ExamApiError";
  }
}

export const newIdempotencyKey = (): string =>
  globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;

async function examRequest<T>(path: string, method: string, body?: unknown, key?: string): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  let response: Response;
  try {
    response = await fetch(`/api${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ExamApiError("无法连接后端，请检查网络。", 0, "NETWORK", {});
  }
  let data: unknown = null;
  try { data = await response.json(); } catch { /* 空体按 null 处理 */ }
  if (!response.ok) {
    const raw = data && typeof data === "object" ? (data as { detail?: unknown }).detail : undefined;
    const rec = raw && typeof raw === "object" ? raw as Record<string, unknown> : {};
    const code = typeof rec.code === "string" ? rec.code : null;
    const msg = typeof raw === "string" ? raw : typeof rec.message === "string" ? rec.message : `请求失败（${response.status}）`;
    throw new ExamApiError(msg, response.status, code, rec);
  }
  return data as T;
}

const base = (quizId: string, attemptId: string) => `/quizzes/${id(quizId)}/attempts/${id(attemptId)}`;
const examRevealListeners = new Set<(quizId: string) => void>();

export function onExamAnswersRevealed(listener: (quizId: string) => void): () => void {
  examRevealListeners.add(listener);
  return () => { examRevealListeners.delete(listener); };
}

export const examApi = {
  activeExam: () => examRequest<ExamProgress | null>("/quizzes/attempts/active", "GET"),
  /** 后端未启用考试模式时 404，调用方据此降级。 */
  examEstimate: (quizId: string) => examRequest<ExamEstimate>(`/quizzes/${id(quizId)}/estimate`, "GET"),
  startExam: (quizId: string, input: ExamStartInput, key = newIdempotencyKey()) =>
    examRequest<ExamProgress>(`/quizzes/${id(quizId)}/attempts/start`, "POST", input, key),
  currentExam: (quizId: string) =>
    examRequest<(ExamProgress & { revealed_at?: string | null }) | null>(`/quizzes/${id(quizId)}/attempts/current`, "GET"),
  getExam: (quizId: string, attemptId: string) => examRequest<ExamProgress>(base(quizId, attemptId), "GET"),
  saveExamDraft: (quizId: string, attemptId: string, answers: ExamAnswerInput[], draft_revision: number, key = newIdempotencyKey()) =>
    examRequest<ExamProgress>(base(quizId, attemptId), "PATCH", { answers, draft_revision }, key),
  submitExam: (quizId: string, attemptId: string, answers: ExamAnswerInput[], draft_revision: number, key = newIdempotencyKey()) =>
    examRequest<ExamProgress>(`${base(quizId, attemptId)}/submit`, "POST", { answers, draft_revision }, key),
  reconcileExam: (quizId: string, attemptId: string, key = newIdempotencyKey()) =>
    examRequest<ExamProgress>(`${base(quizId, attemptId)}/reconcile`, "POST", {}, key),
  async revealExamAnswers(quizId: string, attemptId: string) {
    const progress = await examRequest<ExamProgress>(`${base(quizId, attemptId)}/answers`, "GET");
    examRevealListeners.forEach((listener) => listener(quizId));
    return progress;
  },
};
