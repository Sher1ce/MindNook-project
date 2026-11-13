// 共享类型：quote 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
// ---- 今日名言 ----
type QuoteCategory = "inspiration" | "reflection";

export type QuoteCategoryFilter = QuoteCategory | "all";

interface Quote {
  id: string;
  text: string;
  author: string;
  source: string;
  category: QuoteCategory;
}

export interface TodayQuote {
  date: string;
  quote: Quote | null;
  favorite: boolean;
}

export interface QuotePreferences {
  quote_enabled: boolean;
  quote_categories: QuoteCategoryFilter;
}

export interface QuoteFavoriteResult {
  quote_id: string;
  favorite: boolean;
}
