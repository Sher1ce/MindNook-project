import { Suspense, lazy, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { MessageSquarePlus } from "lucide-react";
import { LayoutGroup, motion, MotionConfig } from "motion/react";
import { Outlet, useLocation } from "react-router-dom";
import { pageContextFromPath, useQuickAskRegister } from "./quickAsk/QuickAskContext";
import { api } from "../api/client";
import type { Health, TrialStatus } from "../api/types";
import { Sidebar } from "./Sidebar";
import { RouteFallback } from "./RouteFallback";
import { uiSpring } from "./chat/motion";

const FeedbackModal = lazy(() => import("./FeedbackModal").then(({ FeedbackModal }) => ({ default: FeedbackModal })));

// Sidebar owns both copies of the navigation. Anchor actions to their existing settings footers.
function useSidebarFooters() {
  const [footers, setFooters] = useState<HTMLElement[]>([]);
  useLayoutEffect(() => {
    const selector = 'aside[aria-label="应用侧栏"] a[href="/settings"], #mobile-navigation a[href="/settings"]';
    const sync = () => {
      const next = Array.from(document.querySelectorAll<HTMLAnchorElement>(selector))
        .flatMap((link) => link.parentElement ? [link.parentElement] : []);
      setFooters((old) => old.length === next.length && old.every((item, index) => item === next[index]) ? old : next);
    };
    sync();
    const observer = new MutationObserver(sync);
    const desktop = document.querySelector('aside[aria-label="应用侧栏"]');
    if (desktop?.parentElement) observer.observe(desktop.parentElement, { childList: true });
    if (desktop) observer.observe(desktop, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, []);
  return footers;
}

function useSidebarStreamIndicators() {
  useEffect(() => {
    let titles: string[] = [];
    const selector = 'div[class~="group/session"] > button[title]';
    const sync = () => {
      for (const panel of document.querySelectorAll('aside[aria-label="应用侧栏"], #mobile-navigation')) {
        const buttons = [...panel.querySelectorAll<HTMLButtonElement>(selector)];
        for (const button of buttons) {
          button.toggleAttribute("data-agent-running", titles.includes(button.title)
            && buttons.filter((other) => other.title === button.title).length === 1);
        }
      }
    };
    const update = (event: Event) => {
      titles = (event as CustomEvent<string[]>).detail;
      sync();
    };
    const observer = new MutationObserver(sync);
    observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["title"] });
    window.addEventListener("mindnook:streaming-titles", update);
    return () => {
      observer.disconnect();
      window.removeEventListener("mindnook:streaming-titles", update);
    };
  }, []);
}

const SIDEBAR_COLLAPSE_KEY = "ai-learner.sidebar-collapsed.v1";

function useActiveNavigationLinks(root: React.RefObject<HTMLDivElement>) {
  const [links, setLinks] = useState<HTMLAnchorElement[]>([]);
  useLayoutEffect(() => {
    const shell = root.current;
    if (!shell) return;
    const sync = () => {
      const next = Array.from(shell.querySelectorAll<HTMLAnchorElement>('a.nav-link[aria-current="page"]'));
      setLinks((old) => old.length === next.length && old.every((link, index) => link === next[index]) ? old : next);
    };
    sync();
    const observer = new MutationObserver(sync);
    observer.observe(shell, { childList: true, subtree: true, attributes: true, attributeFilter: ["aria-current"] });
    return () => observer.disconnect();
  }, [root]);
  return links;
}

function NavigationIndicator({ links }: { links: HTMLAnchorElement[] }) {
  return (
    <LayoutGroup id="app-navigation">
      {links.map((link) => {
        const surface = link.closest("#mobile-navigation") ? "mobile" : "desktop";
        return createPortal(
          <motion.span aria-hidden="true" layoutId={surface} transition={uiSpring}
            className="navigation-indicator pointer-events-none absolute inset-0 -z-10 rounded-row bg-active" />,
          link, surface,
        );
      })}
    </LayoutGroup>
  );
}

export function Layout({ onSearch }: { onSearch: () => void }) {
  const { pathname, search } = useLocation();
  useEffect(() => {
    if (pathname.startsWith("/settings")) return;
    try {
      sessionStorage.setItem("mindnook.last_workspace_path", `${pathname}${search}`);
    } catch {
      // ignore storage errors
    }
  }, [pathname, search]);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const footers = useSidebarFooters();
  useSidebarStreamIndicators();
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
  useEffect(() => {
    const collapse = () => setSidebarCollapsed(true);
    window.addEventListener("mindnook:collapse-sidebar", collapse);
    return () => window.removeEventListener("mindnook:collapse-sidebar", collapse);
  }, []);
  const content = useRef<HTMLDivElement>(null);
  const navigation = useRef<HTMLDivElement>(null);
  const activeNavigationLinks = useActiveNavigationLinks(navigation);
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
    <MotionConfig reducedMotion="user">
      <a href="#page-main" className="skip-link">跳到主要内容</a>
      <div ref={navigation} className="contents [&_.nav-link]:relative [&_.nav-link]:isolate">
        <Sidebar health={health} checked={checked} collapsed={sidebarCollapsed} onToggleCollapse={toggleSidebar} onSearch={onSearch} />
        <NavigationIndicator links={activeNavigationLinks} />
      </div>
      {footers.map((footer) => {
        const mobile = Boolean(footer.closest("#mobile-navigation"));
        const slim = !mobile && sidebarCollapsed;
        return createPortal(
          <button type="button" title="反馈" aria-label="反馈" onClick={() => setFeedbackOpen(true)}
            className={"nav-link flex items-center gap-1.5 rounded-row text-[13px] text-muted hover:bg-surface hover:text-text "
              + (mobile ? "h-11 px-2" : slim ? "h-8 w-full justify-center" : "h-8 px-2")}>
            <MessageSquarePlus size={15} aria-hidden="true" />
            {!slim && <span className="whitespace-nowrap">反馈</span>}
          </button>, footer, mobile ? "mobile-feedback" : "desktop-feedback",
        );
      })}
      {feedbackOpen && (
        <Suspense fallback={null}>
          <FeedbackModal onClose={() => setFeedbackOpen(false)} />
        </Suspense>
      )}
      <main
        id="page-main"
        tabIndex={-1}
        className={`min-h-[calc(100dvh-var(--mobile-header-height))] min-w-0 bg-canvas transition-[padding-left] duration-[240ms] ease-[cubic-bezier(0.32,0.72,0,1)] motion-reduce:transition-none md:min-h-dvh ${
          sidebarCollapsed ? "md:pl-14" : "md:pl-56"
        }`}
      >
        <div
          className={
            isFullBleed
              ? "flex h-[calc(100dvh-var(--mobile-header-height))] w-full min-w-0 flex-col overflow-hidden md:h-dvh"
              : "mx-auto w-full min-w-0 max-w-[1200px] px-4 pb-[calc(var(--mobile-bottom-nav-height,0px)+88px+env(safe-area-inset-bottom))] pt-6 md:px-8 md:pb-28 md:pt-8"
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
              {trial?.expires_at && <span className="tabular-nums">有效期至 {trial.expires_at.slice(0, 10)}</span>}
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
    </MotionConfig>
  );
}
