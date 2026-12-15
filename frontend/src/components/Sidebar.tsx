import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  Archive, ArchiveRestore, BookMarked, Brain, ChevronDown, ClipboardList, FileText, Flame,
  FolderOpen, GraduationCap, Home, Layers, LogOut, Menu, MessageSquare, MoreHorizontal, Package,
  PanelLeftClose, PanelLeftOpen, Pencil, Pin, Plus, Search, Settings, Trash2, Wrench, X,
} from "lucide-react";
import { SessionContextMenu, useSessionPrefs, type SessionMenuState } from "./sidebar/SessionContextMenu";
import { api } from "../api/client";
import type { ChatSession, Health } from "../api/types";
import { useAuth } from "../contexts/AuthContext";
import { formatRelativeTime } from "../utils/formatRelativeTime";
import { ConfirmActionDialog } from "./ConfirmActionDialog";
import { useToast } from "./Toast";

const GROUPS_KEY = "ai_learner_sidebar_groups_v1";
const DEFAULT_GROUPS: Record<string, boolean> = { learn: true, insights: true, tools: false, recent: true };
const groupHeading = "group flex h-7 w-full items-center justify-between rounded-row px-2.5 text-[13px] font-medium text-muted hover:text-text";
const groupChevron = "opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100 motion-reduce:transition-none";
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
    label: "学习",
    items: [
      { to: "/courses", label: "课程学习", Icon: GraduationCap, match: (p) => p === "/courses" || p.startsWith("/courses/") },
      { to: "/practice", label: "巩固自测", Icon: ClipboardList },
      { to: "/english", label: "单词作文", Icon: BookMarked },
      { to: "/cards", label: "学习卡片", Icon: Layers },
    ],
  },
  {
    key: "insights",
    label: "学情与资料",
    items: [
      { to: "/knowledge/heatmap", label: "掌握热力图", Icon: Flame },
      { to: "/memories", label: "智慧库", Icon: Brain, match: (p) => p === "/memories" || p === "/wisdom" },
      { to: "/subjects", label: "学科档案", Icon: FolderOpen, match: (p) => p === "/subjects" || p.startsWith("/subjects/") },
      { to: "/notes/archive", label: "笔记与收藏", Icon: Archive, match: (p) => p === "/notes/archive" || p === "/workspace" },
      { to: "/library", label: "资料库", Icon: FolderOpen },
    ],
  },
  {
    key: "tools",
    label: "工具与研究",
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
};

function Navigation({
  health, checked: _checked, collapsed = false, onToggleCollapse, onSearch, mobile = false, onNavigate, closeButton,
}: NavigationProps & { mobile?: boolean; onNavigate?: () => void; closeButton?: ReactNode }) {
  const routerLocation = useLocation();
  const { pathname, search } = routerLocation;
  const navigate = useNavigate();
  const toast = useToast();
  const { authEnabled, user, quota, logout } = useAuth();
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>(loadOpenGroups);
  useEffect(() => {
    try {
      localStorage.setItem(GROUPS_KEY, JSON.stringify(openGroups));
    } catch {
      /* ignore */
    }
  }, [openGroups]);
  const [recentSessions, setRecentSessions] = useState<ChatSession[]>([]);
  const [deletingSession, setDeletingSession] = useState<ChatSession | null>(null);
  const [creatingSession, setCreatingSession] = useState(false);
  const accountMenu = useRef<HTMLDetailsElement>(null);
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const { archivedSet, pinnedSet, toggleArchive: toggleArchiveSession, togglePin: togglePinSession } = useSessionPrefs(user?.user_id || "local");
  const [showArchived, setShowArchived] = useState(false);
  const [contextMenu, setContextMenu] = useState<SessionMenuState | null>(null);
  const version = health?.version || "";
  const slim = !mobile && collapsed;
  const linkClass = `nav-link flex ${mobile ? "h-11 px-3" : slim ? "h-8 justify-center px-0" : "h-8 px-2.5"} items-center gap-2.5 rounded-row border-2 border-transparent text-sm transition-[background-color,border-color,color] duration-150`;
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

  async function commitRenameSession(session: ChatSession) {
    const next = editingTitle.trim();
    setEditingSessionId(null);
    if (!next || next === session.title) return;
    try {
      const updated = await api.renameSession(session.id, next);
      setRecentSessions((old) => old.map((s) => (s.id === session.id ? updated : s)));
      window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "sidebar" } }));
    } catch (cause) {
      toast(cause);
    }
  }

  async function confirmDeleteSession() {
    if (!deletingSession) return;
    try {
      await api.deleteSession(deletingSession.id);
      setRecentSessions((old) => old.filter((s) => s.id !== deletingSession.id));
      setDeletingSession(null);
      window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "sidebar" } }));
    } catch (cause) {
      toast(cause);
    }
  }

  return (
    <div className={mobile ? "flex h-full min-h-0 flex-col bg-ground" : "flex h-full flex-col"}>
      <div className={`flex shrink-0 ${slim ? "flex-col items-center gap-1 py-2" : "h-11 items-center justify-between px-3"}`}>
        <NavLink to="/" onClick={onNavigate} aria-label="MindNook Harness 首页" className="flex min-w-0 items-center gap-2.5">
          <img src="/icon.svg" alt="" aria-hidden="true" width={24} height={24} className="shrink-0 rounded-[7px]" />
          {!slim && <span className="truncate text-[15px] font-semibold tracking-tight text-text">MindNook Harness</span>}
        </NavLink>
        {!mobile && onToggleCollapse && (
          <button
            type="button"
            aria-label={slim ? "展开左侧边栏" : "收起左侧边栏"}
            title={slim ? "展开侧边栏" : "收起侧边栏"}
            onClick={onToggleCollapse}
            className="hidden h-7 w-7 shrink-0 items-center justify-center rounded-control text-muted transition-colors hover:bg-ground/80 hover:text-text md:flex"
          >
            {slim ? <PanelLeftOpen size={15} /> : <PanelLeftClose size={15} />}
          </button>
        )}
        {closeButton}
      </div>

      <nav aria-label="主导航" className={`min-h-0 flex-1 space-y-1.5 overflow-y-auto overscroll-contain py-2 ${slim ? "px-1.5" : "px-2.5"}`}>
        <div className="space-y-0.5">
          <button type="button" aria-label="全局搜索" title="全局搜索 Ctrl+K" className={`${linkClass} w-full text-muted hover:bg-ground/70 focus-visible:ring-2 focus-visible:ring-accent`}
            onClick={() => { onNavigate?.(); onSearch(); }}>
            <Search size={16} className="shrink-0" aria-hidden="true" />
            <span className={labelClass}>全局搜索</span>
            {!slim && !mobile && (
              <kbd className="ml-auto rounded border border-line bg-ground px-1.5 py-0.5 font-sans text-[11px] leading-none text-muted">
                Ctrl K
              </kbd>
            )}
          </button>
          <NavLink to="/" end title="首页" aria-label="首页" className={linkClass} onClick={onNavigate}>
            <Home size={16} className="shrink-0" aria-hidden="true" />
            <span className={labelClass}>首页</span>
          </NavLink>
          <button type="button" aria-label="新对话" title="新对话" className={`${linkClass} w-full disabled:opacity-50`}
            disabled={creatingSession} onClick={() => void handleCreateSession()}>
            <Plus size={16} className="shrink-0" aria-hidden="true" />
            <span className={labelClass}>新对话</span>
          </button>
        </div>

        {!slim && recentSessions.length > 0 && (
          <div>
            <button type="button" aria-expanded={openGroups.recent !== false} className={groupHeading} onClick={() => toggleGroup("recent")}>
              <span>最近对话</span>
              <ChevronDown size={12} aria-hidden="true" className={`${groupChevron} ${openGroups.recent !== false ? "" : "-rotate-90"}`} />
            </button>
            <div hidden={openGroups.recent === false} className="sidebar-group-content max-h-64 space-y-0.5 overflow-y-auto overscroll-contain pl-2">
              {recentSessions
                .filter((s) => !archivedSet.has(s.id))
                .sort((a, b) => Number(pinnedSet.has(b.id)) - Number(pinnedSet.has(a.id)))
                .map((session) => {
                const active = (pathname === "/" || pathname.startsWith("/chat")) && activeSessionId === session.id;
                const isEditing = editingSessionId === session.id;
                const isPinned = pinnedSet.has(session.id);
                const relTime = formatRelativeTime(session.updated_at || session.created_at);
                return (
                  <div
                    key={session.id}
                    data-selected={active || undefined}
                    onContextMenu={(e) => {
                      e.preventDefault();
                      setContextMenu({ session, x: e.clientX, y: e.clientY });
                    }}
                    className={`sidebar-session group/session flex items-center rounded-row border pr-1 ${
                      active
                        ? "border-transparent bg-active font-medium text-text"
                        : "border-transparent text-muted hover:bg-active/75 hover:text-text"
                    }`}
                  >
                    {isEditing ? (
                      <input
                        type="text"
                        aria-label="编辑会话标题"
                        value={editingTitle}
                        autoFocus
                        maxLength={60}
                        onChange={(e) => setEditingTitle(e.target.value)}
                        onBlur={() => void commitRenameSession(session)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") void commitRenameSession(session);
                          else if (e.key === "Escape") setEditingSessionId(null);
                        }}
                        className="mx-1.5 my-0.5 h-7 min-w-0 flex-1 rounded border border-accent bg-surface px-2 text-[13px] text-text focus:outline-none"
                      />
                    ) : (
                      <>
                        <button
                          type="button"
                          onClick={() => {
                            onNavigate?.();
                            navigate(`/?session=${encodeURIComponent(session.id)}`);
                          }}
                          title={session.title}
                          className="flex h-8 min-w-0 flex-1 items-center gap-2 px-2.5 text-left text-[13px] text-inherit"
                        >
                          {isPinned
                            ? <Pin size={13} className="shrink-0 text-accent" aria-hidden="true" />
                            : <MessageSquare size={14} className={`shrink-0 ${active ? "text-accent" : "opacity-75"}`} aria-hidden="true" />}
                          <span className="truncate">{session.title}</span>
                        </button>
                        {relTime && (
                          <span className="sidebar-session-time num shrink-0 px-1.5 text-[11px] text-muted group-hover/session:hidden group-focus-within/session:hidden">
                            {relTime}
                          </span>
                        )}
                        <div className="hidden shrink-0 items-center group-hover/session:flex group-focus-within/session:flex">
                          <button
                            type="button"
                            aria-label={isPinned ? `取消置顶 ${session.title}` : `置顶 ${session.title}`}
                            title={isPinned ? "取消置顶" : "置顶"}
                            onClick={() => togglePinSession(session.id)}
                            className={`flex h-6 w-6 shrink-0 items-center justify-center rounded transition-colors hover:text-text ${isPinned ? "text-accent" : "text-muted"}`}
                          >
                            <Pin size={11} />
                          </button>
                          <button
                            type="button"
                            aria-label={`归档会话 ${session.title}`}
                            title="归档会话"
                            onClick={() => toggleArchiveSession(session.id)}
                            className="flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted transition-colors hover:text-text"
                          >
                            <Archive size={11} />
                          </button>
                          <button
                            type="button"
                            aria-label={`更多操作 ${session.title}`}
                            title="更多操作（右键）"
                            onClick={(e) => {
                              const rect = e.currentTarget.getBoundingClientRect();
                              setContextMenu({ session, x: rect.left, y: rect.bottom + 4 });
                            }}
                            className="flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted transition-colors hover:text-text"
                          >
                            <MoreHorizontal size={12} />
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                );
              })}
              {recentSessions.some((s) => archivedSet.has(s.id)) && (
                <div className="pt-1">
                  <button
                    type="button"
                    aria-expanded={showArchived}
                    onClick={() => setShowArchived((v) => !v)}
                    className="flex h-7 w-full items-center justify-between rounded-row px-2.5 text-[12px] text-muted hover:text-text"
                  >
                    <span>已归档（{recentSessions.filter((s) => archivedSet.has(s.id)).length}）</span>
                    <ChevronDown size={11} className={showArchived ? "" : "-rotate-90"} aria-hidden="true" />
                  </button>
                  {showArchived && (
                    <div className="mt-0.5 space-y-0.5">
                      {recentSessions.filter((s) => archivedSet.has(s.id)).map((session) => (
                        <div key={session.id} className="group/session flex items-center rounded-row pr-1 text-muted hover:bg-active/60 hover:text-text">
                          <button
                            type="button"
                            onClick={() => {
                              onNavigate?.();
                              navigate(`/?session=${encodeURIComponent(session.id)}`);
                            }}
                            title={session.title}
                            className="flex h-7 min-w-0 flex-1 items-center gap-2 px-2.5 text-left text-[12px]"
                          >
                            <Archive size={12} className="shrink-0 opacity-70" aria-hidden="true" />
                            <span className="truncate">{session.title}</span>
                          </button>
                          <button
                            type="button"
                            aria-label={`取消归档 ${session.title}`}
                            title="移出归档"
                            onClick={() => toggleArchiveSession(session.id)}
                            className="flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted hover:text-text"
                          >
                            <ArchiveRestore size={11} />
                          </button>
                          <button
                            type="button"
                            aria-label={`删除会话 ${session.title}`}
                            title="删除会话"
                            onClick={() => setDeletingSession(session)}
                            className="flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted hover:text-negative"
                          >
                            <Trash2 size={11} />
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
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
              <div hidden={!slim && !isOpen} className={slim ? "space-y-0.5" : "sidebar-group-content space-y-0.5 pl-2"}>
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
                        <Icon size={16} className="shrink-0" aria-hidden="true" />
                        <span className={labelClass}>{label}</span>
                      </Link>
                    );
                  }
                  return (
                    <NavLink key={to} to={to} title={label} aria-label={label} className={linkClass} onClick={onNavigate}>
                      <Icon size={16} className="shrink-0" aria-hidden="true" />
                      <span className={labelClass}>{label}</span>
                    </NavLink>
                  );
                })}
              </div>
            </div>
          );
        })}

      </nav>

      <div className={`shrink-0 pb-2 pt-1 ${slim ? "px-1.5" : "px-2.5"}`}>
        {authEnabled && user && (
          <details ref={accountMenu} className="relative mb-0.5" onBlur={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false;
          }} onKeyDown={(event) => {
            if (event.key !== "Escape" || !event.currentTarget.open) return;
            event.preventDefault();
            event.stopPropagation();
            event.currentTarget.open = false;
            event.currentTarget.querySelector("summary")?.focus();
          }}>
            <summary title={accountName} aria-label={`${accountName}，账号选项${dailyQuota ? `，今日对话 ${dailyQuota}` : ""}`}
              className={`${linkClass} cursor-pointer list-none [&::-webkit-details-marker]:hidden`}>
              <span className="grid h-5 w-5 shrink-0 place-items-center overflow-hidden rounded-full bg-active text-[11px] font-semibold text-accent" aria-hidden="true">
                {user.avatar_url ? (
                  <img src={user.avatar_url} alt="" className="h-full w-full object-cover" />
                ) : (
                  Array.from(accountName.trim())[0]?.toLocaleUpperCase()
                )}
              </span>
              {!slim && <>
                <span className="min-w-0 flex-1 truncate text-[13px] font-medium text-text">{accountName}</span>
                {dailyQuota && <span title={`今日对话 ${dailyQuota}`} className="num shrink-0 text-[11px] text-muted">{dailyQuota}</span>}
              </>}
            </summary>
            <div className="absolute inset-x-0 bottom-full z-10 mb-1 rounded-control border border-line bg-ground p-0.5 shadow-float">
              <button type="button" title="退出登录" aria-label="退出登录" onClick={() => {
                if (accountMenu.current) accountMenu.current.open = false;
                void logout().then(() => onNavigate?.()).catch(toast);
              }} className={`flex h-8 w-full items-center gap-1.5 rounded-control text-[13px] text-text hover:bg-surface hover:text-negative ${slim ? "justify-center" : "px-2"}`}>
                <LogOut size={14} aria-hidden="true" />
                {!slim && "退出登录"}
              </button>
            </div>
          </details>
        )}
        <div className={slim ? "space-y-0.5" : "grid grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-1"}>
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
            className={linkClass}
            onClick={onNavigate}
          >
            <Settings size={15} className="shrink-0" aria-hidden="true" />
            <span className={labelClass}>设置</span>
          </NavLink>
          {!slim && version && <span className="num max-w-20 truncate text-[11px] text-muted" title={version}>{version}</span>}
        </div>
      </div>

      {contextMenu && (
        <SessionContextMenu
          menu={contextMenu}
          pinned={pinnedSet.has(contextMenu.session.id)}
          archived={archivedSet.has(contextMenu.session.id)}
          onClose={() => setContextMenu(null)}
          onPin={() => togglePinSession(contextMenu.session.id)}
          onRename={() => {
            setEditingSessionId(contextMenu.session.id);
            setEditingTitle(contextMenu.session.title);
          }}
          onArchive={() => toggleArchiveSession(contextMenu.session.id)}
          onDelete={() => setDeletingSession(contextMenu.session)}
        />
      )}
      {deletingSession && (
        <ConfirmActionDialog
          title="删除会话"
          description={`确定删除会话「${deletingSession.title}」吗？删除后无法恢复。`}
          confirmLabel="删除"
          onConfirm={confirmDeleteSession}
          onClose={() => setDeletingSession(null)}
        />
      )}
    </div>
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
    return match?.label ?? pageTitles[location.pathname] ?? "MindNook Harness";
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

  return <>
    <aside
      aria-label="应用侧栏"
      className={`fixed inset-y-0 left-0 z-20 hidden flex-col overflow-x-hidden bg-canvas transition-[width] duration-[240ms] ease-[cubic-bezier(0.32,0.72,0,1)] motion-reduce:transition-none md:flex ${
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
    {open && <dialog ref={dialog} id="mobile-navigation" aria-label="应用导航" aria-modal="true" className="mobile-navigation m-0 h-dvh max-h-none w-full max-w-none border-0 bg-transparent p-0 text-text backdrop:bg-black/30" onCancel={event => { event.preventDefault(); setOpen(false); }} onClick={event => { if (event.target === event.currentTarget) setOpen(false); }}>
      <div className="h-full w-[calc(100%_-_24px)] animate-panel-in bg-ground pb-[env(safe-area-inset-bottom)]">
        <Navigation {...props} mobile onNavigate={() => setOpen(false)} closeButton={<button ref={close} type="button" aria-label="关闭菜单" onClick={() => setOpen(false)} className="flex h-11 w-11 shrink-0 items-center justify-center rounded-row text-muted"><X size={20} aria-hidden="true" /></button>} />
      </div>
    </dialog>}
  </>;
}
