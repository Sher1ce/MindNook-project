/** 渐进增强：仅当浏览器支持 View Transitions API 且未开启减少动效时启用页面过渡。 */
export function canUseViewTransition(): boolean {
  if (typeof document === "undefined" || typeof window === "undefined") return false;
  const doc = document as Document & { startViewTransition?: unknown };
  if (typeof doc.startViewTransition !== "function") return false;
  return !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}
