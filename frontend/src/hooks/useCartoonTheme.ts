import { useEffect, useState } from "react";
import { resolveTheme } from "../theme";

/**
 * 读取当前皮肤是否为 cartoon，并跟随 <html data-theme> 的变化实时更新。
 * 主题由 theme.ts 直接写 DOM 属性（不经 React state），所以这里用 MutationObserver 同步。
 */
export function useCartoonTheme(): boolean {
  const [cartoon, setCartoon] = useState(() => resolveTheme() === "cartoon");

  useEffect(() => {
    const sync = () => setCartoon(resolveTheme() === "cartoon");
    sync();
    const observer = new MutationObserver(sync);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);

  return cartoon;
}
