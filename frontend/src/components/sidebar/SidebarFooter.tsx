import { useRef, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { Activity, LogOut, MessageSquarePlus, Moon, Settings, Sun } from "lucide-react";
import { useAuth } from "../../contexts/AuthContext";
import { resolveTheme, setTheme, type ThemeId } from "../../theme";
import { useToast } from "../Toast";

interface SidebarFooterProps {
  slim: boolean;
  version: string;
  onOpenTasks?: () => void;
  onOpenFeedback: () => void;
  onNavigate?: () => void;
  activeTaskCount: number;
  pendingApprovalCount: number;
}

export function SidebarFooter({
  slim,
  version,
  onOpenTasks,
  onOpenFeedback,
  onNavigate,
  activeTaskCount,
  pendingApprovalCount,
}: SidebarFooterProps) {
  const routerLocation = useLocation();
  const toast = useToast();
  const { authEnabled, user, quota, logout } = useAuth();
  const [themeId, setThemeId] = useState<ThemeId>(() => resolveTheme());
  const accountMenu = useRef<HTMLDetailsElement>(null);

  const accountName = user?.display_name || user?.username || "本地用户";
  const dailyQuota = quota && `${quota.daily_chat_used}${quota.daily_chat_limit === null ? " 次" : `/${quota.daily_chat_limit}`}`;
  const badgeCount = pendingApprovalCount > 0 ? pendingApprovalCount : activeTaskCount;

  function handleToggleTheme() {
    const next: ThemeId = themeId === "night" ? "paper" : "night";
    setTheme(next);
    setThemeId(next);
  }

  return (
    <div className={`shrink-0 space-y-2 border-t border-[var(--sidebar-border)] pb-2.5 pt-2 ${slim ? "px-1.5" : "px-2.5"}`}>
      {onOpenTasks && (
        <button
          type="button"
          onClick={() => { onNavigate?.(); onOpenTasks(); }}
          title="后台任务"
          aria-label={`后台任务，${badgeCount} 项`}
          className={`flex w-full items-center gap-2 rounded-[10px] border border-line bg-ground transition-colors hover:border-control ${
            slim ? "h-8 justify-center px-0" : "px-2.5 py-1.5"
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
            <div className="flex min-w-0 flex-1 items-center gap-2 px-1">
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
          title={themeId === "night" ? "切换日间纸墨" : "切换夜间沉墨"}
          aria-label={themeId === "night" ? "切换日间纸墨" : "切换夜间沉墨"}
          onClick={handleToggleTheme}
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded-control text-muted transition-colors hover:bg-[var(--sidebar-hover)] hover:text-text"
        >
          {themeId === "night" ? <Sun size={14} aria-hidden="true" /> : <Moon size={14} aria-hidden="true" />}
        </button>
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
  );
}
