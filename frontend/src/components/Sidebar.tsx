import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { LayoutGroup, motion } from "motion/react";
import {
  Activity, Archive, BookMarked, Brain, ChevronDown, ClipboardList, FileText, Flame,
  FolderOpen, GraduationCap, Home, Layers, LogOut, Menu, MessageSquarePlus, Package,
  PanelLeftClose, PanelLeftOpen, Plus, Search, Settings, Wrench, X,
} from "lucide-react";
import { api } from "../api/client";
import type { ChatSession, Health } from "../api/types";
import { useAuth } from "../contexts/AuthContext";
import { useAgentStream } from "./chat/AgentStreamContext";
import { uiSpring } from "./chat/motion";
import { SidebarSessions } from "./sidebar/SidebarSessions";
import { useToast } from "./Toast";

const GROUPS_KEY = "ai_learner_sidebar_groups_v2";
const DEFAULT_GROUPS: Record<string, boolean> = { learn: true, knowledge: true, tools: false, recent: true };
const groupHeading = "group flex h-6 w-full items-center justify-between rounded-row px-2.5 text-[11px] font-medium tracking-wide text-muted hover:text-text";
const groupChevron = "opacity-60 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100 motion-reduce:transition-none";

function loadOpenGroups(): Record<string, boolean> {
  try {
    const raw = JSON.parse(localStorage.getItem(GROUPS_KEY) ?? "null");
    if (raw && typeof raw === "object") return { ...DEFAULT_GROUPS, ...raw };
  } catch {
    /* ignore */
  }
  return DEFAULT_GROUPS;
}

type NavItem = { to: string; label: string; Icon: typeof Home; match?: (pathname: string, search: string) => boolean };
type NavGroup = { key: string; label: string; items: NavItem[] };

const navGroups: NavGroup[] = [
  {
    key: "learn",
    label: "学习与自测",
    items: [
      { to: "/courses", label: "课程学习", Icon: GraduationCap, match: (p) => p === "/courses" || p.startsWith("/courses/") },
      { to: "/practice", label: "巩固自测", Icon: ClipboardList },
      { to: "/english", label: "单词作文", Icon: BookMarked },
      { to: "/cards", label: "学习卡片", Icon: Layers },
    ],
  },
  {
    key: "knowledge",
    label: "知识与资料",
    items: [
      { to: "/library", label: "资料库", Icon: FolderOpen, match: (p) => p === "/library" || p.startsWith("/library/") },
      { to: "/subjects", label: "学科档案", Icon: FolderOpen, match: (p) => p === "/subjects" || p.startsWith("/subjects/") },
      { to: "/notes/archive", label: "笔记与收藏", Icon: Archive, match: (p) => p === "/notes/archive" || p === "/workspace" || p.startsWith("/notes/") },
      { to: "/knowledge/heatmap", label: "掌握热力图", Icon: Flame },
      { to: "/memories", label: "智慧库", Icon: Brain, match: (p) => p === "/memories" || p === "/wisdom" },
    ],
  },
  {
    key: "tools",
    label: "研究工具",
    items: [
      { to: "/ocr", label: "识图", Icon: Wrench, match: (p) => p === "/ocr" || p === "/tools" },
      { to: "/papers", label: "论文分析", Icon: FileText, match: (p, s) => p === "/papers" && new URLSearchParams(s).get("packs") !== "1" },
      { to: "/papers/compare", label: "多篇对比", Icon: Layers },
      { to: "/papers?packs=1", label: "知识包", Icon: Package, match: (p, s) => p === "/papers" && new URLSearchParams(s).get("packs") === "1" },
    ],
  },
];

const pageTitles: Record<string, string> = {
  "/cards": "学习卡片", "/knowledge": "知识点", "/courses": "课程", "/ocr": "识图",
  "/today": "今日任务", "/quiz": "自测", "/review": "错题本", "/good-questions": "好题库", "/cram": "考试救急",
  "/wisdom": "智慧库",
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
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>(loadOpenGroups);
  useEffect(() => {
    try {
      localStorage.setItem(GROUPS_KEY, JSON.stringify(openGroups));
    } catch {
      /* ignore */
    }
  }, [openGroups]);

  const [recentSessions, setRecentSessions] = useState<ChatSession[]>([]);
  const [creatingSession, setCreatingSession] = useState(false);
  const accountMenu = useRef<HTMLDetailsElement>(null);
  const version = health?.version || "";
  const slim = !mobile && collapsed;
  const indicatorLayoutId = mobile ? "nav-active-mobile" : "nav-active-desktop";
  const linkClass = `nav-link relative isolate flex ${mobile ? "h-11 px-3 text-sm" : slim ? "h-7 justify-center px-0 text-[13px]" : "h-7 px-2.5 text-[13px]"} items-center gap-2 rounded-row border border-transparent`;
  const labelClass = slim ? "hidden" : "inline";
  const activeSessionId = new URLSearchParams(search).get("session");
  const accountName = user?.display_name || user?.username || "";
  const dailyQuota = quota && `${quota.daily_chat_used}${quota.daily_chat_limit === null ? " 次" : `/${quota.daily_chat_limit}`}`;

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

  const toggleGroup = (key: string) => setOpenGroups((old) => ({ ...old, [key]: !old[key] }));

  async function handleCreateSession() {
    if (creatingSession) return;
    setCreatingSession(true);
    try {
      const created = await api.createSession();
      setRecentSessions((old) => [created, ...old.filter((s) => s.id !== created.id)]);
      setOpenGroups((old) => ({ ...old, recent: true }));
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
      <div className={mobile ? "flex h-full min-h-0 flex-col bg-ground" : "flex h-full flex-col"}>
        <div className={`flex shrink-0 ${slim ? "flex-col items-center gap-1 py-2" : "h-10 items-center justify-between px-3"}`}>
          <NavLink to="/" onClick={onNavigate} aria-label="MindNook Harness 首页" className="flex min-w-0 items-center gap-2">
            <img src="/icon.svg" alt="" aria-hidden="true" width={22} height={22} className="shrink-0 rounded-[6px]" />
            {!slim && <span className="truncate text-[14px] font-semibold tracking-tight text-text">MindNook</span>}
          </NavLink>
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

        <nav aria-label="主导航" className={`min-h-0 flex-1 space-y-1.5 overflow-y-auto overscroll-contain py-1.5 ${slim ? "px-1.5" : "px-2.5"}`}>
          <div className="space-y-0.5">
            <button
              type="button"
              aria-label="全局搜索"
              title="全局搜索 Ctrl+K"
              className={`${linkClass} w-full text-muted hover:bg-[var(--sidebar-hover)] hover:text-text`}
              onClick={() => { onNavigate?.(); onSearch(); }}
            >
              <Search size={15} className="shrink-0" aria-hidden="true" />
              <span className={labelClass}>全局搜索</span>
              {!slim && !mobile && (
                <kbd className="ml-auto rounded border border-line bg-ground/80 px-1.5 py-0.5 font-sans text-[10px] leading-none text-muted">
                  Ctrl K
                </kbd>
              )}
            </button>
            <NavLink to="/" end title="学习工作台" aria-label="学习工作台" className={linkClass} onClick={onNavigate}>
              {({ isActive }) => (
                <>
                  {isActive && <NavIndicator layoutId={indicatorLayoutId} />}
                  <Home size={15} className="shrink-0" aria-hidden="true" />
                  <span className={labelClass}>学习工作台</span>
                </>
              )}
            </NavLink>
            <button
              type="button"
              aria-label="新对话"
              title="新对话"
              className={`${linkClass} w-full hover:bg-[var(--sidebar-hover)] hover:text-text disabled:opacity-50`}
              disabled={creatingSession}
              onClick={() => void handleCreateSession()}
            >
              <Plus size={15} className="shrink-0" aria-hidden="true" />
              <span className={labelClass}>新对话</span>
            </button>
          </div>

          {!slim && (
            <SidebarSessions
              userId={user?.user_id || "local"}
              sessions={recentSessions}
              activeSessionId={activeSessionId}
              streamingSessionIds={streamingSessionIds}
              pathname={pathname}
              open={openGroups.recent !== false}
              groupHeadingClass={groupHeading}
              groupChevronClass={groupChevron}
              onToggleOpen={() => toggleGroup("recent")}
              onNavigate={onNavigate}
              onSessionsChange={setRecentSessions}
            />
          )}

          {navGroups.map((group) => {
            const isOpen = openGroups[group.key] !== false;
            return (
              <div key={group.key}>
                {!slim && (
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    onClick={() => toggleGroup(group.key)}
                    className={groupHeading}
                  >
                    <span>{group.label}</span>
                    <ChevronDown size={12} aria-hidden="true" className={`${groupChevron} ${isOpen ? "" : "-rotate-90"}`} />
                  </button>
                )}
                <div hidden={!slim && !isOpen} className={slim ? "space-y-0.5" : "sidebar-group-content space-y-0.5 pl-1.5"}>
                  {group.items.map(({ to, label, Icon, match }) => {
                    const customActive = match ? match(pathname, search) : undefined;
                    if (customActive !== undefined) {
                      return (
                        <Link
                          key={to}
                          to={to}
                          title={label}
                          aria-label={label}
                          aria-current={customActive ? "page" : undefined}
                          className={`${linkClass}${customActive ? " active" : ""}`}
                          onClick={onNavigate}
                        >
                          {customActive && <NavIndicator layoutId={indicatorLayoutId} />}
                          <Icon size={15} className="shrink-0" aria-hidden="true" />
                          <span className={labelClass}>{label}</span>
                        </Link>
                      );
                    }
                    return (
                      <NavLink key={to} to={to} title={label} aria-label={label} className={linkClass} onClick={onNavigate}>
                        {({ isActive }) => (
                          <>
                            {isActive && <NavIndicator layoutId={indicatorLayoutId} />}
                            <Icon size={15} className="shrink-0" aria-hidden="true" />
                            <span className={labelClass}>{label}</span>
                          </>
                        )}
                      </NavLink>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </nav>

        <div className={`shrink-0 space-y-0.5 border-t border-[var(--sidebar-border)] pb-2 pt-1.5 ${slim ? "px-1.5" : "px-2.5"}`}>
          {onOpenTasks && (
            <button
              type="button"
              onClick={() => { onNavigate?.(); onOpenTasks(); }}
              title="后台任务"
              aria-label={`后台任务${activeTaskCount > 0 ? `，${activeTaskCount} 项进行中` : ""}`}
              className={`flex w-full items-center gap-2 rounded-row border transition-colors ${
                slim ? "h-7 justify-center px-0" : "h-7 px-2.5"
              } ${
                pendingApprovalCount > 0
                  ? "border-cinnabar/35 bg-cinnabar/10 text-cinnabar hover:bg-cinnabar/15"
                  : activeTaskCount > 0
                    ? "border-accent/30 bg-accent/10 text-accent hover:bg-accent/15"
                    : "border-transparent text-muted hover:bg-[var(--sidebar-hover)] hover:text-text"
              }`}
            >
              <span className="relative flex shrink-0 items-center justify-center">
                <Activity size={14} aria-hidden="true" />
                {(pendingApprovalCount > 0 || activeTaskCount > 0) && (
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
                  <span className="truncate text-[13px] font-medium">后台任务</span>
                  <span className="num ml-auto shrink-0 text-[11px]">
                    {pendingApprovalCount > 0
                      ? `${pendingApprovalCount} 待审批`
                      : activeTaskCount > 0
                        ? `${activeTaskCount} 运行中`
                        : "空闲"}
                  </span>
                </>
              )}
            </button>
          )}

          {authEnabled && user && (
            <details
              ref={accountMenu}
              className="relative"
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
                title={accountName}
                aria-label={`${accountName}，账号选项${dailyQuota ? `，今日对话 ${dailyQuota}` : ""}`}
                className={`${linkClass} cursor-pointer list-none hover:bg-[var(--sidebar-hover)] [&::-webkit-details-marker]:hidden`}
              >
                <span className="grid h-5 w-5 shrink-0 place-items-center overflow-hidden rounded-full bg-active text-[11px] font-semibold text-accent" aria-hidden="true">
                  {user.avatar_url ? (
                    <img src={user.avatar_url} alt="" className="h-full w-full object-cover" />
                  ) : (
                    Array.from(accountName.trim())[0]?.toLocaleUpperCase()
                  )}
                </span>
                {!slim && (
                  <>
                    <span className="min-w-0 flex-1 truncate text-[13px] font-medium text-text">{accountName}</span>
                    {dailyQuota && <span title={`今日对话 ${dailyQuota}`} className="num shrink-0 text-[11px] text-muted">{dailyQuota}</span>}
                  </>
                )}
              </summary>
              <div className="absolute inset-x-0 bottom-full z-10 mb-1 rounded-control border border-line bg-ground p-0.5 shadow-float">
                <button
                  type="button"
                  title="退出登录"
                  aria-label="退出登录"
                  onClick={() => {
                    if (accountMenu.current) accountMenu.current.open = false;
                    void logout().then(() => onNavigate?.()).catch(toast);
                  }}
                  className={`flex h-8 w-full items-center gap-1.5 rounded-control text-[13px] text-text hover:bg-surface hover:text-cinnabar ${slim ? "justify-center" : "px-2"}`}
                >
                  <LogOut size={14} aria-hidden="true" />
                  {!slim && "退出登录"}
                </button>
              </div>
            </details>
          )}

          <div className={slim ? "space-y-0.5" : "flex items-center gap-1"}>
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
              className={`${linkClass} ${slim ? "w-full" : "min-w-0 flex-1"}`}
              onClick={onNavigate}
            >
              {({ isActive }) => (
                <>
                  {isActive && <NavIndicator layoutId={indicatorLayoutId} />}
                  <Settings size={15} className="shrink-0" aria-hidden="true" />
                  <span className={labelClass}>设置</span>
                </>
              )}
            </NavLink>
            <button
              type="button"
              title="反馈"
              aria-label="反馈"
              onClick={() => { onNavigate?.(); onOpenFeedback(); }}
              className={`nav-link flex items-center gap-1.5 rounded-row text-[13px] text-muted hover:bg-[var(--sidebar-hover)] hover:text-text ${
                mobile ? "h-11 px-2.5" : slim ? "h-7 w-full justify-center" : "h-7 shrink-0 px-2"
              }`}
            >
              <MessageSquarePlus size={15} aria-hidden="true" />
              {!slim && <span className="whitespace-nowrap">反馈</span>}
            </button>
            {!slim && version && (
              <span className="num hidden max-w-16 truncate text-[11px] text-muted xl:inline" title={version}>
                {version}
              </span>
            )}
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
    if (location.pathname === "/settings") return "设置";
    if (location.pathname === "/library") return "资料库";
    if (location.pathname === "/papers" && new URLSearchParams(location.search).get("packs") === "1") return "知识包";
    if (location.pathname === "/papers/compare") return "论文对比";
    if (location.pathname === "/papers") return "论文分析";
    if (location.pathname.startsWith("/learning/")) return "学习";
    const allItems = navGroups.flatMap((g) => g.items);
    const match = allItems.find((item) => location.pathname === item.to || location.pathname.startsWith(`${item.to}/`));
    return match?.label ?? pageTitles[location.pathname] ?? "MindNook";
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
      <header className="app-mobile-header sticky top-0 z-20 flex h-12 items-center gap-2 border-b border-line bg-ground px-2 md:hidden">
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
          <div className="h-full w-[calc(100%_-_24px)] animate-panel-in bg-ground pb-[env(safe-area-inset-bottom)]">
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
