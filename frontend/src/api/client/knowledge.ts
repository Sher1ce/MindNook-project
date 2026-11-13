// API 客户端：knowledge 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { id, json, request } from "./core";
import type { KnowledgeSort } from "./documents";
import type { CramToday, DocumentSummary, ExplainAnchors, ExplainResult, GoodQuestion, GoodQuestionCategory, GoodQuestionScan, KnowledgeEvidence, KnowledgePoint, KpDetail, MasteryMap, MasteryStatus, MistakeInput, MistakeResult, TodaySummary } from "../types";

export const knowledgeApi = {
  goodQuestions: (category?: GoodQuestionCategory, subjectId?: string) => {
    const params = new URLSearchParams();
    if (category) params.set("category", category);
    if (subjectId) params.set("subject_id", subjectId);
    return request<GoodQuestion[]>(`/good-questions?${params}`);
  },
  scanGoodQuestions: () => request<GoodQuestionScan>("/good-questions/scan", json("POST")),
  acceptGoodQuestion: (key: string) => request<GoodQuestion>(`/good-questions/${id(key)}/accept`, json("POST")),
  rejectGoodQuestion: (key: string) => request<GoodQuestion>(`/good-questions/${id(key)}/reject`, json("POST")),
  today: () => request<TodaySummary>("/today"),
  completeTodayKnowledge: (key: string) => request<{ ok: boolean }>(`/today/knowledge/${id(key)}/complete`, json("POST")),
  getMasteryMap: (subjectId?: string) => request<MasteryMap>(`/mastery/map${subjectId ? `?${new URLSearchParams({ subject_id: subjectId })}` : ""}`),
  listKnowledgePoints: (params: { q?: string; subject_id?: string; sort?: KnowledgeSort; status?: MasteryStatus } = {}) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => { if (value) query.set(key, value); });
    return request<KnowledgePoint[]>(`/knowledge-points?${query}`);
  },
  getKnowledgePoint: (key: string) => request<KpDetail>(`/knowledge-points/${id(key)}`),
  knowledgeEvidence: (key: string) => request<KnowledgeEvidence[]>(`/knowledge-points/${id(key)}/evidence`),
  explainKnowledgePoint: (key: string, body: ExplainAnchors) => request<ExplainResult>(`/knowledge-points/${id(key)}/explain`, json("POST", body)),
  getDocumentSummary: (key: string) => request<DocumentSummary>(`/documents/${id(key)}/summary`),
  summarizeDocument: (key: string) => request<{ document_id: string; summary: string; knowledge_points: KnowledgePoint[]; elapsed_ms: number }>(`/documents/${id(key)}/summarize`, json("POST")),
  createMistake: (body: MistakeInput) => request<MistakeResult>("/mistakes", json("POST", body)),
  getCramToday: (limit?: number) => request<CramToday>(`/cram/today${limit === undefined ? "" : `?limit=${limit}`}`),
};
