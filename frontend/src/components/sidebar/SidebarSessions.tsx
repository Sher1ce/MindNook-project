import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Archive, ArchiveRestore, ChevronDown, MessageSquare, MoreHorizontal, Pin, Trash2 } from "lucide-react";
import { api } from "../../api/client";
import type { ChatSession } from "../../api/types";
import { formatRelativeTime } from "../../utils/formatRelativeTime";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { useToast } from "../Toast";
import { SessionContextMenu, useSessionPrefs, type SessionMenuState } from "./SessionContextMenu";

interface SidebarSessionsProps {
  userId: string;
  sessions: ChatSession[];
  activeSessionId: string | null;
  streamingSessionIds: ReadonlySet<string>;
  pathname: string;
  open: boolean;
  groupHeadingClass: string;
  groupChevronClass: string;
  onToggleOpen: () => void;
  onNavigate?: () => void;
  onSessionsChange: (updater: (prev: ChatSession[]) => ChatSession[]) => void;
}

export function SidebarSessions({
  userId,
  sessions,
  activeSessionId,
  streamingSessionIds,
  pathname,
  open,
  groupHeadingClass,
  groupChevronClass,
  onToggleOpen,
  onNavigate,
  onSessionsChange,
}: SidebarSessionsProps) {
  const navigate = useNavigate();
  const toast = useToast();
  const { archivedSet, pinnedSet, toggleArchive, togglePin } = useSessionPrefs(userId);
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const [showAllRecent, setShowAllRecent] = useState(false);
  const [showArchived, setShowArchived] = useState(false);
  const [contextMenu, setContextMenu] = useState<SessionMenuState | null>(null);
  const [deletingSession, setDeletingSession] = useState<ChatSession | null>(null);

  if (sessions.length === 0) return null;

  const visibleSessions = sessions
    .filter((s) => !archivedSet.has(s.id))
    .sort((a, b) => Number(pinnedSet.has(b.id)) - Number(pinnedSet.has(a.id)));
  const archivedSessions = sessions.filter((s) => archivedSet.has(s.id));
  const DEFAULT_VISIBLE_COUNT = 4;
  const displayedSessions = showAllRecent || visibleSessions.length <= DEFAULT_VISIBLE_COUNT
    ? visibleSessions
    : (() => {
        const top = visibleSessions.slice(0, DEFAULT_VISIBLE_COUNT);
        if (activeSessionId && !top.some((s) => s.id === activeSessionId)) {
          const activeItem = visibleSessions.find((s) => s.id === activeSessionId);
          if (activeItem) return [...top.slice(0, DEFAULT_VISIBLE_COUNT - 1), activeItem];
        }
        return top;
      })();
  const hiddenRecentCount = Math.max(0, visibleSessions.length - displayedSessions.length);

  async function commitRename(session: ChatSession) {
    const next = editingTitle.trim();
    setEditingSessionId(null);
    if (!next || next === session.title) return;
    try {
      const updated = await api.renameSession(session.id, next);
      onSessionsChange((old) => old.map((s) => (s.id === session.id ? updated : s)));
      window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "sidebar" } }));
    } catch (cause) {
      toast(cause);
    }
  }

  async function confirmDelete() {
    if (!deletingSession) return;
    try {
      await api.deleteSession(deletingSession.id);
      onSessionsChange((old) => old.filter((s) => s.id !== deletingSession.id));
      setDeletingSession(null);
      window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "sidebar" } }));
    } catch (cause) {
      toast(cause);
    }
  }

  return (
    <div>
      <button type="button" aria-expanded={open} className={groupHeadingClass} onClick={onToggleOpen}>
        <span>最近对话</span>
        <ChevronDown size={12} aria-hidden="true" className={`${groupChevronClass} ${open ? "" : "-rotate-90"}`} />
      </button>
      <div hidden={!open} className={`sidebar-group-content space-y-0.5 pl-1.5 ${showAllRecent || showArchived ? "max-h-52 overflow-y-auto overscroll-contain" : ""}`}>
        {displayedSessions.map((session) => {
          const active = (pathname === "/" || pathname.startsWith("/chat")) && activeSessionId === session.id;
          const isEditing = editingSessionId === session.id;
          const isPinned = pinnedSet.has(session.id);
          const isStreaming = streamingSessionIds.has(session.id);
          const relTime = formatRelativeTime(session.updated_at || session.created_at);

          return (
            <div
              key={session.id}
              data-selected={active || undefined}
              onContextMenu={(e) => {
                e.preventDefault();
                setContextMenu({ session, x: e.clientX, y: e.clientY });
              }}
              className={`sidebar-session group/session flex items-center rounded-row border pr-1 transition-colors ${
                active
                  ? "border-transparent bg-[var(--sidebar-active)] font-medium text-[var(--sidebar-active-text)]"
                  : "border-transparent text-muted hover:bg-[var(--sidebar-hover)] hover:text-text"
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
                  onBlur={() => void commitRename(session)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") void commitRename(session);
                    else if (e.key === "Escape") setEditingSessionId(null);
                  }}
                  className="mx-1.5 my-0.5 h-6 min-w-0 flex-1 rounded border border-accent bg-ground px-2 text-[12px] text-text focus:outline-none"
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
                    className="flex h-7 min-w-0 flex-1 items-center gap-2 px-2 text-left text-[13px] text-inherit"
                  >
                    {isStreaming ? (
                      <span
                        role="img"
                        aria-label="正在生成"
                        className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-accent"
                      />
                    ) : isPinned ? (
                      <Pin size={12} className={`shrink-0 ${active ? "text-[var(--sidebar-active-text)]" : "text-accent"}`} aria-hidden="true" />
                    ) : (
                      <MessageSquare size={13} className={`shrink-0 ${active ? "text-[var(--sidebar-active-text)]" : "opacity-75"}`} aria-hidden="true" />
                    )}
                    <span className="truncate">{session.title}</span>
                  </button>
                  {relTime && (
                    <span className={`sidebar-session-time num shrink-0 px-1.5 text-[11px] group-hover/session:hidden group-focus-within/session:hidden ${
                      active ? "text-[var(--sidebar-active-text)]/75" : "text-muted"
                    }`}>
                      {relTime}
                    </span>
                  )}
                  <div className="hidden shrink-0 items-center group-hover/session:flex group-focus-within/session:flex">
                    <button
                      type="button"
                      aria-label={isPinned ? `取消置顶 ${session.title}` : `置顶 ${session.title}`}
                      title={isPinned ? "取消置顶" : "置顶"}
                      onClick={() => togglePin(session.id)}
                      className={`flex h-6 w-6 shrink-0 items-center justify-center rounded transition-colors hover:text-text ${isPinned ? "text-accent" : "text-muted"}`}
                    >
                      <Pin size={11} />
                    </button>
                    <button
                      type="button"
                      aria-label={`归档会话 ${session.title}`}
                      title="归档会话"
                      onClick={() => toggleArchive(session.id)}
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

        {visibleSessions.length > DEFAULT_VISIBLE_COUNT && (
          <button
            type="button"
            aria-expanded={showAllRecent}
            onClick={() => setShowAllRecent((v) => !v)}
            className="flex h-6 w-full items-center justify-between rounded-row px-2 text-[11px] text-muted hover:text-text"
          >
            <span className="tabular-nums">
              {showAllRecent ? "收起较早对话" : `展开更多对话（+${hiddenRecentCount}）`}
            </span>
            <ChevronDown size={11} className={showAllRecent ? "" : "-rotate-90"} aria-hidden="true" />
          </button>
        )}

        {archivedSessions.length > 0 && (
          <div className="pt-0.5">
            <button
              type="button"
              aria-expanded={showArchived}
              onClick={() => setShowArchived((v) => !v)}
              className="flex h-6 w-full items-center justify-between rounded-row px-2 text-[11px] text-muted hover:text-text"
            >
              <span className="tabular-nums">已归档（{archivedSessions.length}）</span>
              <ChevronDown size={11} className={showArchived ? "" : "-rotate-90"} aria-hidden="true" />
            </button>
            {showArchived && (
              <div className="mt-0.5 space-y-0.5">
                {archivedSessions.map((session) => (
                  <div key={session.id} className="group/session flex items-center rounded-row pr-1 text-muted hover:bg-[var(--sidebar-hover)] hover:text-text">
                    <button
                      type="button"
                      onClick={() => {
                        onNavigate?.();
                        navigate(`/?session=${encodeURIComponent(session.id)}`);
                      }}
                      title={session.title}
                      className="flex h-7 min-w-0 flex-1 items-center gap-2 px-2 text-left text-[12px]"
                    >
                      <Archive size={12} className="shrink-0 opacity-70" aria-hidden="true" />
                      <span className="truncate">{session.title}</span>
                    </button>
                    <button
                      type="button"
                      aria-label={`取消归档 ${session.title}`}
                      title="移出归档"
                      onClick={() => toggleArchive(session.id)}
                      className="flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted hover:text-text"
                    >
                      <ArchiveRestore size={11} />
                    </button>
                    <button
                      type="button"
                      aria-label={`删除会话 ${session.title}`}
                      title="删除会话"
                      onClick={() => setDeletingSession(session)}
                      className="flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted hover:text-cinnabar"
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

      {contextMenu && (
        <SessionContextMenu
          menu={contextMenu}
          pinned={pinnedSet.has(contextMenu.session.id)}
          archived={archivedSet.has(contextMenu.session.id)}
          onClose={() => setContextMenu(null)}
          onPin={() => togglePin(contextMenu.session.id)}
          onRename={() => {
            setEditingSessionId(contextMenu.session.id);
            setEditingTitle(contextMenu.session.title);
          }}
          onArchive={() => toggleArchive(contextMenu.session.id)}
          onDelete={() => setDeletingSession(contextMenu.session)}
        />
      )}
      {deletingSession && (
        <ConfirmActionDialog
          title="删除会话"
          description={`确定删除会话「${deletingSession.title}」吗？删除后无法恢复。`}
          confirmLabel="删除"
          onConfirm={confirmDelete}
          onClose={() => setDeletingSession(null)}
        />
      )}
    </div>
  );
}
