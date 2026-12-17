import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Archive, ArchiveRestore, ChevronDown, ListChecks, MoreHorizontal, Pin, Plus, Trash2 } from "lucide-react";
import { api, ApiError } from "../../api/client";
import type { ChatSession } from "../../api/types";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { useToast } from "../Toast";
import { SessionBatchBar } from "./SessionBatchBar";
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

const UNDO_DURATION_MS = 5000;

function isUnsupportedEndpoint(error: unknown): boolean {
  return error instanceof ApiError && [404, 405, 501].includes(error.status);
}

function broadcastSessionsChanged() {
  window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "sidebar" } }));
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
  const { archivedSet, pinnedSet, setArchivedBatch, togglePin } = useSessionPrefs(userId);
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const [showAllRecent, setShowAllRecent] = useState(false);
  const [showArchived, setShowArchived] = useState(false);
  const [manageMode, setManageMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [batchBusy, setBatchBusy] = useState(false);
  const [contextMenu, setContextMenu] = useState<SessionMenuState | null>(null);
  const [deletingSession, setDeletingSession] = useState<ChatSession | null>(null);

  const isArchived = (session: ChatSession) => Boolean(session.archived || session.archived_at || archivedSet.has(session.id));
  const visibleSessions = sessions
    .filter((s) => !isArchived(s))
    .sort((a, b) => {
      const streamDiff = Number(streamingSessionIds.has(b.id)) - Number(streamingSessionIds.has(a.id));
      if (streamDiff !== 0) return streamDiff;
      return Number(pinnedSet.has(b.id)) - Number(pinnedSet.has(a.id));
    });
  const archivedSessions = sessions.filter(isArchived);
  const DEFAULT_VISIBLE_COUNT = 6;
  const displayedSessions = manageMode || showAllRecent || visibleSessions.length <= DEFAULT_VISIBLE_COUNT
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
  const selectedSet = new Set(selectedIds);
  const selectableIds = visibleSessions.map((s) => s.id);
  const allSelected = selectableIds.length > 0 && selectableIds.every((id) => selectedSet.has(id));

  async function reloadSessions() {
    const fresh = (await api.sessions()).filter((s) => s.title !== "快捷提问");
    onSessionsChange(() => fresh);
    broadcastSessionsChanged();
  }

  function toggleManageMode() {
    setManageMode((prev) => {
      if (prev) setSelectedIds([]);
      else if (!open) onToggleOpen();
      return !prev;
    });
  }

  function toggleSelected(sessionId: string) {
    setSelectedIds((prev) => (prev.includes(sessionId) ? prev.filter((id) => id !== sessionId) : [...prev, sessionId]));
  }

  function toggleSelectAll() {
    setSelectedIds(allSelected ? [] : selectableIds);
  }

  async function commitRename(session: ChatSession) {
    const next = editingTitle.trim();
    setEditingSessionId(null);
    if (!next || next === session.title) return;
    try {
      const updated = await api.renameSession(session.id, next);
      onSessionsChange((old) => old.map((s) => (s.id === session.id ? updated : s)));
      broadcastSessionsChanged();
    } catch (cause) {
      toast(cause);
    }
  }

  function showUndoRestoreToast(label: string, sessionIds: string[], single = false) {
    toast(label, "success", {
      durationMs: UNDO_DURATION_MS,
      actionLabel: "撤销",
      onAction: async () => {
        try {
          if (single && sessionIds.length === 1) {
            await api.restoreSession(sessionIds[0]);
          } else {
            await api.batchSessions({ session_ids: sessionIds, action: "restore" });
          }
          setArchivedBatch(sessionIds, false);
          await reloadSessions();
          toast(single ? "已恢复会话" : `已恢复 ${sessionIds.length} 个会话`, "success");
        } catch (cause) {
          if (isUnsupportedEndpoint(cause)) {
            toast("当前服务暂未启用会话恢复接口", "error");
          } else {
            toast(cause);
          }
        }
      },
    });
  }

  async function handleToggleArchive(session: ChatSession) {
    const currentlyArchived = isArchived(session);
    const action = currentlyArchived ? "restore" : "archive";
    try {
      await api.batchSessions({ session_ids: [session.id], action });
    } catch (cause) {
      if (!isUnsupportedEndpoint(cause)) {
        toast(cause);
        return;
      }
    }
    setArchivedBatch([session.id], !currentlyArchived);
    onSessionsChange((old) => old.map((s) => (
      s.id === session.id ? { ...s, archived: !currentlyArchived, archived_at: currentlyArchived ? null : s.archived_at } : s
    )));
    broadcastSessionsChanged();
  }

  async function confirmDelete() {
    if (!deletingSession) return;
    const target = deletingSession;
    try {
      await api.deleteSession(target.id);
      onSessionsChange((old) => old.filter((s) => s.id !== target.id));
      setSelectedIds((prev) => prev.filter((id) => id !== target.id));
      setDeletingSession(null);
      broadcastSessionsChanged();
      showUndoRestoreToast(`已删除会话「${target.title}」`, [target.id], true);
    } catch (cause) {
      toast(cause);
    }
  }

  async function handleBatchArchive() {
    if (!selectedIds.length || batchBusy) return;
    const ids = [...selectedIds];
    setBatchBusy(true);
    try {
      try {
        await api.batchSessions({ session_ids: ids, action: "archive" });
      } catch (cause) {
        if (!isUnsupportedEndpoint(cause)) throw cause;
      }
      setArchivedBatch(ids, true);
      onSessionsChange((old) => old.map((s) => (ids.includes(s.id) ? { ...s, archived: true } : s)));
      setSelectedIds([]);
      broadcastSessionsChanged();
      toast(`已归档 ${ids.length} 个会话`, "success");
    } catch (cause) {
      toast(cause);
    } finally {
      setBatchBusy(false);
    }
  }

  async function handleBatchDelete() {
    if (!selectedIds.length || batchBusy) return;
    const ids = [...selectedIds];
    setBatchBusy(true);
    try {
      try {
        await api.batchSessions({ session_ids: ids, action: "delete" });
      } catch (cause) {
        if (!isUnsupportedEndpoint(cause)) throw cause;
        await Promise.allSettled(ids.map((sessionId) => api.deleteSession(sessionId)));
      }
      const idSet = new Set(ids);
      onSessionsChange((old) => old.filter((s) => !idSet.has(s.id)));
      setSelectedIds([]);
      broadcastSessionsChanged();
      showUndoRestoreToast(`已删除 ${ids.length} 个会话`, ids, false);
    } catch (cause) {
      toast(cause);
    } finally {
      setBatchBusy(false);
    }
  }

  async function handleCleanupEmpty() {
    if (batchBusy) return;
    setBatchBusy(true);
    try {
      let deletedIds: string[] = [];
      let count = 0;
      try {
        const res = await api.cleanupEmptySessions();
        deletedIds = res.deleted_ids ?? [];
        count = res.deleted_count ?? res.removed_count ?? deletedIds.length;
      } catch (cause) {
        if (!isUnsupportedEndpoint(cause)) throw cause;
        const emptyIds = visibleSessions
          .filter((s) => s.message_count === 0 && s.id !== activeSessionId)
          .map((s) => s.id);
        if (emptyIds.length) {
          await Promise.allSettled(emptyIds.map((sessionId) => api.deleteSession(sessionId)));
        }
        deletedIds = emptyIds;
        count = emptyIds.length;
      }
      await reloadSessions();
      setSelectedIds([]);
      if (count <= 0) {
        toast("没有可清理的空会话", "success");
      } else if (deletedIds.length > 0) {
        showUndoRestoreToast(`已清理 ${count} 个空会话`, deletedIds, false);
      } else {
        toast(`已清理 ${count} 个空会话`, "success");
      }
    } catch (cause) {
      toast(cause);
    } finally {
      setBatchBusy(false);
    }
  }

  return (
    <div className="pt-2">
      <div className="mb-1 flex items-center justify-between gap-1 px-2">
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
        <div className="flex shrink-0 items-center gap-0.5">
          {visibleSessions.length > 0 && (
            <button
              type="button"
              aria-pressed={manageMode}
              onClick={toggleManageMode}
              title={manageMode ? "退出批量管理" : "批量管理会话"}
              className={`inline-flex h-5 items-center gap-0.5 rounded-control px-1.5 text-[11px] font-medium transition-colors ${
                manageMode
                  ? "bg-accent-soft text-accent"
                  : "text-muted hover:bg-[var(--sidebar-hover)] hover:text-text"
              }`}
            >
              <ListChecks size={11} aria-hidden="true" />
              <span>{manageMode ? "完成" : "管理"}</span>
            </button>
          )}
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
      </div>

      <div hidden={!open} className="sidebar-group-content space-y-0.5">
        {manageMode && (
          <SessionBatchBar
            totalCount={visibleSessions.length}
            selectedCount={selectedIds.length}
            allSelected={allSelected}
            busy={batchBusy}
            onToggleSelectAll={toggleSelectAll}
            onBatchArchive={() => void handleBatchArchive()}
            onBatchDelete={() => void handleBatchDelete()}
            onCleanupEmpty={() => void handleCleanupEmpty()}
          />
        )}

        {displayedSessions.length === 0 ? (
          <p className="px-2.5 py-2 text-[12px] text-muted/80">暂无对话，点击右上角 + 开始</p>
        ) : (
          displayedSessions.map((session) => {
            const active = (pathname === "/" || pathname.startsWith("/chat")) && activeSessionId === session.id;
            const isEditing = !manageMode && editingSessionId === session.id;
            const isPinned = pinnedSet.has(session.id);
            const isStreaming = streamingSessionIds.has(session.id);
            const isSelected = selectedSet.has(session.id);

            return (
              <div
                key={session.id}
                data-selected={active || undefined}
                onContextMenu={(e) => {
                  if (manageMode) return;
                  e.preventDefault();
                  setContextMenu({ session, x: e.clientX, y: e.clientY });
                }}
                className={`sidebar-session group/session flex items-center rounded-row pr-1 transition-colors ${
                  manageMode && isSelected
                    ? "bg-accent-soft/80 text-accent"
                    : active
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
                ) : manageMode ? (
                  <label className="flex h-7 min-w-0 flex-1 cursor-pointer items-center gap-2 px-2 text-[13px] text-inherit">
                    <input
                      type="checkbox"
                      checked={isSelected}
                      disabled={batchBusy}
                      onChange={() => toggleSelected(session.id)}
                      className="h-3.5 w-3.5 shrink-0 accent-accent"
                    />
                    <span className="truncate">{session.title}</span>
                    {session.message_count === 0 && (
                      <span className="ml-auto shrink-0 rounded bg-surface px-1 text-[10px] text-muted">空</span>
                    )}
                  </label>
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
                        onClick={() => void handleToggleArchive(session)}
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

        {!manageMode && visibleSessions.length > DEFAULT_VISIBLE_COUNT && (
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
                        onClick={() => void handleToggleArchive(session)}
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
          archived={isArchived(contextMenu.session)}
          onClose={() => setContextMenu(null)}
          onPin={() => togglePin(contextMenu.session.id)}
          onRename={() => {
            setEditingSessionId(contextMenu.session.id);
            setEditingTitle(contextMenu.session.title);
          }}
          onArchive={() => void handleToggleArchive(contextMenu.session)}
          onDelete={() => setDeletingSession(contextMenu.session)}
        />
      )}
      {deletingSession && (
        <ConfirmActionDialog
          title="删除会话"
          description={`确定删除会话「${deletingSession.title}」吗？删除后可在 5 秒内撤销。`}
          confirmLabel="删除"
          onConfirm={confirmDelete}
          onClose={() => setDeletingSession(null)}
        />
      )}
    </div>
  );
}
