// 桌面端 PyWebView 桥接工具：拦截外部链接并在系统浏览器中打开，避免 .exe 内整页跳走。

interface PyWebViewDesktopApi {
  open_external_url?: (url: string) => Promise<{ opened?: boolean; error?: string }> | { opened?: boolean; error?: string };
  save_markdown?: (name: string, text: string) => Promise<{ saved?: boolean; cancelled?: boolean; error?: string }>;
  get_desktop_info?: () => Promise<{ is_desktop?: boolean; platform?: string; app?: string }>;
  window_minimize?: () => Promise<{ ok?: boolean }> | { ok?: boolean };
  window_toggle_maximize?: () => Promise<{ maximized?: boolean }> | { maximized?: boolean };
  window_close?: () => Promise<{ ok?: boolean }> | { ok?: boolean };
  window_is_maximized?: () => Promise<{ maximized?: boolean }> | { maximized?: boolean };
  sync_theme?: (theme: string) => Promise<{ ok?: boolean; theme?: string }> | { ok?: boolean; theme?: string };
}

declare global {
  interface Window {
    pywebview?: {
      api?: PyWebViewDesktopApi;
    };
  }
}

export function hasDesktopExternalOpener(): boolean {
  return typeof window !== "undefined" && typeof window.pywebview?.api?.open_external_url === "function";
}

export function hasDesktopWindowControls(): boolean {
  if (typeof window === "undefined") return false;
  const api = window.pywebview?.api;
  return (
    typeof api?.window_minimize === "function"
    && typeof api?.window_toggle_maximize === "function"
    && typeof api?.window_close === "function"
  );
}

export async function minimizeDesktopWindow(): Promise<void> {
  if (!hasDesktopWindowControls()) return;
  try {
    await window.pywebview?.api?.window_minimize?.();
  } catch {
    // 桌面桥不可用时静默忽略
  }
}

export async function toggleMaximizeDesktopWindow(): Promise<boolean> {
  if (!hasDesktopWindowControls()) return false;
  try {
    const result = await window.pywebview?.api?.window_toggle_maximize?.();
    return Boolean(result?.maximized);
  } catch {
    return false;
  }
}

export async function closeDesktopWindow(): Promise<void> {
  if (!hasDesktopWindowControls()) return;
  try {
    await window.pywebview?.api?.window_close?.();
  } catch {
    // 桌面桥不可用时静默忽略
  }
}

export async function isDesktopWindowMaximized(): Promise<boolean> {
  if (typeof window === "undefined" || typeof window.pywebview?.api?.window_is_maximized !== "function") {
    return false;
  }
  try {
    const result = await window.pywebview.api.window_is_maximized();
    return Boolean(result?.maximized);
  } catch {
    return false;
  }
}

export function syncDesktopTheme(theme: string): void {
  if (typeof window === "undefined" || typeof window.pywebview?.api?.sync_theme !== "function") {
    return;
  }
  try {
    void window.pywebview.api.sync_theme(theme);
  } catch {
    // 桌面桥不可用时静默忽略
  }
}

export function openExternalUrl(url: string): boolean {
  if (!hasDesktopExternalOpener()) return false;
  try {
    void window.pywebview!.api!.open_external_url!(url);
    return true;
  } catch {
    return false;
  }
}

let installed = false;

/**
 * 安装全局外链点击拦截：当运行在 PyWebView 桌面壳中且存在 open_external_url 桥接时，
 * 所有指向外部源（http/https 且异源）的普通 <a> 点击都会转交系统浏览器打开。
 */
export function installDesktopExternalLinkHandler(): () => void {
  if (typeof document === "undefined" || installed) return () => {};
  installed = true;

  const onClick = (event: MouseEvent) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    if (!hasDesktopExternalOpener()) return;
    const target = event.target;
    if (!(target instanceof Element)) return;
    const anchor = target.closest("a[href]");
    if (!(anchor instanceof HTMLAnchorElement)) return;
    if (anchor.hasAttribute("download")) return;

    const rawHref = anchor.getAttribute("href")?.trim();
    if (!rawHref || rawHref.startsWith("#") || rawHref.startsWith("mailto:") || rawHref.startsWith("tel:")) {
      return;
    }

    let resolved: URL;
    try {
      resolved = new URL(anchor.href, window.location.href);
    } catch {
      return;
    }

    if (resolved.protocol !== "http:" && resolved.protocol !== "https:") return;
    if (resolved.origin === window.location.origin) return;

    if (openExternalUrl(resolved.href)) {
      event.preventDefault();
    }
  };

  document.addEventListener("click", onClick);
  return () => {
    document.removeEventListener("click", onClick);
    installed = false;
  };
}
