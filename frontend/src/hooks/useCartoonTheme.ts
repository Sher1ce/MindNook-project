import { useThemeId } from "./useTheme";

/**
 * 读取当前皮肤是否为 cartoon，并跟随 <html data-theme> 的变化实时更新。
 * 保留这个窄 hook 供已有游戏化组件使用；需要完整皮肤元数据时用 useTheme。
 */
export function useCartoonTheme(): boolean {
  return useThemeId() === "cartoon";
}
