import { Archive, MoreHorizontal, Pin, Trash2 } from "lucide-react";
import type { ChatSession } from "../../api/types";
import type { SessionMenuState } from "./SessionContextMenu";

interface SessionRowItemProps {
  session: ChatSession;
  active: boolean;
  isEditing: boolean;
  editingTitle: string;
  isPinned: boolean;
  isStreaming: boolean;
  manageMode: boolean;
  isSelected: boolean;
  batchBusy: boolean;
  compact?: boolean;
  onEditingTitleChange: (value: string) => void;
  onCommitRename: () => void;
  onCancelRename: () => void;
  onToggleSelected: () => void;
  onOpenSession: () => void;
  onToggleArchive: () => void;
  onRequestDelete: () => void;
  onOpenContextMenu: (menu: SessionMenuState) => void;
}

/** 单条历史会话行（支持普通跳转、批量勾选、行内重命名、快捷归档/删除与右键菜单）。 */
export function SessionRowItem({
  session,
  active,
  isEditing,
  editingTitle,
  isPinned,
  isStreaming,
  manageMode,
  isSelected,
  batchBusy,
  compact = false,
  onEditingTitleChange,
  onCommitRename,
  onCancelRename,
  onToggleSelected,
  onOpenSession,
  onToggleArchive,
  onRequestDelete,
  onOpenContextMenu,
}: SessionRowItemProps) {
  return (
    <div
      data-selected={active || undefined}
      onContextMenu={(e) => {
        if (manageMode) return;
        e.preventDefault();
        onOpenContextMenu({ session, x: e.clientX, y: e.clientY });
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
          onChange={(e) => onEditingTitleChange(e.target.value)}
          onBlur={onCommitRename}
          onKeyDown={(e) => {
            if (e.key === "Enter") onCommitRename();
            else if (e.key === "Escape") onCancelRename();
          }}
          className="mx-1.5 my-0.5 h-6 min-w-0 flex-1 rounded border border-accent bg-ground px-2 text-[12px] text-text focus:outline-none"
        />
      ) : manageMode ? (
        <label className="flex h-7 min-w-0 flex-1 cursor-pointer items-center gap-2 px-2 text-[13px] text-inherit">
          <input
            type="checkbox"
            checked={isSelected}
            disabled={batchBusy}
            onChange={onToggleSelected}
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
            onClick={onOpenSession}
            title={session.title}
            className={`flex h-7 min-w-0 flex-1 items-center gap-2 text-left text-[13px] text-inherit ${
              compact ? "px-2" : "px-2.5"
            }`}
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
              onClick={onToggleArchive}
              className="flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted transition-colors hover:text-text"
            >
              <Archive size={11} />
            </button>
            <button
              type="button"
              aria-label={`删除会话 ${session.title}`}
              title="删除会话"
              onClick={onRequestDelete}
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
                onOpenContextMenu({ session, x: rect.left, y: rect.bottom + 4 });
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
}
