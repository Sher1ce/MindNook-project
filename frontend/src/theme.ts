// 皮肤切换系统：主题注册表 + 应用/初始化逻辑。
// 实际 token 由 index.css 的 :root[data-theme=...] 覆盖；此处仅维护元数据与切换入口。

export type ThemeId = "paper" | "sunny" | "night" | "mist" | "cartoon";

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
}

export const THEMES: readonly Theme[] = [
  {
    id: "paper",
    name: "纸墨",
    description: "暖纸底 · 墨字 · 朱砂红/墨绿",
    darkSidebar: false,
    radius: "面板 22 / 行 10",
    displayFont: "衬线（Instrument Serif）",
    swatch: { canvas: "#f9fafb", ground: "#ffffff", accent: "#333431", text: "#1f201d", sidebar: "#ffffff" },
  },
  {
    id: "sunny",
    name: "晴日",
    description: "明亮浅底 · 饱和蓝 · 大圆角",
    darkSidebar: false,
    radius: "面板 24 / 行 14",
    displayFont: "无衬线（Instrument Sans）",
    swatch: { canvas: "#eff8ff", ground: "#ffffff", accent: "#0b63c4", text: "#0f2536", sidebar: "#ffffff" },
  },
  {
    id: "night",
    name: "夜幕",
    description: "浅灰画布 · 深色侧栏 · 电光蓝",
    darkSidebar: true,
    radius: "面板 8 / 行 6",
    displayFont: "无衬线 · 等宽数字",
    swatch: { canvas: "#f2f4f6", ground: "#ffffff", accent: "#1565e0", text: "#12161a", sidebar: "#1b1f24" },
  },
  {
    id: "mist",
    name: "薄雾",
    description: "冷灰浅青 · 柔和",
    darkSidebar: false,
    radius: "面板 16 / 行 8",
    displayFont: "衬线（Instrument Serif）",
    swatch: { canvas: "#eef1f3", ground: "#fbfcfd", accent: "#2e6e72", text: "#1c2a30", sidebar: "#fbfcfd" },
  },
  {
    id: "cartoon",
    name: "卡通",
    description: "明艳多色 · 粗描边 · 大圆角",
    darkSidebar: false,
    radius: "面板 28 / 行 16",
    displayFont: "无衬线（Instrument Sans）",
    swatch: { canvas: "#f3f8ea", ground: "#ffffff", accent: "#2c8429", text: "#1f241b", sidebar: "#ffffff" },
  },
];

const STORAGE_KEY = "ui_theme";
const THEME_IDS = THEMES.map((theme) => theme.id);

function isThemeId(value: unknown): value is ThemeId {
  return typeof value === "string" && (THEME_IDS as string[]).includes(value);
}

function readStoredTheme(): ThemeId | null {
  try {
    return isThemeId(localStorage.getItem(STORAGE_KEY)) ? (localStorage.getItem(STORAGE_KEY) as ThemeId) : null;
  } catch {
    return null;
  }
}

/** 将主题写到 <html data-theme>，可选持久化到 localStorage。 */
export function applyTheme(id: ThemeId, options: { persist?: boolean } = {}): void {
  const { persist = true } = options;
  document.documentElement.dataset.theme = id;
  if (persist) {
    try {
      localStorage.setItem(STORAGE_KEY, id);
    } catch {
      // 存储不可用时仍可切换，只是不持久化。
    }
  }
}

/** 读取当前生效的主题 id（缺省 paper）。 */
export function resolveTheme(): ThemeId {
  const current = document.documentElement.dataset.theme;
  return isThemeId(current) ? current : "paper";
}

/**
 * 启动时初始化：?theme= 查询参数作临时覆盖（不写入 localStorage，便于截图审计），
 * 其次读 localStorage('ui_theme')，均无则缺省 paper。
 */
export function initTheme(): void {
  const fromUrl = new URLSearchParams(window.location.search).get("theme");
  if (isThemeId(fromUrl)) {
    applyTheme(fromUrl, { persist: false });
    return;
  }
  applyTheme(readStoredTheme() ?? "paper", { persist: false });
}

export function setTheme(id: ThemeId): void {
  applyTheme(id, { persist: true });
}
