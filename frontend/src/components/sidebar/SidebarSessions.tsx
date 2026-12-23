import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArchiveRestore, ChevronDown, Layers, ListChecks, Plus, Trash2 } from "lucide-react";
import { api, ApiError } from "../../api/client";
import type { ChatSession, Subject } from "../../api/types";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { useToast } from "../Toast";
import { SessionBatchBar } from "./SessionBatchBar";
import { SessionContextMenu, useSessionPrefs, type SessionMenuState } from "./SessionContextMenu";
import { SessionRowItem } from "./SessionRowItem";
import { groupSessionsBySubject, useSessionGroupPrefs } from "./sessionGrouping";

interface SidebarSessionsProps {
  userId: string;
  sessions: ChatSession[];
  subjects?: Subject[];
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
  subjects = [],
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
  const {
    groupBySubject,
    collapsedSet,
    toggleGroupBySubject,
    toggleGroupCollapsed,
  } = useSessionGroupPrefs(userId);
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
  const sessionGroups = useMemo(
    () => groupSessionsBySubject(visibleSessions, subjects),
    [visibleSessions, subjects],
  );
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
            <>
              <button
                type="button"
                aria-pressed={groupBySubject}
                aria-label={groupBySubject ? "切换为按时间平铺" : "按学科笔记本分组"}
                title={groupBySubject ? "当前按学科分组（点击平铺）" : "当前按时间平铺（点击按学科分组）"}
                onClick={() => {
                  if (!open) onToggleOpen();
                  toggleGroupBySubject();
                }}
                className={`flex h-5 w-5 items-center justify-center rounded-control transition-colors ${
                  groupBySubject
                    ? "bg-accent-soft text-accent"
                    : "text-muted hover:bg-[var(--sidebar-hover)] hover:text-text"
                }`}
              >
                <Layers size={11} aria-hidden="true" />
              </button>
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
            </>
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

        {visibleSessions.length === 0 ? (
          <p className="px-2.5 py-2 text-[12px] text-muted/80">暂无对话，点击右上角 + 开始</p>
        ) : groupBySubject ? (
          <div className="space-y-1">
            {sessionGroups.map((group) => {
              const collapsed = collapsedSet.has(group.key);
              const hasActive = group.sessions.some(
                (s) => pathname.startsWith("/chat") && activeSessionId === s.id,
              );
              const hasStreaming = group.sessions.some((s) => streamingSessionIds.has(s.id));
              return (
                <div key={group.key} className="space-y-0.5">
                  <button
                    type="button"
                    aria-expanded={!collapsed}
                    onClick={() => toggleGroupCollapsed(group.key)}
                    className="group/grp flex h-6 w-full items-center gap-1.5 rounded-row px-2 text-left text-[11px] font-medium text-muted transition-colors hover:bg-[var(--sidebar-hover)] hover:text-text"
                  >
                    <ChevronDown
                      size={11}
                      aria-hidden="true"
                      className={`shrink-0 opacity-65 transition-transform group-hover/grp:opacity-100 ${
                        collapsed ? "-rotate-90" : ""
                      }`}
                    />
                    <span
                      aria-hidden="true"
                      className={`h-1.5 w-1.5 shrink-0 rounded-full ${group.isUnassigned ? "opacity-55" : ""}`}
                      style={{ backgroundColor: group.dotColor }}
                    />
                    <span className="min-w-0 flex-1 truncate">{group.label}</span>
                    {collapsed && (hasStreaming || hasActive) && (
                      <span
                        aria-hidden="true"
                        className={`h-1.5 w-1.5 shrink-0 rounded-full bg-accent ${
                          hasStreaming ? "animate-pulse" : "opacity-75"
                        }`}
                      />
                    )}
                    <span className="shrink-0 tabular-nums text-[10px] text-muted/80">
                      ({group.sessions.length})
                    </span>
                  </button>
                  {!collapsed && (
                    <div className="ml-2 space-y-0.5 border-l border-[var(--sidebar-border)]/70 pl-1">
                      {group.sessions.map((session) => (
                        <SessionRowItem
                          key={session.id}
                          session={session}
                          active={pathname.startsWith("/chat") && activeSessionId === session.id}
                          isEditing={!manageMode && editingSessionId === session.id}
                          editingTitle={editingTitle}
                          isPinned={pinnedSet.has(session.id)}
                          isStreaming={streamingSessionIds.has(session.id)}
                          manageMode={manageMode}
                          isSelected={selectedSet.has(session.id)}
                          batchBusy={batchBusy}
                          compact
                          onEditingTitleChange={setEditingTitle}
                          onCommitRename={() => void commitRename(session)}
                          onCancelRename={() => setEditingSessionId(null)}
                          onToggleSelected={() => toggleSelected(session.id)}
                          onOpenSession={() => {
                            onNavigate?.();
                            navigate(`/chat?session=${encodeURIComponent(session.id)}`);
                          }}
                          onToggleArchive={() => void handleToggleArchive(session)}
                          onRequestDelete={() => setDeletingSession(session)}
                          onOpenContextMenu={setContextMenu}
                        />
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        ) : (
          displayedSessions.map((session) => (
            <SessionRowItem
              key={session.id}
              session={session}
              active={pathname.startsWith("/chat") && activeSessionId === session.id}
              isEditing={!manageMode && editingSessionId === session.id}
              editingTitle={editingTitle}
              isPinned={pinnedSet.has(session.id)}
              isStreaming={streamingSessionIds.has(session.id)}
              manageMode={manageMode}
              isSelected={selectedSet.has(session.id)}
              batchBusy={batchBusy}
              onEditingTitleChange={setEditingTitle}
              onCommitRename={() => void commitRename(session)}
              onCancelRename={() => setEditingSessionId(null)}
              onToggleSelected={() => toggleSelected(session.id)}
              onOpenSession={() => {
                onNavigate?.();
                navigate(`/chat?session=${encodeURIComponent(session.id)}`);
              }}
              onToggleArchive={() => void handleToggleArchive(session)}
              onRequestDelete={() => setDeletingSession(session)}
              onOpenContextMenu={setContextMenu}
            />
          ))
        )}

        {!groupBySubject && !manageMode && visibleSessions.length > DEFAULT_VISIBLE_COUNT && (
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
                        navigate(`/chat?session=${encodeURIComponent(session.id)}`);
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
