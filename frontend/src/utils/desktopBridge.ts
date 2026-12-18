// 桌面端 PyWebView 桥接工具：拦截外部链接并在系统浏览器中打开，避免 .exe 内整页跳走。

interface PyWebViewDesktopApi {
  open_external_url?: (url: string) => Promise<{ opened?: boolean; error?: string }> | { opened?: boolean; error?: string };
  save_markdown?: (name: string, text: string) => Promise<{ saved?: boolean; cancelled?: boolean; error?: string }>;
  get_desktop_info?: () => Promise<{ is_desktop?: boolean; platform?: string; app?: string }>;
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
