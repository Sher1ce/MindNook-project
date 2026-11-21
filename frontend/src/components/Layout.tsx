import { Suspense, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { pageContextFromPath, useQuickAskRegister } from "./quickAsk/QuickAskContext";
import { api } from "../api/client";
import type { Health, TrialStatus } from "../api/types";
import { Sidebar } from "./Sidebar";
import { RouteFallback } from "./RouteFallback";

const SIDEBAR_COLLAPSE_KEY = "ai-learner.sidebar-collapsed.v1";

export function Layout({ onSearch }: { onSearch: () => void }) {
  const { pathname } = useLocation();
  // 所有页面登记基础上下文，页面和详情组件可补充具体对象。
  useQuickAskRegister(pageContextFromPath(pathname), 0);
  const [health, setHealth] = useState<Health | null>(null);
  const [trial, setTrial] = useState<TrialStatus | null>(null);
  const [checked, setChecked] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => {
    try { return localStorage.getItem(SIDEBAR_COLLAPSE_KEY) === "1"; } catch { return false; }
  });
  const toggleSidebar = () => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      try { localStorage.setItem(SIDEBAR_COLLAPSE_KEY, next ? "1" : "0"); } catch { /* ignore */ }
      return next;
    });
  };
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
    : pathname === "/" || pathname === "/library" ? "首页" : "学习工作台";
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
    void api.getTrialStatus().then((t) => { if (live) setTrial(t); }).catch(() => undefined);
    const timer = setInterval(check, 30000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, []);
  const isFullBleed = pathname === "/" || pathname.startsWith("/chat");
  return (
    <>
      <a href="#page-main" className="skip-link">跳到主要内容</a>
      <Sidebar health={health} checked={checked} collapsed={sidebarCollapsed} onToggleCollapse={toggleSidebar} onSearch={onSearch} />
      <main
        id="page-main"
        tabIndex={-1}
        className={`min-h-[calc(100dvh-48px)] min-w-0 bg-canvas transition-[padding-left] duration-[240ms] ease-[cubic-bezier(0.32,0.72,0,1)] motion-reduce:transition-none md:min-h-screen ${
          sidebarCollapsed ? "md:pl-14" : "md:pl-56"
        }`}
      >
        <div
          className={
            isFullBleed
              ? "flex h-[calc(100dvh-48px)] w-full min-w-0 flex-col overflow-hidden md:h-dvh"
              : "mx-auto w-full min-w-0 max-w-[1200px] px-4 pb-[calc(var(--mobile-bottom-nav-height,64px)+88px+env(safe-area-inset-bottom))] pt-6 md:px-8 md:pb-28 md:pt-8"
          }
        >
          {Boolean(trial?.expires_at) && (
            <div
              role="status"
              className={`${isFullBleed ? "mx-4 mt-3 shrink-0" : "mb-4"} flex flex-wrap items-center justify-between gap-2 rounded-row border px-3.5 py-2 text-xs ${
                trial?.expired
                  ? "border-negative/40 bg-surface text-negative font-medium"
                  : "border-line bg-ground text-muted"
              }`}
            >
              <span>
                {trial?.expired
                  ? `${trial.label || "内测试用版"}已到期，写入与 AI 功能已锁定，请联系作者更新授权。`
                  : `${trial?.label || "内测试用版"} · 剩余 ${trial?.days_left ?? 0} 天`}
              </span>
              {trial?.expires_at && <span>有效期至 {trial.expires_at.slice(0, 10)}</span>}
            </div>
          )}
          {!hasHeading && <h1 className="sr-only" data-page-fallback>{fallbackTitle}</h1>}
          <div ref={content} key={pathname} className={isFullBleed ? "page-content flex min-h-0 min-w-0 flex-1 flex-col" : "page-content min-w-0"}>
            {/* 懒加载页面的 loading 兜底放在内容列里：侧栏/顶栏保持挂载，不整屏白闪。 */}
            <Suspense fallback={<RouteFallback />}>
              <Outlet />
            </Suspense>
          </div>
        </div>
      </main>
    </>
  );
}
