import { RefreshCw, FolderInput, Trash2, X } from "lucide-react";
import { useState } from "react";
import { Button } from "../Button";
import { ConfirmActionDialog } from "../ConfirmActionDialog";

/**
 * 多选批量操作条：选中即出现，随时可清空。
 * 删除是危险操作，二次确认里会写明份数与不可撤销。
 */
export function BulkActionBar({
  count, busy, onReparse, onReindex, onMove, onDelete, onClear,
}: {
  count: number;
  busy: boolean;
  onReparse: () => void;
  onReindex: () => void;
  onMove: () => void;
  onDelete: () => Promise<void>;
  onClear: () => void;
}) {
  const [confirming, setConfirming] = useState(false);
  if (!count) return null;
  return (
    <>
      <div
        role="region"
        aria-label="批量操作"
        className="sticky bottom-3 z-20 mb-4 flex min-w-0 flex-wrap items-center gap-2 rounded-panel border border-line bg-ground px-4 py-3 shadow-float"
      >
        <span className="num shrink-0 text-[13px] font-medium text-text">已选 {count} 份</span>
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
          <Button variant="secondary" disabled={busy} onClick={onReparse}><RefreshCw size={14} aria-hidden="true" />重解析</Button>
          <Button variant="secondary" disabled={busy} onClick={onReindex}><RefreshCw size={14} aria-hidden="true" />重建索引</Button>
          <Button variant="secondary" disabled={busy} onClick={onMove}><FolderInput size={14} aria-hidden="true" />移动分类</Button>
          <Button variant="secondary" disabled={busy} className="!text-negative" onClick={() => setConfirming(true)}><Trash2 size={14} aria-hidden="true" />删除</Button>
        </div>
        <button
          type="button"
          onClick={onClear}
          className="inline-flex min-h-9 shrink-0 items-center gap-1 rounded-control px-2 text-[13px] text-muted hover:bg-surface"
        >
          <X size={14} aria-hidden="true" />取消选择
        </button>
      </div>
      {confirming && (
        <ConfirmActionDialog
          title="批量删除资料"
          confirmLabel={`删除 ${count} 份`}
          description={<>确定删除选中的 {count} 份资料？资料及其索引会被移除，此操作无法撤销。可先「移动到分类」备份归属。</>}
          onClose={() => setConfirming(false)}
          onConfirm={async () => {
            await onDelete();
            setConfirming(false);
          }}
        />
      )}
    </>
  );
}
