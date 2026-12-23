import { Suspense, lazy, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { MotionConfig } from "motion/react";
import { NotebookPen } from "lucide-react";
import { Outlet, useLocation } from "react-router-dom";
import { pageContextFromPath, useQuickAskRegister } from "./quickAsk/QuickAskContext";
import { api } from "../api/client";
import type { Health, TrialStatus } from "../api/types";
import { hasDesktopWindowControls } from "../utils/desktopBridge";
import { FocusTimerPill } from "./FocusTimerPill";
import { Sidebar } from "./Sidebar";
import { RouteFallback } from "./RouteFallback";
import { BackgroundTasksDrawer, useBackgroundTasks } from "./BackgroundTasksDrawer";

const FeedbackModal = lazy(() => import("./FeedbackModal").then(({ FeedbackModal }) => ({ default: FeedbackModal })));

const SIDEBAR_COLLAPSE_KEY = "ai-learner.sidebar-collapsed.v1";

function subscribeDesktopBridge(onChange: () => void): () => void {
  window.addEventListener("pywebviewready", onChange);
  return () => window.removeEventListener("pywebviewready", onChange);
}

interface LayoutProps {
  onSearch: () => void;
  scratchpadOpen?: boolean;
  onToggleScratchpad?: () => void;
}

export function Layout({ onSearch, scratchpadOpen = false, onToggleScratchpad }: LayoutProps) {
  const { pathname, search } = useLocation();
  const hasDesktopTitleBar = useSyncExternalStore(
    subscribeDesktopBridge,
    hasDesktopWindowControls,
    () => false,
  );
  useEffect(() => {
    if (pathname.startsWith("/settings")) return;
    try {
      sessionStorage.setItem("mindnook.last_workspace_path", `${pathname}${search}`);
    } catch {
      // ignore storage errors
    }
  }, [pathname, search]);

  const [feedbackOpen, setFeedbackOpen] = useState(false);
  const [tasksOpen, setTasksOpen] = useState(false);
  const bgTasks = useBackgroundTasks(tasksOpen);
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
  const [hasHeading, setHasHeading] = useState(false);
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

  const isFullBleed = pathname.startsWith("/chat");

  return (
    <MotionConfig reducedMotion="user">
      <a href="#page-main" className="skip-link">跳到主要内容</a>
      <Sidebar
        health={health}
        checked={checked}
        collapsed={sidebarCollapsed}
        onToggleCollapse={toggleSidebar}
        onSearch={onSearch}
        onOpenFeedback={() => setFeedbackOpen(true)}
        onOpenTasks={() => setTasksOpen(true)}
        activeTaskCount={bgTasks.activeCount}
        pendingApprovalCount={bgTasks.pendingApprovalCount}
      />
      <BackgroundTasksDrawer
        open={tasksOpen}
        onClose={() => setTasksOpen(false)}
        tasks={bgTasks.tasks}
        loading={bgTasks.loading}
        error={bgTasks.error}
        source={bgTasks.source}
        onRefresh={() => void bgTasks.refresh(false)}
      />
      {feedbackOpen && (
        <Suspense fallback={null}>
          <FeedbackModal onClose={() => setFeedbackOpen(false)} />
        </Suspense>
      )}
      <main
        id="page-main"
        tabIndex={-1}
        className={`min-h-[calc(100dvh-var(--mobile-header-height))] min-w-0 bg-transparent pt-[var(--desktop-titlebar-height)] transition-[padding-left] duration-[240ms] ease-[cubic-bezier(0.32,0.72,0,1)] motion-reduce:transition-none md:min-h-dvh ${
          sidebarCollapsed ? "md:pl-14" : "md:pl-[210px]"
        }`}
      >
        <div
          className={
            isFullBleed
              ? "flex h-[calc(100dvh-var(--desktop-titlebar-height)-var(--mobile-header-height))] w-full min-w-0 flex-col overflow-hidden md:h-[calc(100dvh-var(--desktop-titlebar-height))]"
              : `mx-auto w-full min-w-0 max-w-[1040px] px-4 pb-[calc(var(--mobile-bottom-nav-height,0px)+72px+env(safe-area-inset-bottom))] md:px-7 md:pb-16 ${
                  hasDesktopTitleBar ? "pt-5 md:pt-7" : "pt-3 md:pt-4"
                }`
          }
        >
          {!hasDesktopTitleBar && (
            <div
              className={
                isFullBleed
                  ? "flex shrink-0 items-center justify-end gap-1.5 border-b border-rule/70 px-4 py-1.5"
                  : "mb-2 flex items-center justify-end gap-1.5"
              }
            >
              <FocusTimerPill />
              {onToggleScratchpad && (
                <button
                  type="button"
                  aria-pressed={scratchpadOpen}
                  aria-label="打开或收起演草纸"
                  title="演草纸 (Ctrl+Shift+S / Alt+N)"
                  onClick={onToggleScratchpad}
                  className={`mn-press inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-[12px] transition-colors ${
                    scratchpadOpen
                      ? "border-accent/35 bg-accent-soft font-medium text-accent"
                      : "border-line bg-ground/90 text-muted hover:border-control hover:text-text"
                  }`}
                >
                  <NotebookPen size={13} aria-hidden="true" />
                  <span>演草纸</span>
                </button>
              )}
            </div>
          )}
          {Boolean(trial?.expires_at) && (
            <div
              role="status"
              className={`${isFullBleed ? "mx-4 mt-3 shrink-0" : "mb-4"} flex flex-wrap items-center justify-between gap-2 rounded-row border px-3.5 py-2 text-xs ${
                trial?.expired
                  ? "border-cinnabar/40 bg-surface font-medium text-cinnabar"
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
