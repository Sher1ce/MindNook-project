// API 客户端：papers 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { ApiError, id, json, request } from "./core";
import type { PaperAnalysis, PaperChecks, PaperComparison } from "../types";

export async function paperRequest<T>(path: string, body: unknown, timeout = 100000): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    return await request<T>(path, { ...json("POST", body), signal: controller.signal });
  } catch (error) {
    if (controller.signal.aborted) throw new ApiError("论文处理超时，请稍后重试，或先上传 PDF 后再分析。", 408);
    throw error;
  } finally { clearTimeout(timer); }
}
export const papersApi = {
  listPaperAnalyses: (offset = 0) => request<{ items: PaperAnalysis[]; total: number }>(`/papers?limit=100&offset=${offset}`),
  comparePapers: (analysisIds: string[]) => paperRequest<PaperComparison>("/papers/compare", { paper_analysis_ids: analysisIds, save_as_note: false }, 130000),
  paperComparison: (key: string) => request<PaperComparison>(`/papers/comparisons/${id(key)}`),
  saveComparisonNote: (key: string, subjectId: string) => request<{ comparison_id: string; note_document_id: string; subject_id: string | null }>(`/papers/comparisons/${id(key)}/note`, json("POST", { subject_id: subjectId })),
  analyzePaper: (body: { document_id: string } | { url: string }) => paperRequest<PaperAnalysis>("/papers/analyze", body),
  paperAnalysis: (key: string) => request<PaperAnalysis>(`/papers/${id(key)}`),
  paperChecks: (key: string, count: number, saveAsQuiz = false) => paperRequest<PaperChecks>(`/papers/${id(key)}/questions`, { count, save_as_quiz: saveAsQuiz }),
};
