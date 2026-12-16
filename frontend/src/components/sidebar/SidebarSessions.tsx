import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Archive, ArchiveRestore, ChevronDown, MoreHorizontal, Pin, Plus, Trash2 } from "lucide-react";
import { api } from "../../api/client";
import type { ChatSession } from "../../api/types";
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
  creatingSession?: boolean;
  onCreateSession?: () => void;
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
  creatingSession = false,
  onCreateSession,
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

  const visibleSessions = sessions
    .filter((s) => !archivedSet.has(s.id))
    .sort((a, b) => {
      const streamDiff = Number(streamingSessionIds.has(b.id)) - Number(streamingSessionIds.has(a.id));
      if (streamDiff !== 0) return streamDiff;
      return Number(pinnedSet.has(b.id)) - Number(pinnedSet.has(a.id));
    });
  const archivedSessions = sessions.filter((s) => archivedSet.has(s.id));
  const DEFAULT_VISIBLE_COUNT = 6;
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
    <div className="pt-2">
      <div className="mb-1 flex items-center justify-between px-2">
        <button
          type="button"
          aria-expanded={open}
          onClick={onToggleOpen}
          className="group flex min-w-0 items-center gap-1 text-[11px] font-medium tracking-wide text-muted transition-colors hover:text-text"
        >
          <span>进行中会话</span>
          <ChevronDown
            size={11}
            aria-hidden="true"
            className={`opacity-60 transition-transform group-hover:opacity-100 ${open ? "" : "-rotate-90"}`}
          />
        </button>
        {onCreateSession && (
          <button
            type="button"
            aria-label="新对话"
            title="新对话"
            disabled={creatingSession}
            onClick={onCreateSession}
            className="flex h-5 w-5 items-center justify-center rounded-control text-muted transition-colors hover:bg-[var(--sidebar-hover)] hover:text-text disabled:opacity-50"
          >
            <Plus size={13} aria-hidden="true" />
          </button>
        )}
      </div>

      <div hidden={!open} className="sidebar-group-content space-y-0.5">
        {displayedSessions.length === 0 ? (
          <p className="px-2.5 py-2 text-[12px] text-muted/80">暂无对话，点击右上角 + 开始</p>
        ) : (
          displayedSessions.map((session) => {
            const active = (pathname === "/" || pathname.startsWith("/chat")) && activeSessionId === session.id;
            const isEditing = editingSessionId === session.id;
            const isPinned = pinnedSet.has(session.id);
            const isStreaming = streamingSessionIds.has(session.id);

            return (
              <div
                key={session.id}
                data-selected={active || undefined}
                onContextMenu={(e) => {
                  e.preventDefault();
                  setContextMenu({ session, x: e.clientX, y: e.clientY });
                }}
                className={`sidebar-session group/session flex items-center rounded-row pr-1 transition-colors ${
                  active
                    ? "bg-[var(--sidebar-active)] font-medium text-[var(--sidebar-active-text)]"
                    : "text-muted hover:bg-[var(--sidebar-hover)] hover:text-text"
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
                      className="flex h-7 min-w-0 flex-1 items-center gap-2 px-2.5 text-left text-[13px] text-inherit"
                    >
                      {isStreaming ? (
                        <span
                          role="img"
                          aria-label="正在生成"
                          className="h-1.5 w-1.5 shrink-0 animate-pulse rounded-full bg-accent"
                        />
                      ) : isPinned ? (
                        <Pin size={11} className="shrink-0 text-accent" aria-hidden="true" />
                      ) : null}
                      <span className="truncate">{session.title}</span>
                    </button>
                    <div className="hidden shrink-0 items-center group-hover/session:flex group-focus-within/session:flex">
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
                        aria-label={`删除会话 ${session.title}`}
                        title="删除会话"
                        onClick={() => setDeletingSession(session)}
                        className="flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted transition-colors hover:text-cinnabar"
                      >
                        <Trash2 size={11} />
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
          })
        )}

        {visibleSessions.length > DEFAULT_VISIBLE_COUNT && (
          <button
            type="button"
            aria-expanded={showAllRecent}
            onClick={() => setShowAllRecent((v) => !v)}
            className="flex h-6 w-full items-center justify-between rounded-row px-2.5 text-[11px] text-muted hover:text-text"
          >
            <span className="tabular-nums">
              {showAllRecent ? "收起较早对话" : `更多对话 (+${hiddenRecentCount})`}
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
              className="flex h-6 w-full items-center justify-between rounded-row px-2.5 text-[11px] text-muted hover:text-text"
            >
              <span className="tabular-nums">已归档 ({archivedSessions.length})</span>
              <ChevronDown size={11} className={showArchived ? "" : "-rotate-90"} aria-hidden="true" />
            </button>
            {showArchived && (
              <div className="mt-0.5 space-y-0.5">
                {archivedSessions.map((session) => (
                  <div
                    key={session.id}
                    className="group/session flex items-center rounded-row pr-1 text-muted hover:bg-[var(--sidebar-hover)] hover:text-text"
                  >
                    <button
                      type="button"
                      onClick={() => {
                        onNavigate?.();
                        navigate(`/?session=${encodeURIComponent(session.id)}`);
                      }}
                      title={session.title}
                      className="flex h-7 min-w-0 flex-1 items-center gap-2 px-2.5 text-left text-[12px]"
                    >
                      <span className="truncate">{session.title}</span>
                    </button>
                    <div className="hidden shrink-0 items-center group-hover/session:flex group-focus-within/session:flex">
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
