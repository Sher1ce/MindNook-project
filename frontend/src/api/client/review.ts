// API 客户端：review 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { id, json, remove, request } from "./core";
import type { Card, EvidenceContext, RetentionAnswer, RetentionDueItem, RetentionSummary, ReviewAttempt, ReviewHistory, ReviewItem, ReviewStats, ReviewSubject } from "../types";

export const reviewApi = {
  quickReview: () => request<QuickReviewItem[]>("/today/quick-review"),
  startQuickReview: (targetId: string) => request<QuickReviewQuestion>("/today/quick-review/start", json("POST", { target_id: targetId })),
  submitQuickReview: (
    key: string,
    answer: string,
    idempotencyKey: string,
    options?: {
      reviewToken?: string | null;
      selfReportedGuess?: boolean;
      usedHint?: boolean;
      usedAnswer?: boolean;
    },
  ) =>
    request<ReviewAttempt>(`/review/items/${id(key)}/attempt`, json("POST", {
      answer,
      used_hint: options?.usedHint ?? false,
      used_answer: options?.usedAnswer ?? false,
      ...(options?.selfReportedGuess !== undefined ? { self_reported_guess: options.selfReportedGuess } : {}),
      ...(options?.reviewToken ? { review_token: options.reviewToken } : {}),
      idempotency_key: idempotencyKey,
    })),
  reviewItems: async (due = true, limit = 50, itemId?: string, subjectId?: string, ignoreQuota = false, quota?: number) => {
    const items = await request<ReviewItem[]>(`/review/items?${new URLSearchParams({ due: String(due), limit: String(limit), ignore_quota: String(ignoreQuota), ...(itemId ? { item_id: itemId } : {}), ...(subjectId ? { subject_id: subjectId } : {}), ...(quota === undefined ? {} : { quota: String(quota) }) })}`);
    return items;
  },
  reviewStats: () => request<ReviewStats>("/review/stats"),
  reviewSubjects: () => request<ReviewSubject[]>("/review/subjects"),
  reviewHistory: (key: string) => request<ReviewHistory[]>(`/review/items/${id(key)}/history`),
  retentionSummary: (subjectId?: string, signal?: AbortSignal) => {
    const query = new URLSearchParams();
    if (subjectId) query.set("subject_id", subjectId);
    return request<RetentionSummary>(`/retention/summary?${query}`, { signal });
  },
  retentionDue: (subjectId?: string, signal?: AbortSignal) => {
    const query = new URLSearchParams();
    if (subjectId) query.set("subject_id", subjectId);
    return request<RetentionDueItem[]>(`/retention/due?${query}`, { signal });
  },
  answerRetention: (key: string, answer: string) =>
    request<RetentionAnswer>(`/retention/${id(key)}/answer`, json("POST", { answer })),
  reviewQuota: (review_daily_quota: number) => request<{ review_daily_quota: number }>("/review/settings", json("PUT", { review_daily_quota })),
  deferReviews: (subject_id?: string) => request<{ ok: boolean }>("/review/defer", json("POST", { subject_id })),
  checkReview: (key: string, answer: string) => request<{ correct: boolean }>(`/review/items/${id(key)}/check`, json("POST", { answer })),
  attempt: async (key: string, answer: string, quality?: 5 | 3 | 1 | 0, evidence: EvidenceContext = {}) => {
    const result = await request<ReviewAttempt>(`/review/items/${id(key)}/attempt`, json("POST", { answer, ...(quality === undefined ? {} : { quality }), ...evidence }));
    return result;
  },
  cards: (document_id = "") => request<Card[]>(`/cards?${new URLSearchParams({ document_id })}`),
  generateCards: (document_ids: string[], count: number) => request<Card[]>("/cards/generate", json("POST", { document_ids, count })),
  deleteCard: (key: string) => remove(`/cards/${id(key)}`),
};

export type QuickReviewMetadata = {
  knowledge_point_id?: string | null;
  knowledge_point_name?: string | null;
  source_document_id?: string | null;
  source_locator?: string | null;
  independent_count?: number;
};

export type QuickReviewItem = QuickReviewMetadata & {
  id: string;
  title: string;
  reason: string;
  available: boolean;
};

export type QuickReviewQuestion = QuickReviewMetadata & {
  review_id: string;
  stem: string;
  options: { key: string; text: string }[];
  review_token?: string | null;
};
