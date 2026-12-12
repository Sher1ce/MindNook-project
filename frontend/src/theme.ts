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
    name: "纸墨",
    description: "默认 · 象牙白与陶烬橙",
    darkSidebar: false,
    radius: "面板 12 / 控件 8",
    displayFont: "衬线（Instrument Serif）",
    swatch: { canvas: "#faf9f5", ground: "#ffffff", accent: "#af4e2d", text: "#141413", sidebar: "#faf9f5" },
    copy: {
      greeting: "温故而知新，今天也翻两页。",
      empty: "书架还空着，先放一份资料进来吧。",
      done: "今日功课已毕，合上书，慢慢回味。",
    },
  },
  {
    id: "night",
    name: "夜幕",
    description: "暗黑旗舰 · 暖黑陶橙",
    darkSidebar: true,
    radius: "面板 8 / 行 6",
    displayFont: "无衬线 · 等宽数字",
    swatch: { canvas: "#141413", ground: "#1c1b19", accent: "#d97757", text: "#f3f1eb", sidebar: "#161514" },
    copy: {
      greeting: "深夜学习，也留一盏灯。",
      empty: "灯还亮着，先放一份资料再开始。",
      done: "夜深了，今天的灯可以关了。",
    },
  },
  {
    id: "mist",
    name: "薄雾",
    description: "清冷极简 · 冷灰浅青",
    darkSidebar: false,
    radius: "面板 16 / 行 8",
    displayFont: "衬线（Instrument Serif）",
    swatch: { canvas: "#eef1f3", ground: "#fbfcfd", accent: "#2e6e72", text: "#1c2a30", sidebar: "#fbfcfd" },
    copy: {
      greeting: "慢慢来，比较快。",
      empty: "雾还没散，先放一份资料，等它慢慢清晰。",
      done: "雾散了，今天到这里就很好。",
    },
  },
];

const STORAGE_KEY = "ui_theme";
const DEFAULT_THEME: ThemeId = "paper";
const THEME_IDS = THEMES.map((theme) => theme.id);

/** 按 id 取皮肤元数据（含文案），旧主题回退 paper。 */
export function themeById(id: ThemeId): Theme {
  return THEMES.find((theme) => theme.id === id) ?? THEMES[0];
}

function isThemeId(value: unknown): value is ThemeId {
  return typeof value === "string" && (THEME_IDS.includes(value as ThemeId) || value === "sunny" || value === "cartoon");
}

function readStoredTheme(): ThemeId | null {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    return isThemeId(stored) && THEME_IDS.includes(stored) ? stored : null;
  } catch {
    return null;
  }
}

/** 将主题写到 <html data-theme>，可选持久化到 localStorage。 */
export function applyTheme(id: ThemeId, options: { persist?: boolean } = {}): void {
  const { persist = true } = options;
  const root = document.documentElement;
  root.dataset.theme = id;
  const canvas = getComputedStyle(root).getPropertyValue("--canvas").trim() || themeById(id).swatch.canvas;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", canvas);
  if (persist) {
    try {
      localStorage.setItem(STORAGE_KEY, id);
    } catch {
      // 存储不可用时仍可切换，只是不持久化。
    }
  }
}

/** 读取当前生效的主题 id。 */
export function resolveTheme(): ThemeId {
  const current = document.documentElement.dataset.theme;
  return isThemeId(current) ? current : DEFAULT_THEME;
}

/**
 * 启动时初始化：?theme= 查询参数作临时覆盖（不写入 localStorage，便于截图审计），
 * 其次读 localStorage('ui_theme')，均无则缺省 paper（纸墨）。
 */
export function initTheme(): void {
  const fromUrl = new URLSearchParams(window.location.search).get("theme");
  if (isThemeId(fromUrl)) {
    applyTheme(fromUrl, { persist: false });
    return;
  }
  applyTheme(readStoredTheme() ?? DEFAULT_THEME, { persist: false });
}

export function setTheme(id: ThemeId): void {
  applyTheme(id, { persist: true });
}
