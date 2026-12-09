import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  Archive, BookMarked, Brain, ChevronDown, ClipboardList, FileText, Flame,
  FolderOpen, GraduationCap, Home, Layers, LogOut, Menu, MessageSquare, Package,
  PanelLeftClose, PanelLeftOpen, Pencil, Plus, Search, Settings, Trash2, Wrench, X,
} from "lucide-react";
import { api } from "../api/client";
import type { ChatSession, Health } from "../api/types";
import { useAuth } from "../contexts/AuthContext";
import { ConfirmActionDialog } from "./ConfirmActionDialog";
import { useToast } from "./Toast";

const GROUPS_KEY = "ai_learner_sidebar_groups_v1";
const DEFAULT_GROUPS: Record<string, boolean> = { learn: true, insights: true, tools: false, recent: true };
function loadOpenGroups(): Record<string, boolean> {
  try {
    const raw = JSON.parse(localStorage.getItem(GROUPS_KEY) ?? "null");
    if (raw && typeof raw === "object") return { ...DEFAULT_GROUPS, ...raw };
  } catch {
    /* ignore */
  }
  return DEFAULT_GROUPS;
}

function formatRelativeTime(iso?: string): string {
  if (!iso) return "";
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "";
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (diffSec < 60) return "刚刚";
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h`;
  const diffDay = Math.floor(diffHr / 24);
  if (diffDay < 30) return `${diffDay}d`;
  return `${Math.floor(diffDay / 30)}mo`;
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
    ],
  },
  {
    key: "insights",
    label: "学情与资料",
    items: [
      { to: "/knowledge/heatmap", label: "掌握热力图", Icon: Flame },
      { to: "/memories", label: "智慧库", Icon: Brain, match: (p) => p === "/memories" || p === "/wisdom" },
      { to: "/notes/archive", label: "笔记与收藏", Icon: Archive, match: (p) => p === "/notes/archive" || p === "/workspace" },
      { to: "/library", label: "资料库", Icon: FolderOpen },
    ],
  },
  {
    key: "tools",
    label: "工具与研究",
    items: [
      { to: "/tools", label: "识图", Icon: Wrench },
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
  const { pathname, search } = useLocation();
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
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const version = !health?.version || health.version.startsWith("Beta") ? "v3.5" : health.version;
  const slim = !mobile && collapsed;
  const linkClass = `nav-link flex ${mobile ? "h-11 px-3" : slim ? "h-8 justify-center px-0" : "h-8 px-2.5"} items-center gap-2.5 rounded-row border-2 border-transparent text-sm transition-[background-color,border-color,color] duration-150`;
  const labelClass = slim ? "hidden" : "inline";
  const activeSessionId = new URLSearchParams(search).get("session");

  const loadRecentSessions = useCallback(() => {
    void api.sessions()
      .then((list) => setRecentSessions(list.filter((s) => s.title !== "快捷提问").slice(0, 6)))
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
      setRecentSessions((old) => [created, ...old.filter((s) => s.id !== created.id)].slice(0, 6));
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
        <NavLink to="/" onClick={onNavigate} aria-label="MindNook 首页" className="flex min-w-0 items-center gap-2.5">
          <img src="/icon.svg" alt="" aria-hidden="true" width={24} height={24} className="shrink-0 rounded-[7px]" />
          {!slim && <span className="truncate text-[15px] font-semibold tracking-tight text-text">MindNook</span>}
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

      <nav aria-label="主导航" className={`min-h-0 flex-1 space-y-2.5 overflow-y-auto overscroll-contain py-2 ${slim ? "px-1.5" : "px-2.5"}`}>
        <div className="space-y-0.5">
          <button type="button" aria-label="全局搜索" title="全局搜索 Ctrl+K" className={`${linkClass} w-full text-muted hover:bg-ground/70 focus-visible:ring-2 focus-visible:ring-accent`}
            onClick={() => { onNavigate?.(); onSearch(); }}>
            <Search size={16} className="shrink-0" aria-hidden="true" />
            <span className={labelClass}>全局搜索</span>
            {!slim && !mobile && <kbd className="ml-auto text-xs opacity-75">⌃K</kbd>}
          </button>
          <NavLink to="/" end title="首页" aria-label="首页" className={linkClass} onClick={onNavigate}>
            <Home size={16} className="shrink-0" aria-hidden="true" />
            <span className={labelClass}>首页</span>
          </NavLink>
        </div>

        {/* Q2：最近对话置于顶部功能分组之上，支持随时一键新建与切换 */}
        {!slim && (
          <div>
            <div className="mb-0.5 flex h-9 items-center justify-between rounded-row px-2.5 text-sm font-semibold text-text/90 transition-colors hover:bg-active/65">
              <button
                type="button"
                aria-expanded={openGroups.recent !== false}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => toggleGroup("recent")}
                className="flex min-w-0 flex-1 items-center gap-1.5 text-left transition-colors hover:text-text focus:outline-none"
              >
                <span>最近对话</span>
                <ChevronDown size={14} className={`text-muted transition-transform duration-200 ${openGroups.recent !== false ? "" : "-rotate-90"}`} />
              </button>
              <button
                type="button"
                aria-label="新建对话"
                title="新建对话"
                disabled={creatingSession}
                onClick={() => void handleCreateSession()}
                className="flex h-6 w-6 shrink-0 items-center justify-center rounded-control text-muted transition-colors hover:bg-ground/80 hover:text-text disabled:opacity-50"
              >
                <Plus size={14} />
              </button>
            </div>
            <div
              className={`grid transition-[grid-template-rows,opacity] duration-[280ms] ease-[cubic-bezier(0.32,0.72,0,1)] motion-reduce:transition-none ${
                openGroups.recent !== false ? "grid-rows-[1fr] opacity-100" : "pointer-events-none grid-rows-[0fr] opacity-0"
              }`}
            >
              <div className="min-h-0 max-h-48 space-y-0.5 overflow-y-auto overscroll-contain pl-2">
                {recentSessions.length === 0 ? (
                  <button
                    type="button"
                    disabled={creatingSession}
                    onClick={() => void handleCreateSession()}
                    className="flex h-8 w-full items-center gap-2 rounded-row px-2.5 text-left text-[13px] text-muted transition-colors hover:bg-active/75 hover:text-text"
                  >
                    <Plus size={14} className="shrink-0 opacity-75" aria-hidden="true" />
                    <span>开始一段新对话</span>
                  </button>
                ) : recentSessions.map((session) => {
                  const active = (pathname === "/" || pathname.startsWith("/chat")) && activeSessionId === session.id;
                  const isEditing = editingSessionId === session.id;
                  const relTime = formatRelativeTime(session.updated_at || session.created_at);
                  return (
                    <div
                      key={session.id}
                      className={`group/session flex items-center rounded-row border pr-1 transition-colors duration-150 ${
                        active
                          ? "border-line/80 bg-active font-medium text-text shadow-[0_1px_2px_rgba(0,0,0,0.03)]"
                          : "border-transparent text-muted hover:bg-active/75 hover:text-text"
                      }`}
                    >
                      {isEditing ? (
                        <input
                          type="text"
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
                            <MessageSquare size={14} className="shrink-0 opacity-75" aria-hidden="true" />
                            <span className="truncate">{session.title}</span>
                          </button>
                          {relTime && (
                            <span className="num shrink-0 px-1.5 text-[11px] text-muted/75 group-hover/session:hidden group-focus-within/session:hidden">
                              {relTime}
                            </span>
                          )}
                          <div className="hidden shrink-0 items-center group-hover/session:flex group-focus-within/session:flex">
                            <button
                              type="button"
                              aria-label={`重命名会话 ${session.title}`}
                              title="重命名会话"
                              onClick={() => {
                                setEditingSessionId(session.id);
                                setEditingTitle(session.title);
                              }}
                              className="flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted transition-colors hover:text-text"
                            >
                              <Pencil size={11} />
                            </button>
                            <button
                              type="button"
                              aria-label={`删除会话 ${session.title}`}
                              title="删除会话"
                              onClick={() => setDeletingSession(session)}
                              className="flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted transition-colors hover:text-negative"
                            >
                              <Trash2 size={12} />
                            </button>
                          </div>
                        </>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        )}

        {/* 三组可折叠分类 + grid-rows 顺滑上补动画 */}
        {navGroups.map((group) => {
          const isOpen = openGroups[group.key] !== false;
          return (
            <div key={group.key}>
              {!slim && (
                <button
                  type="button"
                  aria-expanded={isOpen}
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => toggleGroup(group.key)}
                  className="mb-0.5 flex h-9 w-full items-center justify-between rounded-row px-2.5 text-sm font-semibold text-text/90 transition-colors hover:bg-active/65 hover:text-text focus:outline-none"
                >
                  <span>{group.label}</span>
                  <ChevronDown size={14} className={`text-muted transition-transform duration-200 ${isOpen ? "" : "-rotate-90"}`} />
                </button>
              )}
              <div
                className={slim ? "space-y-0.5" : `grid transition-[grid-template-rows,opacity] duration-[280ms] ease-[cubic-bezier(0.32,0.72,0,1)] motion-reduce:transition-none ${
                  isOpen ? "grid-rows-[1fr] opacity-100" : "pointer-events-none grid-rows-[0fr] opacity-0"
                }`}
              >
                <div className={slim ? "space-y-0.5" : "min-h-0 space-y-0.5 overflow-hidden pl-2"}>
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
            </div>
          );
        })}

        {/* 三组可折叠分类 + grid-rows 顺滑上补动画 */}
      </nav>

      {/* 左下角：云端账号状态、设置与版本号 */}
      <div className={`shrink-0 pb-3 pt-2 ${slim ? "px-1.5" : "px-2.5"}`}>
        {authEnabled && user && !slim && (
          <div className="mb-2 flex items-center justify-between gap-2 rounded-row border border-line bg-ground/80 px-2.5 py-2">
            <div className="min-w-0">
              <div className="flex items-center gap-1.5">
                <span className="truncate text-xs font-medium text-text" title={user.display_name || user.username}>
                  {user.display_name || user.username}
                </span>
                <span className="shrink-0 rounded bg-surface px-1.5 py-0.5 text-[10px] text-accent">
                  {user.role === "admin" ? "管理员" : "成员"}
                </span>
              </div>
              {quota && (
                <p className="mt-0.5 text-[11px] text-muted">
                  {quota.daily_chat_limit === null
                    ? `今日对话 ${quota.daily_chat_used} 次`
                    : `今日对话 ${quota.daily_chat_used}/${quota.daily_chat_limit}`}
                </p>
              )}
            </div>
            <button
              type="button"
              title="退出登录"
              aria-label="退出登录"
              onClick={() => {
                void logout().then(() => onNavigate?.());
              }}
              className="flex h-7 w-7 shrink-0 items-center justify-center rounded text-muted transition-colors hover:bg-surface hover:text-negative"
            >
              <LogOut size={14} aria-hidden="true" />
            </button>
          </div>
        )}
        {authEnabled && user && slim && (
          <button
            type="button"
            title={`退出登录（${user.display_name || user.username}）`}
            aria-label="退出登录"
            onClick={() => {
              void logout().then(() => onNavigate?.());
            }}
            className={`${linkClass} mb-0.5 w-full`}
          >
            <LogOut size={16} className="shrink-0" aria-hidden="true" />
          </button>
        )}
        <NavLink to="/settings" title="设置" aria-label="设置" className={linkClass} onClick={onNavigate}>
          <Settings size={16} className="shrink-0" aria-hidden="true" />
          <span className={labelClass}>设置</span>
        </NavLink>
        {!slim && <p className="num mt-2 px-2.5 text-[12px] text-muted/75">{version}</p>}
      </div>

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
