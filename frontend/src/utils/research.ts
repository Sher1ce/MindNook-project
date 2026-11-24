import type { ResearchMode, WebSearchMode } from "../api/types";

export const DEFAULT_WEB_USAGE_LIMIT = 50;
const STORAGE_KEY = "research_web_usage";
const CHAT_MODE_KEY = "chat_answer_mode";
const CHAT_WEB_MODE_KEY = "chat_web_mode_v2";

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

export const CHAT_MODES: { value: ResearchMode; label: string; hint: string }[] = [
  { value: "auto", label: "自动", hint: "有选中的资料时按资料答疑，否则按解题辅导" },
  { value: "material", label: "资料答疑", hint: "只依据资料回答，并标注引用" },
  { value: "tutor", label: "解题辅导", hint: "老师式分步解题，可用通用知识" },
];

/** 模式选择持久化；非法值或存储不可用时回到自动。 */
export function readChatMode(): ResearchMode {
  try {
    const raw = localStorage.getItem(CHAT_MODE_KEY);
    if (raw === "auto" || raw === "material" || raw === "tutor") return raw;
  } catch {
    // Storage may be unavailable; keep the default.
  }
  return "auto";
}

export function saveChatMode(mode: ResearchMode): void {
  try {
    localStorage.setItem(CHAT_MODE_KEY, mode);
  } catch {
    // Mode still applies for the current page.
  }
}

/** 自动模式按是否选了资料决定实际回答方式，与后端判定保持一致。 */
export function effectiveChatMode(mode: ResearchMode, documentCount: number): ResearchMode {
  if (mode !== "auto") return mode;
  return documentCount > 0 ? "material" : "tutor";
}

export type ChatWebMode = "material" | "web" | "auto";

/** 对话页联网模式：资料答疑（不联网）/ 联网补充（允许联网）/ 自动（沿用既有自动判定）。 */
export const CHAT_WEB_MODES: { value: ChatWebMode; label: string; hint: string }[] = [
  { value: "material", label: "资料答疑", hint: "只用资料库回答，不联网检索" },
  { value: "web", label: "联网补充", hint: "允许联网检索，补齐资料里没有的内容" },
  { value: "auto", label: "自动", hint: "由系统按资料覆盖度自动判断是否联网" },
];

/** 自动联网是默认档：按本地资料覆盖度自动决定是否联网搜索。 */
export function readChatWebMode(): ChatWebMode {
  try {
    const raw = localStorage.getItem(CHAT_WEB_MODE_KEY);
    if (raw === "material" || raw === "web" || raw === "auto") return raw;
  } catch {
    // Storage may be unavailable; keep the default.
  }
  return "auto";
}

export function saveChatWebMode(mode: ChatWebMode): void {
  try {
    localStorage.setItem(CHAT_WEB_MODE_KEY, mode);
  } catch {
    // Mode still applies for the current page.
  }
}

/**
 * 后端只接受 off / auto / fallback：off 表示绝不联网；auto 交由后端按本地覆盖度判定；
 * fallback 是旧版「联网兜底」取值，语义即「联网补充已开启」，编排上与 auto 走同一条路径。
 */
export function webSearchValue(mode: ChatWebMode): WebSearchMode {
  if (mode === "material") return "off";
  return mode === "auto" ? "auto" : "fallback";
}
