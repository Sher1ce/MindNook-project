// 皮肤切换系统：主题注册表 + 应用/初始化逻辑。
// 仅公开 paper（纸墨）与 night（夜幕）双主题；旧主题 mist / sunny / cartoon 无闪烁迁移至 paper。
import { syncDesktopTheme } from "./utils/desktopBridge";

export type ThemeId = "paper" | "night";

export interface ThemeSwatch {
  /** 预览卡片底色（画布） */
  canvas: string;
  /** 预览卡片表面色（卡片） */
  ground: string;
  /** 主强调色 */
  accent: string;
  /** 正文色 */
  text: string;
  /** 侧栏底色（浅色主题与画布同色，深色侧栏主题为深色） */
  sidebar: string;
}

/** 每套皮肤的三句界面文案：首屏问候、空态、完成态。 */
export interface ThemeCopy {
  /** 资料库首屏的问候 / 鼓励。 */
  greeting: string;
  /** 空态说明。 */
  empty: string;
  /** 完成态的收尾语。 */
  done: string;
}

export interface Theme {
  id: ThemeId;
  name: string;
  description: string;
  /** 是否深色侧栏 */
  darkSidebar: boolean;
  /** 圆角档描述 */
  radius: string;
  /** 标题字体描述 */
  displayFont: string;
  swatch: ThemeSwatch;
  copy: ThemeCopy;
}

/** 设置页预览元数据；swatch / radius 必须与 index.css 的 :root[data-theme] token 同步。 */
export const THEMES: readonly Theme[] = [
  {
    id: "paper",
    name: "书院纸墨",
    description: "默认 · 宣纸白与松烟黛青",
    darkSidebar: false,
    radius: "面板 12 / 控件 8",
    displayFont: "衬线（Instrument Serif）",
    swatch: { canvas: "#FAF9F6", ground: "#FFFFFF", accent: "#1E4E68", text: "#1A1A18", sidebar: "#F1EFE9" },
    copy: {
      greeting: "温故而知新，今天也翻两页。",
      empty: "书架还空着，先放一份资料进来吧。",
      done: "今日功课已毕，合上书，慢慢回味。",
    },
  },
  {
    id: "night",
    name: "夜幕",
    description: "暗黑旗舰 · 墨黑与松烟青",
    darkSidebar: true,
    radius: "面板 8 / 行 6",
    displayFont: "无衬线 · 等宽数字",
    swatch: { canvas: "#141413", ground: "#1C1B19", accent: "#68A8C8", text: "#F2F0EA", sidebar: "#10100F" },
    copy: {
      greeting: "深夜学习，也留一盏灯。",
      empty: "灯还亮着，先放一份资料再开始。",
      done: "夜深了，今天的灯可以关了。",
    },
  },
];

const STORAGE_KEY = "ui_theme";
const DEFAULT_THEME: ThemeId = "paper";
const LEGACY_PAPER_THEMES = new Set(["mist", "sunny", "cartoon"]);

/** 按 id 取皮肤元数据（含文案），旧主题回退 paper。 */
export function themeById(id: ThemeId | string): Theme {
  const normalized = normalizeTheme(id) ?? DEFAULT_THEME;
  return THEMES.find((theme) => theme.id === normalized) ?? THEMES[0];
}

export function normalizeTheme(value: unknown): ThemeId | null {
  if (typeof value !== "string") return null;
  if (value === "paper" || value === "night") return value;
  if (LEGACY_PAPER_THEMES.has(value)) return "paper";
  return null;
}

function readStoredTheme(): { theme: ThemeId; migrated: boolean } | null {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (!stored) return null;
    const normalized = normalizeTheme(stored);
    if (!normalized) return null;
    return { theme: normalized, migrated: stored !== normalized };
  } catch {
    return null;
  }
}

interface MindNookNativeBridge {
  setTheme?: (theme: string, colorHex: string) => void;
  consumePendingShare?: () => string;
}

declare global {
  interface Window {
    MindNookNative?: MindNookNativeBridge;
  }
}

function syncNativeSystemBars(theme: ThemeId, colorHex: string): void {
  try {
    window.MindNookNative?.setTheme?.(theme, colorHex);
  } catch {
    // Web 端或旧壳无原生桥时静默降级。
  }
}

/** 将主题写到 <html data-theme>，可选持久化到 localStorage。 */
export function applyTheme(id: ThemeId | string, options: { persist?: boolean } = {}): void {
  const { persist = true } = options;
  const safeId = normalizeTheme(id) ?? DEFAULT_THEME;
  const root = document.documentElement;
  const canvas = themeById(safeId).swatch.canvas;
  root.dataset.theme = safeId;
  root.style.backgroundColor = canvas;
  root.style.colorScheme = safeId === "night" ? "dark" : "light";
  if (document.body) {
    document.body.style.backgroundColor = "";
  }
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", canvas);
  syncNativeSystemBars(safeId, canvas);
  syncDesktopTheme(safeId);
  if (persist) {
    try {
      localStorage.setItem(STORAGE_KEY, safeId);
    } catch {
      // 存储不可用时仍可切换，只是不持久化。
    }
  }
}

/** 读取当前生效的主题 id。 */
export function resolveTheme(): ThemeId {
  return normalizeTheme(document.documentElement.dataset.theme) ?? DEFAULT_THEME;
}

/**
 * 启动时初始化：?theme= 查询参数作临时覆盖（不写入 localStorage，便于截图审计），
 * 其次读 localStorage('ui_theme')（旧 mist/sunny/cartoon 无闪烁迁回 paper 并仅在本设备持久化），
 * 均无则缺省 paper（纸墨）。
 */
export function initTheme(): void {
  const fromUrl = new URLSearchParams(window.location.search).get("theme");
  const urlTheme = normalizeTheme(fromUrl);
  if (urlTheme) {
    applyTheme(urlTheme, { persist: false });
    return;
  }
  const stored = readStoredTheme();
  if (stored) {
    applyTheme(stored.theme, { persist: stored.migrated });
    return;
  }
  applyTheme(DEFAULT_THEME, { persist: false });
}

export function setTheme(id: ThemeId): void {
  applyTheme(id, { persist: true });
}
