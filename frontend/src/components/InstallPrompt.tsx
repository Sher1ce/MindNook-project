/// <reference types="vite/client" />
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useLocation } from "react-router-dom";
import { Button } from "./Button";
import { useToast } from "./Toast";

interface InstallEvent extends Event {
  prompt(): Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

const standalone = () => window.matchMedia("(display-mode: standalone)").matches ||
  Boolean((navigator as Navigator & { standalone?: boolean }).standalone);

export function InstallPrompt() {
  const { pathname } = useLocation();
  const toast = useToast();
  const [prompt, setPrompt] = useState<InstallEvent | null>(null);
  const [installed, setInstalled] = useState(standalone);
  const [installing, setInstalling] = useState(false);
  const [waiting, setWaiting] = useState<ServiceWorker | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const refreshRequested = useRef(false);
  const [footer, setFooter] = useState<Element | null>(null);

  useEffect(() => {
    // Append inside the layout's content column, after the page, without
    // modifying page components or overlaying their controls.
    setFooter(document.querySelector("#page-main > div"));
  }, [pathname]);

  useEffect(() => {
    if (!import.meta.env.PROD) return;
    const onPrompt = (event: Event) => {
      event.preventDefault();
      if (!standalone()) setPrompt(event as InstallEvent);
    };
    const onInstalled = () => { setInstalled(true); setPrompt(null); };
    const display = window.matchMedia("(display-mode: standalone)");
    const onDisplay = () => { if (standalone()) onInstalled(); };
    window.addEventListener("beforeinstallprompt", onPrompt);
    window.addEventListener("appinstalled", onInstalled);
    display.addEventListener("change", onDisplay);
    return () => {
      window.removeEventListener("beforeinstallprompt", onPrompt);
      window.removeEventListener("appinstalled", onInstalled);
      display.removeEventListener("change", onDisplay);
    };
  }, []);

  useEffect(() => {
    if (!import.meta.env.PROD || !("serviceWorker" in navigator)) return;
    let live = true;
    let registration: ServiceWorkerRegistration | undefined;
    let worker: ServiceWorker | null = null;
    const isTyping = () => {
      const el = document.activeElement;
      if (!el) return false;
      const tag = el.tagName;
      return tag === "INPUT" || tag === "TEXTAREA" || (el as HTMLElement).isContentEditable;
    };
    const safeReload = () => {
      try {
        const key = "mindnook.sw_reload_at";
        const last = Number(sessionStorage.getItem(key) || "0");
        if (Date.now() - last < 15_000) return;
        sessionStorage.setItem(key, String(Date.now()));
      } catch { /* ignore storage restrictions */ }
      window.location.reload();
    };
    const onController = () => {
      if (refreshRequested.current || !isTyping()) safeReload();
    };
    const onState = () => {
      if (live && worker?.state === "installed" && navigator.serviceWorker.controller) {
        setWaiting(registration?.waiting ?? worker);
      }
    };
    const onUpdate = () => {
      worker?.removeEventListener("statechange", onState);
      worker = registration?.installing ?? null;
      worker?.addEventListener("statechange", onState);
      onState();
    };
    const check = () => {
      if (document.visibilityState === "visible" && navigator.onLine) {
        void registration?.update().catch(() => { /* Offline is expected. */ });
      }
    };
    navigator.serviceWorker.addEventListener("controllerchange", onController);
    void navigator.serviceWorker.register("/sw.js", { updateViaCache: "none" }).then(result => {
      if (!live) return;
      registration = result;
      if (result.waiting && navigator.serviceWorker.controller) setWaiting(result.waiting);
      result.addEventListener("updatefound", onUpdate);
      onUpdate();
    }).catch(error => console.warn("PWA registration failed", error));
    const timer = window.setInterval(check, 5 * 60 * 1000);
    document.addEventListener("visibilitychange", check);
    window.addEventListener("focus", check);
    window.addEventListener("online", check);
    return () => {
      live = false;
      clearInterval(timer);
      registration?.removeEventListener("updatefound", onUpdate);
      worker?.removeEventListener("statechange", onState);
      navigator.serviceWorker.removeEventListener("controllerchange", onController);
      document.removeEventListener("visibilitychange", check);
      window.removeEventListener("focus", check);
      window.removeEventListener("online", check);
    };
  }, []);

  const install = async () => {
    if (!prompt || installing) return;
    setInstalling(true);
    setPrompt(null); // The event is single use, even after dismissal.
    try {
      await prompt.prompt();
      if ((await prompt.userChoice).outcome === "accepted") setInstalled(true);
    } catch {
      toast("安装未完成，请通过浏览器菜单重试");
    } finally { setInstalling(false); }
  };

  const showInstall = !installed && prompt && ["/library", "/settings"].includes(pathname);
  return <>
    {showInstall && footer && createPortal(
      <div className="mt-8 flex flex-wrap items-center justify-between gap-4 rounded-panel border border-line bg-ground p-4" aria-label="安装应用">
        <p className="text-sm text-muted">安装 MindNook，离线也能打开应用。学习数据仍需联网。</p>
        <Button variant="secondary" busy={installing} onClick={() => void install()}>安装到桌面</Button>
      </div>, footer)}
    {waiting && createPortal(
      <div role="status" aria-live="polite" className="fixed bottom-[calc(var(--mobile-bottom-nav-height,64px)+24px+env(safe-area-inset-bottom))] right-4 z-50 max-w-[calc(100vw-32px)] rounded-row border border-line bg-ground p-4 text-sm text-text shadow-float md:bottom-5">
        <Button variant="secondary" busy={refreshing} onClick={() => {
          setRefreshing(true);
          refreshRequested.current = true;
          waiting.postMessage({ type: "SKIP_WAITING" });
        }}>有新版本，点击刷新</Button>
      </div>, document.body)}
  </>;
}
