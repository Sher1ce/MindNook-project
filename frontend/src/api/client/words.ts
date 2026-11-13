// API 客户端：words 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { id, json, remove, request } from "./core";
import type { TodayWord, UserWord, WordEntry, WordExamplesResult, WordLookupResult, WordReviewResult, WordbookStats } from "../types";
import { normalizeUserWord, normalizeWordEntry, normalizeWordExamples } from "../../utils/words";

export const wordsApi = {
  searchWords: async (q: string, limit = 20) => {
    const data = await request<{ local: WordEntry[]; source: string }>(`/words/search?${new URLSearchParams({ q, limit: String(limit) })}`);
    return { ...data, local: Array.isArray(data.local) ? data.local.map(normalizeWordEntry) : [] };
  },
  getWord: async (word: string) => normalizeWordEntry(await request<WordEntry>(`/words/${id(word)}`)),
  lookupWord: async (word: string) => {
    const data = await request<WordLookupResult>("/words/lookup", json("POST", { word }));
    return { ...data, local: data.local ? normalizeWordEntry(data.local) : null, web: Array.isArray(data.web) ? data.web : [] };
  },
  listWordbook: async (params: { status?: UserWord["status"]; due?: boolean; word?: string } = {}) => {
    const query = new URLSearchParams();
    if (params.word) query.set("word", params.word);
    if (params.status) query.set("status", params.status);
    if (params.due !== undefined) query.set("due", String(params.due));
    const data = await request<UserWord[]>(`/wordbook?${query}`);
    return Array.isArray(data) ? data.map(normalizeUserWord) : [];
  },
  addWordbook: async (word: string) => normalizeUserWord(await request<UserWord>("/wordbook", json("POST", { word }))),
  removeWordbook: (word: string) => remove(`/wordbook/${id(word)}`),
  reviewWord: (word: string, result: "known" | "fuzzy" | "forgot") => request<WordReviewResult>(`/wordbook/${id(word)}/review`, json("POST", { result })),
  wordbookStats: () => request<WordbookStats>("/wordbook/stats"),
  wordbookToday: async (newLimit = 10, reviewLimit = 20) => {
    const data = await request<TodayWord[]>(`/wordbook/today?${new URLSearchParams({ new: String(newLimit), review: String(reviewLimit) })}`);
    return (Array.isArray(data) ? data : []).map((item) => ({
      ...item,
      word: normalizeWordEntry(item.word),
      user_word: item.user_word ? normalizeUserWord(item.user_word) : null,
    }));
  },
  generateWordExamples: async (word: string) => {
    const data = await request<{ word?: unknown; examples?: unknown; cached?: unknown }>(`/words/${id(word)}/examples`, json("POST", {}));
    return {
      word: typeof data.word === "string" && data.word.trim() ? data.word : word,
      examples: normalizeWordExamples(data.examples),
      cached: data.cached === true,
    } satisfies WordExamplesResult;
  },
};
