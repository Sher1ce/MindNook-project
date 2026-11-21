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
    id: "cartoon",
    name: "森系绿",
    description: "柔绿画布 · 暖白卡片 · 森林绿",
    darkSidebar: false,
    radius: "面板 16 / 行 10",
    displayFont: "无衬线（Instrument Sans）",
    swatch: { canvas: "#eff5e7", ground: "#fcfdf8", accent: "#14801b", text: "#1f241b", sidebar: "#fcfdf8" },
    copy: {
      greeting: "冲鸭！今天的 XP 还差一点。",
      empty: "背包空空，先装满资料再出发！",
      done: "任务全清！星星都归你了。",
    },
  },
  {
    id: "paper",
    name: "纸墨",
    description: "暖纸底 · 墨字 · 朱砂红/墨绿",
    darkSidebar: false,
    radius: "面板 12 / 控件 8",
    displayFont: "衬线（Instrument Serif）",
    swatch: { canvas: "#f9fafb", ground: "#ffffff", accent: "#333431", text: "#1f201d", sidebar: "#ffffff" },
    copy: {
      greeting: "温故而知新，今天也翻两页。",
      empty: "书架还空着，先放一份资料进来吧。",
      done: "今日功课已毕，合上书，慢慢回味。",
    },
  },
  {
    id: "sunny",
    name: "晴日",
    description: "明亮浅底 · 饱和蓝 · 大圆角",
    darkSidebar: false,
    radius: "面板 24 / 行 14",
    displayFont: "无衬线（Instrument Sans）",
    swatch: { canvas: "#eff8ff", ground: "#ffffff", accent: "#0b63c4", text: "#0f2536", sidebar: "#ffffff" },
    copy: {
      greeting: "今天也要元气满满，先学一点点。",
      empty: "晴空万里，正适合从第一份资料开始。",
      done: "今日任务清零，去晒晒太阳吧。",
    },
  },
  {
    id: "night",
    name: "夜幕",
    description: "浅灰画布 · 深色侧栏 · 电光蓝",
    darkSidebar: true,
    radius: "面板 8 / 行 6",
    displayFont: "无衬线 · 等宽数字",
    swatch: { canvas: "#f2f4f6", ground: "#ffffff", accent: "#1565e0", text: "#12161a", sidebar: "#1b1f24" },
    copy: {
      greeting: "深夜学习，也留一盏灯。",
      empty: "灯还亮着，先放一份资料再开始。",
      done: "夜深了，今天的灯可以关了。",
    },
  },
  {
    id: "mist",
    name: "薄雾",
    description: "冷灰浅青 · 柔和",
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
const THEME_IDS = THEMES.map((theme) => theme.id);

/** 按 id 取皮肤元数据（含文案），未知 id 回退 cartoon。 */
export function themeById(id: ThemeId): Theme {
  return THEMES.find((theme) => theme.id === id) ?? THEMES[0];
}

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

/** 读取当前生效的主题 id（缺省 cartoon 森系绿）。 */
export function resolveTheme(): ThemeId {
  const current = document.documentElement.dataset.theme;
  return isThemeId(current) ? current : "cartoon";
}

/**
 * 启动时初始化：?theme= 查询参数作临时覆盖（不写入 localStorage，便于截图审计），
 * 其次读 localStorage('ui_theme')，均无则缺省 cartoon（森系绿）。
 */
export function initTheme(): void {
  const fromUrl = new URLSearchParams(window.location.search).get("theme");
  if (isThemeId(fromUrl)) {
    applyTheme(fromUrl, { persist: false });
    return;
  }
  applyTheme(readStoredTheme() ?? "cartoon", { persist: false });
}

export function setTheme(id: ThemeId): void {
  applyTheme(id, { persist: true });
}
