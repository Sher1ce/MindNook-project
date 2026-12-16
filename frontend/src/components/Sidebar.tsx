import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { LayoutGroup, motion } from "motion/react";
import {
  Activity, Archive, BookMarked, BookOpen, Brain, ClipboardList, Compass, FileText, Flame,
  FolderOpen, GraduationCap, Home, Layers, LogOut, Menu, MessageSquarePlus, Package,
  PanelLeftClose, PanelLeftOpen, Search, Settings, Wrench, X,
} from "lucide-react";
import { api } from "../api/client";
import type { ChatSession, Health } from "../api/types";
import { useAuth } from "../contexts/AuthContext";
import { useAgentStream } from "./chat/AgentStreamContext";
import { uiSpring } from "./chat/motion";
import { SidebarSessions } from "./sidebar/SidebarSessions";
import { useToast } from "./Toast";

const SESSIONS_OPEN_KEY = "ai_learner_sidebar_sessions_open_v1";

type PrimaryDomain = {
  to: string;
  label: string;
  shortcut: string;
  Icon: typeof Home;
  match: (pathname: string) => boolean;
};

const PRIMARY_DOMAINS: PrimaryDomain[] = [
  {
    to: "/",
    label: "工作台",
    shortcut: "⌘1",
    Icon: Home,
    match: (p) => p === "/" || p.startsWith("/chat"),
  },
  {
    to: "/library",
    label: "资料与课程",
    shortcut: "⌘2",
    Icon: BookOpen,
    match: (p) =>
      p === "/library" || p.startsWith("/library/") ||
      p === "/courses" || p.startsWith("/courses/") ||
      p === "/subjects" || p.startsWith("/subjects/") ||
      p === "/learning" || p.startsWith("/learning/") ||
      p === "/teaching" || p.startsWith("/teaching/") ||
      p === "/papers" || p.startsWith("/papers/") ||
      p === "/notes" || p.startsWith("/notes/") ||
      p === "/workspace" || p === "/ocr" || p === "/tools",
  },
  {
    to: "/practice",
    label: "练习与记忆",
    shortcut: "⌘3",
    Icon: ClipboardList,
    match: (p) =>
      p === "/practice" || p === "/english" || p === "/cards" ||
      p === "/memories" || p === "/wisdom" ||
      p === "/knowledge" || p.startsWith("/knowledge/") ||
      p === "/today" || p === "/quiz" || p === "/review" ||
      p === "/good-questions" || p === "/cram",
  },
];

const MORE_SHORTCUTS = [
  { to: "/courses", label: "课程学习", Icon: GraduationCap },
  { to: "/subjects", label: "学科档案", Icon: FolderOpen },
  { to: "/english", label: "单词作文", Icon: BookMarked },
  { to: "/cards", label: "学习卡片", Icon: Layers },
  { to: "/knowledge/heatmap", label: "掌握热力图", Icon: Flame },
  { to: "/memories", label: "智慧库", Icon: Brain },
  { to: "/notes/archive", label: "笔记与收藏", Icon: Archive },
  { to: "/papers", label: "论文分析", Icon: FileText },
  { to: "/papers?packs=1", label: "知识包", Icon: Package },
  { to: "/ocr", label: "识图工具", Icon: Wrench },
] as const;

const PAGE_TITLES: Record<string, string> = {
  "/": "工作台",
  "/library": "资料与课程",
  "/courses": "课程学习",
  "/subjects": "学科档案",
  "/practice": "练习与记忆",
  "/english": "单词作文",
  "/cards": "学习卡片",
  "/knowledge": "知识点",
  "/knowledge/heatmap": "掌握热力图",
  "/memories": "智慧库",
  "/wisdom": "智慧库",
  "/notes/archive": "笔记与收藏",
  "/papers": "论文分析",
  "/papers/compare": "多篇对比",
  "/ocr": "识图",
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
  const routerLocation = useLocation();
  const { pathname, search } = routerLocation;
  const navigate = useNavigate();
  const toast = useToast();
  const { authEnabled, user, quota, logout } = useAuth();
  const { views } = useAgentStream();
  const streamingSessionIds = useMemo(() => new Set(views.keys()), [views]);
  const [sessionsOpen, setSessionsOpen] = useState<boolean>(() => {
    try { return localStorage.getItem(SESSIONS_OPEN_KEY) !== "0"; } catch { return true; }
  });
  const [moreOpen, setMoreOpen] = useState(false);
  const moreRef = useRef<HTMLDivElement>(null);
  const [recentSessions, setRecentSessions] = useState<ChatSession[]>([]);
  const [creatingSession, setCreatingSession] = useState(false);
  const accountMenu = useRef<HTMLDetailsElement>(null);
  const version = health?.version || "";
  const slim = !mobile && collapsed;
  const indicatorLayoutId = mobile ? "nav-active-mobile" : "nav-active-desktop";
  const linkClass = `nav-link relative isolate flex ${
    mobile ? "h-11 px-3 text-sm" : slim ? "h-8 justify-center px-0 text-[13px]" : "h-8 px-2.5 text-[13px]"
  } items-center gap-2 rounded-row border border-transparent`;
  const activeSessionId = new URLSearchParams(search).get("session");
  const accountName = user?.display_name || user?.username || "本地用户";
  const dailyQuota = quota && `${quota.daily_chat_used}${quota.daily_chat_limit === null ? " 次" : `/${quota.daily_chat_limit}`}`;
  const badgeCount = pendingApprovalCount > 0 ? pendingApprovalCount : activeTaskCount;

  const loadRecentSessions = useCallback(() => {
    void api.sessions()
      .then((list) => setRecentSessions(list.filter((s) => s.title !== "快捷提问")))
      .catch(() => undefined);
  }, []);

  useEffect(() => { loadRecentSessions(); }, [loadRecentSessions, pathname]);
  useEffect(() => {
    const onSessionsChanged = () => loadRecentSessions();
    window.addEventListener("ai-learner:sessions-changed", onSessionsChanged);
    return () => window.removeEventListener("ai-learner:sessions-changed", onSessionsChanged);
  }, [loadRecentSessions]);

  useEffect(() => {
    if (!moreOpen) return;
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && !moreRef.current?.contains(event.target)) setMoreOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [moreOpen]);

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
      navigate(`/?session=${encodeURIComponent(created.id)}`);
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
              className="grid h-6 w-6 shrink-0 place-items-center rounded-[6px] bg-accent font-sans text-[13px] font-semibold leading-none text-accent-ink"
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
                {slim ? <PanelLeftOpen size={15} /> : <PanelLeftClose size={15} />}
              </button>
            )}
            {closeButton}
          </div>
        </div>

        <nav aria-label="主导航" className={`min-h-0 flex-1 space-y-2 overflow-y-auto overscroll-contain py-1 ${slim ? "px-1.5" : "px-2.5"}`}>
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
                    <kbd className={`ml-auto font-sans text-[11px] font-normal ${active ? "text-[var(--sidebar-active-text)]/75" : "text-muted/70"}`}>
                      {shortcut}
                    </kbd>
                  )}
                </Link>
              );
            })}

            <div ref={moreRef} className="relative">
              <button
                type="button"
                aria-expanded={moreOpen}
                aria-label="更多入口与全局搜索"
                title="更多入口 / ⌘K"
                onClick={() => setMoreOpen((v) => !v)}
                className={`${linkClass} w-full text-muted hover:bg-[var(--sidebar-hover)] hover:text-text`}
              >
                <Compass size={15} className="shrink-0" aria-hidden="true" />
                {!slim && <span className="truncate">更多</span>}
                {!slim && !mobile && (
                  <kbd className="ml-auto font-sans text-[11px] font-normal text-muted/70">⌘K</kbd>
                )}
              </button>
              {moreOpen && (
                <div className={`z-30 mt-1 rounded-panel border border-line bg-ground p-1.5 shadow-float ${
                  slim ? "fixed left-14 top-28 w-48" : "absolute inset-x-0 top-full"
                }`}>
                  <button
                    type="button"
                    onClick={() => { setMoreOpen(false); onNavigate?.(); onSearch(); }}
                    className="flex h-8 w-full items-center gap-2 rounded-row px-2 text-[12px] font-medium text-accent hover:bg-surface"
                  >
                    <Search size={13} aria-hidden="true" />
                    <span>全局搜索与命令</span>
                    <kbd className="ml-auto text-[10px] text-muted">⌘K</kbd>
                  </button>
                  <div className="my-1 border-t border-rule" />
                  <div className="grid grid-cols-2 gap-0.5">
                    {MORE_SHORTCUTS.map(({ to, label, Icon }) => (
                      <Link
                        key={to}
                        to={to}
                        onClick={() => { setMoreOpen(false); onNavigate?.(); }}
                        className="flex h-7 items-center gap-1.5 rounded-row px-2 text-[12px] text-muted hover:bg-surface hover:text-text"
                      >
                        <Icon size={12} className="shrink-0" aria-hidden="true" />
                        <span className="truncate">{label}</span>
                      </Link>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>

          {!slim && (
            <div className="border-t border-[var(--sidebar-border)]/80 pt-1">
              <SidebarSessions
                userId={user?.user_id || "local"}
                sessions={recentSessions}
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

        <div className={`shrink-0 space-y-2 border-t border-[var(--sidebar-border)] pb-2.5 pt-2 ${slim ? "px-1.5" : "px-2.5"}`}>
          {onOpenTasks && (
            <button
              type="button"
              onClick={() => { onNavigate?.(); onOpenTasks(); }}
              title="后台任务"
              aria-label={`后台任务，${badgeCount} 项`}
              className={`flex w-full items-center gap-2 rounded-[10px] border border-line bg-ground shadow-card transition-colors hover:border-control ${
                slim ? "h-8 justify-center px-0" : "px-2.5 py-2"
              }`}
            >
              <span className="relative flex shrink-0 items-center justify-center text-accent">
                <Activity size={14} aria-hidden="true" />
                {badgeCount > 0 && (
                  <span
                    aria-hidden="true"
                    className={`absolute -right-0.5 -top-0.5 h-1.5 w-1.5 animate-pulse rounded-full ${
                      pendingApprovalCount > 0 ? "bg-cinnabar" : "bg-accent"
                    }`}
                  />
                )}
              </span>
              {!slim && (
                <>
                  <span className="truncate text-[12px] font-medium text-text">后台任务</span>
                  <span
                    className={`num ml-auto inline-flex h-5 min-w-5 shrink-0 items-center justify-center rounded-full px-1.5 text-[11px] font-semibold leading-none ${
                      pendingApprovalCount > 0
                        ? "bg-cinnabar text-cinnabar-ink"
                        : activeTaskCount > 0
                          ? "bg-accent text-accent-ink"
                          : "bg-surface text-muted"
                    }`}
                  >
                    {badgeCount}
                  </span>
                </>
              )}
            </button>
          )}

          <div className={slim ? "flex flex-col items-center gap-1" : "flex items-center gap-1"}>
            {authEnabled && user ? (
              <details
                ref={accountMenu}
                className={`relative ${slim ? "" : "min-w-0 flex-1"}`}
                onBlur={(event) => {
                  if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false;
                }}
                onKeyDown={(event) => {
                  if (event.key !== "Escape" || !event.currentTarget.open) return;
                  event.preventDefault();
                  event.stopPropagation();
                  event.currentTarget.open = false;
                  event.currentTarget.querySelector("summary")?.focus();
                }}
              >
                <summary
                  title={`${accountName}${dailyQuota ? ` · 今日对话 ${dailyQuota}` : ""}`}
                  aria-label={`${accountName}，账号选项`}
                  className="flex h-8 cursor-pointer list-none items-center gap-2 rounded-row px-1.5 text-[12px] text-text transition-colors hover:bg-[var(--sidebar-hover)] [&::-webkit-details-marker]:hidden"
                >
                  <span className="grid h-6 w-6 shrink-0 place-items-center overflow-hidden rounded-full bg-[var(--sidebar-active)] text-[11px] font-semibold text-[var(--sidebar-active-text)]" aria-hidden="true">
                    {user.avatar_url ? (
                      <img src={user.avatar_url} alt="" className="h-full w-full object-cover" />
                    ) : (
                      Array.from(accountName.trim())[0]?.toLocaleUpperCase()
                    )}
                  </span>
                  {!slim && <span className="min-w-0 flex-1 truncate font-medium text-text">{accountName}</span>}
                </summary>
                <div className="absolute inset-x-0 bottom-full z-10 mb-1 min-w-[140px] rounded-control border border-line bg-ground p-1 shadow-float">
                  {dailyQuota && (
                    <div className="num px-2 py-1 text-[11px] text-muted">今日对话 {dailyQuota}</div>
                  )}
                  <button
                    type="button"
                    title="退出登录"
                    aria-label="退出登录"
                    onClick={() => {
                      if (accountMenu.current) accountMenu.current.open = false;
                      void logout().then(() => onNavigate?.()).catch(toast);
                    }}
                    className="flex h-8 w-full items-center gap-1.5 rounded-control px-2 text-[12px] text-text hover:bg-surface hover:text-cinnabar"
                  >
                    <LogOut size={13} aria-hidden="true" />
                    退出登录
                  </button>
                </div>
              </details>
            ) : (
              !slim && (
                <div className="flex min-w-0 flex-1 items-center gap-2 px-1.5">
                  <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-[var(--sidebar-active)] text-[11px] font-semibold text-[var(--sidebar-active-text)]" aria-hidden="true">
                    M
                  </span>
                  <span className="truncate text-[12px] text-muted" title={version || "MindNook"}>
                    {version || "本地空间"}
                  </span>
                </div>
              )
            )}

            <button
              type="button"
              title="反馈"
              aria-label="反馈"
              onClick={() => { onNavigate?.(); onOpenFeedback(); }}
              className="flex h-7 w-7 shrink-0 items-center justify-center rounded-control text-muted transition-colors hover:bg-[var(--sidebar-hover)] hover:text-text"
            >
              <MessageSquarePlus size={14} aria-hidden="true" />
            </button>
            <NavLink
              to="/settings"
              state={{
                backgroundLocation: {
                  pathname: routerLocation.pathname,
                  search: routerLocation.search,
                  hash: routerLocation.hash,
                },
              }}
              title="设置"
              aria-label="设置"
              onClick={onNavigate}
              className={({ isActive }) =>
                `flex h-7 w-7 shrink-0 items-center justify-center rounded-control transition-colors ${
                  isActive
                    ? "bg-[var(--sidebar-active)] text-[var(--sidebar-active-text)]"
                    : "text-muted hover:bg-[var(--sidebar-hover)] hover:text-text"
                }`
              }
            >
              <Settings size={14} aria-hidden="true" />
            </NavLink>
          </div>
        </div>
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
    if (location.pathname === "/papers" && new URLSearchParams(location.search).get("packs") === "1") return "知识包";
    if (location.pathname.startsWith("/learning/")) return "学习";
    if (location.pathname.startsWith("/courses/")) return "课程";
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
        className={`fixed inset-y-0 left-0 z-20 hidden flex-col overflow-x-hidden bg-sidebar transition-[width] duration-[240ms] ease-[cubic-bezier(0.32,0.72,0,1)] motion-reduce:transition-none md:flex ${
          props.collapsed ? "w-14" : "w-56"
        }`}
      >
        <Navigation {...props} />
      </aside>
      <header className="app-mobile-header sticky top-0 z-20 flex h-12 items-center gap-2 border-b border-line bg-sidebar px-2 md:hidden">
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
