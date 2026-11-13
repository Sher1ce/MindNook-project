// API 客户端：quotes 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { id, json, request } from "./core";
import type { QuoteCategoryFilter, QuoteFavoriteResult, QuotePreferences, TodayQuote } from "../types";

export const quotesApi = {
  todayQuote: (category?: QuoteCategoryFilter) => request<TodayQuote>(`/quotes/today${category ? `?${new URLSearchParams({ category })}` : ""}`),
  favoriteQuote: (quoteId: string) => request<QuoteFavoriteResult>(`/quotes/${id(quoteId)}/favorite`, json("POST")),
  unfavoriteQuote: (quoteId: string) => request<QuoteFavoriteResult>(`/quotes/${id(quoteId)}/favorite`, json("DELETE")),
  quotePreferences: () => request<QuotePreferences>("/quotes/preferences"),
  updateQuotePreferences: (body: Partial<QuotePreferences>) => request<QuotePreferences>("/quotes/preferences", json("PUT", body)),
};
