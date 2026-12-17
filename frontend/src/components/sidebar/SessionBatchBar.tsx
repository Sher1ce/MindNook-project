import { Archive, Sparkles, Trash2 } from "lucide-react";

interface SessionBatchBarProps {
  totalCount: number;
  selectedCount: number;
  allSelected: boolean;
  busy: boolean;
  onToggleSelectAll: () => void;
  onBatchArchive: () => void;
  onBatchDelete: () => void;
  onCleanupEmpty: () => void;
}

/** 侧栏会话批量管理操作条：多选全选、批量归档、批量删除、一键清理空会话。 */
export function SessionBatchBar({
  totalCount,
  selectedCount,
  allSelected,
  busy,
  onToggleSelectAll,
  onBatchArchive,
  onBatchDelete,
  onCleanupEmpty,
}: SessionBatchBarProps) {
  return (
    <div
      role="toolbar"
      aria-label="会话批量管理"
      className="mb-1.5 space-y-1.5 rounded-row border border-line bg-ground/90 p-2"
    >
      <div className="flex items-center justify-between gap-2 text-[11px]">
        <label className="flex cursor-pointer items-center gap-1.5 text-muted hover:text-text">
          <input
            type="checkbox"
            checked={allSelected}
            disabled={busy || totalCount === 0}
            onChange={onToggleSelectAll}
            className="h-3.5 w-3.5 shrink-0 accent-accent"
          />
          <span className="tabular-nums">
            {selectedCount > 0 ? `已选 ${selectedCount}` : "全选"}
          </span>
        </label>
        <button
          type="button"
          disabled={busy}
          onClick={onCleanupEmpty}
          title="清理没有消息的空会话"
          className="inline-flex items-center gap-1 rounded-control px-1.5 py-0.5 text-[11px] font-medium text-accent transition-colors hover:bg-accent-soft disabled:opacity-50"
        >
          <Sparkles size={11} aria-hidden="true" />
          <span>清理空会话</span>
        </button>
      </div>
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          disabled={busy || selectedCount === 0}
          onClick={onBatchArchive}
          className="inline-flex h-6 flex-1 items-center justify-center gap-1 rounded-control border border-line bg-surface px-2 text-[11px] font-medium text-text transition-colors hover:border-control disabled:opacity-45"
        >
          <Archive size={11} aria-hidden="true" />
          <span>归档</span>
        </button>
        <button
          type="button"
          disabled={busy || selectedCount === 0}
          onClick={onBatchDelete}
          className="inline-flex h-6 flex-1 items-center justify-center gap-1 rounded-control border border-cinnabar/30 bg-cinnabar-soft px-2 text-[11px] font-medium text-cinnabar transition-opacity hover:opacity-90 disabled:opacity-45"
        >
          <Trash2 size={11} aria-hidden="true" />
          <span>删除</span>
        </button>
      </div>
    </div>
  );
}
