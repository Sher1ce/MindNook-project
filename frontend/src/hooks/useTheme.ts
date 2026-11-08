import { useEffect, useState } from "react";
import { resolveTheme, themeById, type Theme, type ThemeCopy, type ThemeId } from "../theme";

/**
 * 读取当前生效的皮肤 id，并跟随 <html data-theme> 的变化实时更新。
 * 主题由 theme.ts 直接写 DOM 属性（不经 React state），所以这里用 MutationObserver 同步。
 */
export function useThemeId(): ThemeId {
  const [id, setId] = useState<ThemeId>(() => resolveTheme());

  useEffect(() => {
    const sync = () => setId(resolveTheme());
    sync();
    const observer = new MutationObserver(sync);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);

  return id;
}

/** 当前皮肤的完整元数据（名称、圆角、文案等）。 */
export function useTheme(): Theme {
  return themeById(useThemeId());
}

/** 当前皮肤的三句界面文案。 */
export function useThemeCopy(): ThemeCopy {
  return useTheme().copy;
}
