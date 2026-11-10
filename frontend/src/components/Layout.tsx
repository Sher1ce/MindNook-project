import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { pageContextFromPath, useQuickAskRegister } from "./quickAsk/QuickAskContext";
import { api } from "../api/client";
import type { Health } from "../api/types";
import { Sidebar } from "./Sidebar";
import { CommandPalette } from "./CommandPalette";
export function Layout() {
  const { pathname } = useLocation();
  // 所有页面登记基础上下文，页面和详情组件可补充具体对象。
  useQuickAskRegister(pageContextFromPath(pathname), 0);
  const [health, setHealth] = useState<Health | null>(null);
  const [checked, setChecked] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const content = useRef<HTMLDivElement>(null);
  const [hasHeading, setHasHeading] = useState(false);
  // Loading, empty and error branches may not render a PageHeader. Observe the
  // outlet only so its real h1 replaces the fallback after asynchronous loads.
  useLayoutEffect(() => {
    const element = content.current;
    if (!element) return;
    const update = () => setHasHeading(Boolean(element.querySelector("h1")));
    update();
    const observer = new MutationObserver(update);
    observer.observe(element, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, [pathname]);
  const fallbackTitle = pathname.startsWith("/learning/") ? "学习"
    : pathname.startsWith("/subjects") ? "学科档案"
    : pathname.startsWith("/chat") ? "对话"
    : pathname.startsWith("/practice") ? "练习"
    : pathname === "/" || pathname === "/library" ? "资料库" : "学习工作台";
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.shiftKey && !event.altKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (!event.repeat) setSearchOpen(value => !value);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);
  useEffect(() => {
    let live = true;
    const check = () =>
      api
        .health()
        .then((result) => {
          if (live) setHealth(result);
        })
        .catch(() => {
          if (live) setHealth(null);
        })
        .finally(() => {
          if (live) setChecked(true);
        });
    void check();
    const timer = setInterval(check, 30000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, []);
  return (
    <>
      <a href="#page-main" className="skip-link">跳到主要内容</a>
      <Sidebar health={health} checked={checked} onSearch={() => setSearchOpen(true)} />
      {searchOpen && <CommandPalette onClose={() => setSearchOpen(false)} />}
      <main id="page-main" tabIndex={-1} className="min-h-[calc(100dvh-48px)] min-w-0 bg-canvas md:min-h-screen md:pl-16 lg:pl-60">
        <div className="mx-auto w-full min-w-0 max-w-[1200px] px-4 pb-[calc(var(--mobile-bottom-nav-height,64px)+88px+env(safe-area-inset-bottom))] pt-6 md:px-8 md:pb-28 md:pt-8">
          {!hasHeading && <h1 className="sr-only" data-page-fallback>{fallbackTitle}</h1>}
          <div ref={content} key={pathname} className="page-content min-w-0">
            <Outlet />
          </div>
        </div>
      </main>
    </>
  );
}
