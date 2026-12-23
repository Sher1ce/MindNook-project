import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { LayoutGroup, motion } from "motion/react";
import {
  BarChart3, BookOpen, Compass, FileText, Menu, MessageSquare,
  PanelLeftClose, PanelLeftOpen, Plus, Search, X,
} from "lucide-react";
import { api } from "../api/client";
import type { ChatSession, Health, Subject } from "../api/types";
import { AUTO_DRAFTS_CHANGED_EVENT } from "../utils/sessionAutoExtract";
import { useAuth } from "../contexts/AuthContext";
import { useAgentStream } from "./chat/AgentStreamContext";
import { uiSpring } from "./chat/motion";
import { SidebarFooter } from "./sidebar/SidebarFooter";
import { SidebarSessions } from "./sidebar/SidebarSessions";
import { NewNotebookModal } from "./courses/NewNotebookModal";
import { useToast } from "./Toast";

const SESSIONS_OPEN_KEY = "ai_learner_sidebar_sessions_open_v1";

type PrimaryDomain = {
  to: string;
  label: string;
  shortcut: string;
  Icon: typeof Compass;
  match: (pathname: string) => boolean;
};

const PRIMARY_DOMAINS: PrimaryDomain[] = [
  {
    to: "/",
    label: "今天学什么",
    shortcut: "⌘1",
    Icon: Compass,
    match: (p) => p === "/",
  },
  {
    to: "/courses",
    label: "我的课程",
    shortcut: "⌘2",
    Icon: BookOpen,
    match: (p) =>
      p === "/courses" || p.startsWith("/courses/") ||
      p === "/subjects" || p.startsWith("/subjects/") ||
      p === "/learning" || p.startsWith("/learning/") ||
      p === "/teaching" || p.startsWith("/teaching/") ||
      p === "/library" || p.startsWith("/library/"),
  },
  {
    to: "/report",
    label: "学习报告",
    shortcut: "⌘3",
    Icon: BarChart3,
    match: (p) =>
      p === "/report" || p === "/memories" || p === "/wisdom" ||
      p === "/knowledge" || p.startsWith("/knowledge/"),
  },
];

const SUBJECT_DOT_VARS = [
  "var(--accent)",
  "var(--jade)",
  "var(--amber)",
  "var(--cinnabar)",
];

const PAGE_TITLES: Record<string, string> = {
  "/": "今天学什么",
  "/courses": "我的课程",
  "/report": "学习报告",
  "/chat": "自由对话",
  "/library": "资料库",
  "/subjects": "学科档案",
  "/practice": "练习与复习",
  "/english": "英语学习",
  "/cards": "复习卡片",
  "/knowledge": "知识点",
  "/knowledge/heatmap": "掌握热力图",
  "/memories": "学习报告",
  "/wisdom": "学习报告",
  "/notes/archive": "课程笔记",
  "/papers": "论文精读",
  "/ocr": "拍题答疑",
  "/settings": "设置",
};

type NavigationProps = {
  health: Health | null;
  checked: boolean;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
  onSearch: () => void;
  onOpenFeedback: () => void;
  onOpenTasks?: () => void;
  activeTaskCount?: number;
  pendingApprovalCount?: number;
};

function NavIndicator({ layoutId }: { layoutId: string }) {
  return (
    <motion.span
      aria-hidden="true"
      layoutId={layoutId}
      transition={uiSpring}
      className="navigation-indicator pointer-events-none absolute inset-0 -z-10 rounded-row bg-[var(--sidebar-active)]"
    />
  );
}

function Navigation({
  health,
  checked: _checked,
  collapsed = false,
  onToggleCollapse,
  onSearch,
  onOpenFeedback,
  onOpenTasks,
  activeTaskCount = 0,
  pendingApprovalCount = 0,
  mobile = false,
  onNavigate,
  closeButton,
}: NavigationProps & { mobile?: boolean; onNavigate?: () => void; closeButton?: ReactNode }) {
  const { pathname, search } = useLocation();
  const navigate = useNavigate();
  const toast = useToast();
  const { user } = useAuth();
  const { views } = useAgentStream();
  const streamingSessionIds = useMemo(() => new Set(views.keys()), [views]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [sessionsOpen, setSessionsOpen] = useState<boolean>(() => {
    try { return localStorage.getItem(SESSIONS_OPEN_KEY) !== "0"; } catch { return true; }
  });
  const [recentSessions, setRecentSessions] = useState<ChatSession[]>([]);
  const [creatingSession, setCreatingSession] = useState(false);
  const [newNotebookOpen, setNewNotebookOpen] = useState(false);
  const [pendingAutoDraftCount, setPendingAutoDraftCount] = useState(0);

  const version = health?.version || "";
  const slim = !mobile && collapsed;
  const isChatRoute = pathname.startsWith("/chat");
  const indicatorLayoutId = mobile ? "nav-active-mobile" : "nav-active-desktop";
  const linkClass = `nav-link relative isolate flex ${
    mobile ? "h-10 px-3 text-sm" : slim ? "h-8 justify-center px-0 text-[13px]" : "h-8 px-2.5 text-[13px]"
  } items-center gap-2 rounded-row border border-transparent`;
  const activeSessionId = new URLSearchParams(search).get("session");
  const activeSubjectId = pathname.startsWith("/subjects/")
    ? decodeURIComponent(pathname.slice("/subjects/".length).split("/")[0] || "")
    : pathname.startsWith("/courses/")
      ? decodeURIComponent(pathname.slice("/courses/".length).split("/")[0] || "")
      : new URLSearchParams(search).get("subject_id");

  const loadSubjects = useCallback(() => {
    void api.listSubjects()
      .then((list) => setSubjects(list))
      .catch(() => undefined);
  }, []);

  const loadRecentSessions = useCallback(() => {
    void api.sessions()
      .then((list) => setRecentSessions(list.filter((s) => s.title !== "快捷提问")))
      .catch(() => undefined);
  }, []);

  useEffect(() => { loadSubjects(); }, [loadSubjects, pathname]);
  useEffect(() => {
    const onSubjectsChanged = () => loadSubjects();
    window.addEventListener("mindnook:subjects-changed", onSubjectsChanged);
    return () => window.removeEventListener("mindnook:subjects-changed", onSubjectsChanged);
  }, [loadSubjects]);

  const loadAutoDraftCount = useCallback(() => {
    void api.listNotes({ status: "draft", limit: 50 })
      .then((page) => {
        if (typeof page.pending_auto_draft_count === "number") {
          setPendingAutoDraftCount(Math.max(0, page.pending_auto_draft_count));
        } else {
          setPendingAutoDraftCount(page.items.filter((item) => item.origin === "ai_draft").length);
        }
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => { loadAutoDraftCount(); }, [loadAutoDraftCount, pathname]);
  useEffect(() => {
    const onAutoDraftsChanged = (event: Event) => {
      const detail = (event as CustomEvent<{ count?: number }>).detail;
      if (typeof detail?.count === "number") {
        setPendingAutoDraftCount(Math.max(0, detail.count));
      } else {
        loadAutoDraftCount();
      }
    };
    window.addEventListener(AUTO_DRAFTS_CHANGED_EVENT, onAutoDraftsChanged);
    return () => window.removeEventListener(AUTO_DRAFTS_CHANGED_EVENT, onAutoDraftsChanged);
  }, [loadAutoDraftCount]);

  useEffect(() => {
    if (isChatRoute) loadRecentSessions();
  }, [isChatRoute, loadRecentSessions, pathname]);

  useEffect(() => {
    const onSessionsChanged = () => { if (isChatRoute) loadRecentSessions(); };
    window.addEventListener("ai-learner:sessions-changed", onSessionsChanged);
    return () => window.removeEventListener("ai-learner:sessions-changed", onSessionsChanged);
  }, [isChatRoute, loadRecentSessions]);

  const toggleSessionsOpen = () => {
    setSessionsOpen((prev) => {
      const next = !prev;
      try { localStorage.setItem(SESSIONS_OPEN_KEY, next ? "1" : "0"); } catch { /* ignore */ }
      return next;
    });
  };

  async function handleCreateSession() {
    if (creatingSession) return;
    setCreatingSession(true);
    try {
      const created = await api.createSession();
      setRecentSessions((old) => [created, ...old.filter((s) => s.id !== created.id)]);
      setSessionsOpen(true);
      window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "sidebar" } }));
      onNavigate?.();
      navigate(`/chat?session=${encodeURIComponent(created.id)}`);
    } catch (cause) {
      toast(cause);
    } finally {
      setCreatingSession(false);
    }
  }

  return (
    <LayoutGroup id={mobile ? "sidebar-mobile" : "sidebar-desktop"}>
      <div className={mobile ? "flex h-full min-h-0 flex-col bg-sidebar" : "flex h-full flex-col"}>
        <div className={`flex shrink-0 ${slim ? "flex-col items-center gap-1.5 py-2.5" : "h-12 items-center justify-between px-3"}`}>
          <NavLink to="/" onClick={onNavigate} aria-label="MindNook 首页" className="flex min-w-0 items-center gap-2">
            <span
              aria-hidden="true"
              className="grid h-6 w-6 shrink-0 place-items-center rounded-[6px] bg-accent font-sans text-[12px] font-semibold leading-none text-accent-ink"
            >
              M
            </span>
            {!slim && <span className="truncate text-[14px] font-semibold tracking-tight text-text">MindNook</span>}
          </NavLink>
          <div className="flex items-center gap-0.5">
            {!slim && !mobile && (
              <button
                type="button"
                aria-label="全局搜索 (⌘K)"
                title="全局搜索 (⌘K)"
                onClick={() => { onNavigate?.(); onSearch(); }}
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-control text-muted transition-colors hover:bg-[var(--sidebar-hover)] hover:text-text"
              >
                <Search size={14} aria-hidden="true" />
              </button>
            )}
            {!mobile && onToggleCollapse && (
              <button
                type="button"
                aria-label={slim ? "展开左侧边栏" : "收起左侧边栏"}
                title={slim ? "展开侧边栏" : "收起侧边栏"}
                onClick={onToggleCollapse}
                className="hidden h-7 w-7 shrink-0 items-center justify-center rounded-control text-muted transition-colors hover:bg-[var(--sidebar-hover)] hover:text-text md:flex"
              >
                {slim ? <PanelLeftOpen size={14} /> : <PanelLeftClose size={14} />}
              </button>
            )}
            {closeButton}
          </div>
        </div>

        <nav aria-label="主导航" className={`min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain py-1.5 ${slim ? "px-1.5" : "px-2.5"}`}>
          <div className="space-y-0.5">
            {PRIMARY_DOMAINS.map(({ to, label, shortcut, Icon, match }) => {
              const active = match(pathname);
              return (
                <Link
                  key={to}
                  to={to}
                  title={`${label} (${shortcut})`}
                  aria-label={label}
                  aria-current={active ? "page" : undefined}
                  className={linkClass}
                  onClick={onNavigate}
                >
                  {active && <NavIndicator layoutId={indicatorLayoutId} />}
                  <Icon size={15} className="shrink-0" aria-hidden="true" />
                  {!slim && <span className="truncate">{label}</span>}
                  {!slim && !mobile && (
                    <kbd className={`ml-auto font-sans text-[11px] font-normal tabular-nums ${active ? "text-[var(--sidebar-active-text)]/75" : "text-muted/70"}`}>
                      {shortcut}
                    </kbd>
                  )}
                </Link>
              );
            })}
          </div>

          {!slim && (
            <div className="border-t border-[var(--sidebar-border)]/80 pt-2.5">
              <div className="mb-1 flex items-center justify-between px-2">
                <Link
                  to="/subjects"
                  onClick={onNavigate}
                  title="管理全部学科"
                  className="text-[11px] font-medium tracking-wide text-muted transition-colors hover:text-text"
                >
                  在学学科
                </Link>
                <button
                  type="button"
                  onClick={() => setNewNotebookOpen(true)}
                  title="新建学科笔记本"
                  aria-label="新建学科笔记本"
                  className="inline-flex h-5 items-center gap-0.5 rounded-control px-1.5 text-[11px] font-medium text-muted transition-colors hover:bg-[var(--sidebar-hover)] hover:text-accent"
                >
                  <Plus size={11} aria-hidden="true" />
                  <span>新建</span>
                </button>
              </div>
              {subjects.length === 0 ? (
                <Link
                  to="/onboarding"
                  onClick={onNavigate}
                  className="flex h-7 items-center gap-1.5 rounded-row px-2.5 text-[12px] text-muted transition-colors hover:bg-[var(--sidebar-hover)] hover:text-text"
                >
                  <span>完成建档添加学科</span>
                </Link>
              ) : (
                <div className="space-y-0.5">
                  {subjects.slice(0, 8).map((subject, idx) => {
                    const active = activeSubjectId === subject.id;
                    const dotColor = SUBJECT_DOT_VARS[idx % SUBJECT_DOT_VARS.length];
                    return (
                      <Link
                        key={subject.id}
                        to={`/courses/${encodeURIComponent(subject.id)}`}
                        onClick={onNavigate}
                        title={subject.name}
                        className={`flex h-7 items-center gap-2 rounded-row px-2.5 text-[13px] transition-colors ${
                          active
                            ? "bg-[var(--sidebar-active)] font-medium text-[var(--sidebar-active-text)]"
                            : "text-muted hover:bg-[var(--sidebar-hover)] hover:text-text"
                        }`}
                      >
                        <span
                          aria-hidden="true"
                          className="h-2 w-2 shrink-0 rounded-full"
                          style={{ backgroundColor: dotColor }}
                        />
                        <span className="min-w-0 flex-1 truncate">{subject.name}</span>
                      </Link>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          <div className={slim ? "border-t border-[var(--sidebar-border)]/80 pt-2" : "border-t border-[var(--sidebar-border)]/80 pt-2.5"}>
            {!slim && (
              <div className="mb-1 px-2">
                <span className="text-[11px] font-medium tracking-wide text-muted">探索</span>
              </div>
            )}
            <Link
              to="/chat"
              title="自由对话"
              aria-label="自由对话"
              aria-current={isChatRoute ? "page" : undefined}
              className={linkClass}
              onClick={onNavigate}
            >
              {isChatRoute && <NavIndicator layoutId={indicatorLayoutId} />}
              <MessageSquare size={15} className="shrink-0" aria-hidden="true" />
              {!slim && <span className="truncate">自由对话</span>}
            </Link>
            {pendingAutoDraftCount > 0 && (
              <Link
                to="/notes/archive?filter=ai_draft"
                title={`AI 提炼笔记草稿（${pendingAutoDraftCount} 份待确认）`}
                aria-label={`AI 提炼笔记草稿，${pendingAutoDraftCount} 份待确认`}
                aria-current={pathname.startsWith("/notes") ? "page" : undefined}
                className={linkClass}
                onClick={onNavigate}
              >
                <FileText size={15} className="shrink-0 text-amber" aria-hidden="true" />
                {!slim && <span className="truncate">笔记草稿</span>}
                {!slim ? (
                  <span className="num ml-auto rounded-full bg-amber-soft px-1.5 py-0.5 text-[11px] font-medium leading-none text-amber">
                    {pendingAutoDraftCount > 99 ? "99+" : pendingAutoDraftCount}
                  </span>
                ) : (
                  <span aria-hidden="true" className="absolute right-1.5 top-1.5 h-1.5 w-1.5 rounded-full bg-amber" />
                )}
              </Link>
            )}
          </div>

          {!slim && isChatRoute && (
            <div className="border-t border-[var(--sidebar-border)]/80 pt-1">
              <SidebarSessions
                userId={user?.user_id || "local"}
                sessions={recentSessions}
                subjects={subjects}
                activeSessionId={activeSessionId}
                streamingSessionIds={streamingSessionIds}
                pathname={pathname}
                open={sessionsOpen}
                creatingSession={creatingSession}
                onCreateSession={() => void handleCreateSession()}
                onToggleOpen={toggleSessionsOpen}
                onNavigate={onNavigate}
                onSessionsChange={setRecentSessions}
              />
            </div>
          )}
        </nav>

        <SidebarFooter
          slim={slim}
          version={version}
          onOpenTasks={onOpenTasks}
          onOpenFeedback={onOpenFeedback}
          onNavigate={onNavigate}
          activeTaskCount={activeTaskCount}
          pendingApprovalCount={pendingApprovalCount}
        />
        {newNotebookOpen && (
          <NewNotebookModal
            onClose={() => setNewNotebookOpen(false)}
            onCreated={(created) => {
              setNewNotebookOpen(false);
              setSubjects((prev) => [created, ...prev.filter((item) => item.id !== created.id)]);
              onNavigate?.();
              navigate(`/courses/${encodeURIComponent(created.id)}`);
            }}
          />
        )}
      </div>
    </LayoutGroup>
  );
}

export function Sidebar(props: NavigationProps) {
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  const title = (() => {
    if (location.pathname.startsWith("/learning/")) return "学习";
    if (location.pathname.startsWith("/courses/")) return "我的课程";
    if (location.pathname.startsWith("/subjects/")) return "在学学科";
    return PAGE_TITLES[location.pathname] ?? "MindNook";
  })();

  useEffect(() => { setOpen(false); }, [location.key]);
  useEffect(() => {
    if (!open) return;
    const button = trigger.current;
    const panel = dialog.current;
    const overflow = document.body.style.overflow;
    const desktop = window.matchMedia("(min-width: 768px)");
    const onResize = () => { if (desktop.matches) setOpen(false); };
    document.body.style.overflow = "hidden";
    panel?.showModal();
    close.current?.focus();
    desktop.addEventListener("change", onResize);
    return () => {
      desktop.removeEventListener("change", onResize);
      panel?.close();
      document.body.style.overflow = overflow;
      button?.focus({ preventScroll: true });
    };
  }, [open]);

  return (
    <>
      <aside
        aria-label="应用侧栏"
        className={`fixed bottom-0 left-0 top-[var(--desktop-titlebar-height)] z-20 hidden flex-col overflow-x-hidden bg-sidebar transition-[width] duration-[240ms] ease-[cubic-bezier(0.32,0.72,0,1)] motion-reduce:transition-none md:flex ${
          props.collapsed ? "w-14" : "w-[210px]"
        }`}
      >
        <Navigation {...props} />
      </aside>
      <header className="app-mobile-header sticky top-[var(--desktop-titlebar-height)] z-20 flex h-12 items-center gap-2 border-b border-line bg-sidebar px-2 md:hidden">
        <button ref={trigger} type="button" aria-label="打开菜单" aria-haspopup="dialog" aria-expanded={open} aria-controls="mobile-navigation" onClick={() => setOpen(true)} className="flex h-11 w-11 shrink-0 items-center justify-center rounded-row text-text">
          <Menu size={20} aria-hidden="true" />
        </button>
        <span title={title} className="min-w-0 truncate text-[14px] font-medium">{title}</span>
        <button type="button" aria-label="全局搜索" onClick={props.onSearch} className="ml-auto flex h-11 w-11 shrink-0 items-center justify-center rounded-row text-text focus-visible:ring-2 focus-visible:ring-accent">
          <Search size={20} aria-hidden="true" />
        </button>
      </header>
      {open && (
        <dialog
          ref={dialog}
          id="mobile-navigation"
          aria-label="应用导航"
          aria-modal="true"
          className="mobile-navigation m-0 h-dvh max-h-none w-full max-w-none border-0 bg-transparent p-0 text-text backdrop:bg-black/30"
          onCancel={(event) => { event.preventDefault(); setOpen(false); }}
          onClick={(event) => { if (event.target === event.currentTarget) setOpen(false); }}
        >
          <div className="h-full w-[calc(100%_-_24px)] animate-panel-in bg-sidebar pb-[env(safe-area-inset-bottom)]">
            <Navigation
              {...props}
              mobile
              onNavigate={() => setOpen(false)}
              closeButton={
                <button ref={close} type="button" aria-label="关闭菜单" onClick={() => setOpen(false)} className="flex h-11 w-11 shrink-0 items-center justify-center rounded-row text-muted">
                  <X size={20} aria-hidden="true" />
                </button>
              }
            />
          </div>
        </dialog>
      )}
    </>
  );
}
