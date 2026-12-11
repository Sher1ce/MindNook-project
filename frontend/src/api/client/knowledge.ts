// API 客户端：knowledge 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { id, json, request } from "./core";
import type { KnowledgeSort } from "./documents";
import type { CramToday, DocumentSummary, ExplainAnchors, ExplainResult, GoodQuestion, GoodQuestionCategory, GoodQuestionScan, KnowledgeEvidence, KnowledgeLearningPath, KnowledgePathRecommendation, KnowledgePoint, KnowledgePrerequisite, KpDetail, MasteryMap, MasteryOverview, MasteryStatus, MasteryWeak, MistakeInput, MistakeResult, TodaySummary } from "../types";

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
  /** 六档掌握度总览（决策 §24）：每学科计数/比例 + 已掌握 + 近期变化。 */
  masteryOverview: () => request<MasteryOverview>("/mastery/overview"),
  /** 真薄弱清单：每学科 ≤perSubject 条，另给全局待学数。 */
  masteryWeak: (perSubject = 3, includeErrorTags = false) =>
    request<MasteryWeak>(`/mastery/weak?per_subject=${perSubject}${includeErrorTags ? "&include_error_tags=true" : ""}`),
  listAllPrerequisites: () =>
    request<KnowledgePrerequisite[]>("/knowledge-points/prerequisites"),
  listPrerequisites: (pointId: string) =>
    request<KnowledgePrerequisite[]>(`/knowledge-points/${id(pointId)}/prerequisites`),
  addPrerequisite: (pointId: string, prerequisiteId: string) =>
    request<KnowledgePrerequisite>(`/knowledge-points/${id(pointId)}/prerequisites`, json("POST", { prerequisite_id: prerequisiteId })),
  removePrerequisite: (pointId: string, prerequisiteId: string) =>
    request<{ ok: boolean }>(`/knowledge-points/${id(pointId)}/prerequisites?prerequisite_id=${encodeURIComponent(prerequisiteId)}`, { method: "DELETE" }),
  getRecommendedLearningPaths: (subjectId?: string, limit = 3) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (subjectId) params.set("subject_id", subjectId);
    return request<KnowledgePathRecommendation[]>(`/knowledge-points/learning-paths/recommended?${params}`);
  },
  getLearningPath: (pointId: string, includeMastered = false, maxDepth = 10) =>
    request<KnowledgeLearningPath>(`/knowledge-points/${id(pointId)}/learning-path?include_mastered=${includeMastered}&max_depth=${maxDepth}`),
  getMasteryMap: (subjectId?: string) => request<MasteryMap>(`/mastery/map${subjectId ? `?${new URLSearchParams({ subject_id: subjectId })}` : ""}`),
  listKnowledgePoints: (params: { q?: string; subject_id?: string; sort?: KnowledgeSort; status?: MasteryStatus; limit?: number; offset?: number } = {}) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => { if (value) query.set(key, String(value)); });
    return request<KnowledgePoint[]>(`/knowledge-points?${query}`);
  },
  getKnowledgePoint: (key: string) => request<KpDetail>(`/knowledge-points/${id(key)}`),
  deleteKnowledgePoints: (ids: string[]) => request<{ ok: boolean }>("/knowledge-points/batch-delete", json("POST", { ids })),
  knowledgeEvidence: (key: string) => request<KnowledgeEvidence[]>(`/knowledge-points/${id(key)}/evidence`),
  explainKnowledgePoint: (key: string, body: ExplainAnchors) => request<ExplainResult>(`/knowledge-points/${id(key)}/explain`, json("POST", body)),
  getDocumentSummary: (key: string) => request<DocumentSummary>(`/documents/${id(key)}/summary`),
  summarizeDocument: (key: string) => request<{ document_id: string; summary: string; knowledge_points: KnowledgePoint[]; elapsed_ms: number }>(`/documents/${id(key)}/summarize`, json("POST")),
  createMistake: (body: MistakeInput) => request<MistakeResult>("/mistakes", json("POST", body)),
  getCramToday: (limit?: number) => request<CramToday>(`/cram/today${limit === undefined ? "" : `?limit=${limit}`}`),
};
