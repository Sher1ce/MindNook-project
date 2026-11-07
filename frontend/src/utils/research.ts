export const DEFAULT_WEB_USAGE_LIMIT = 50;
const STORAGE_KEY = "research_web_usage";

export interface WebUsage {
  date: string;
  used: number;
  limit: number;
}

function localDate(): string {
  const now = new Date();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${now.getFullYear()}-${month}-${day}`;
}

function positiveInteger(value: unknown, fallback: number): number {
  const number = typeof value === "number" ? value : Number.NaN;
  return Number.isFinite(number) && number >= 0 ? Math.floor(number) : fallback;
}

/**
 * 额度以流式 meta 事件为准，同时按本地日期缓存；没有接口或刷新页面时先用最近一次值。
 */
export function readWebUsage(): WebUsage {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed: unknown = JSON.parse(raw);
      if (parsed && typeof parsed === "object") {
        const record = parsed as Record<string, unknown>;
        if (record.date === localDate()) {
          return {
            date: localDate(),
            used: positiveInteger(record.used, 0),
            limit: positiveInteger(record.limit, DEFAULT_WEB_USAGE_LIMIT),
          };
        }
      }
    }
  } catch {
    // Storage or JSON may be unavailable; fall back to defaults.
  }
  return { date: localDate(), used: 0, limit: DEFAULT_WEB_USAGE_LIMIT };
}

export function saveWebUsage(used: number, limit?: number): WebUsage {
  const current = readWebUsage();
  const next: WebUsage = {
    date: localDate(),
    used: Math.max(0, Math.floor(used)),
    limit: Math.max(0, Math.floor(limit ?? current.limit)),
  };
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  } catch {
    // Keep the in-memory value even when persistence is unavailable.
  }
  return next;
}
