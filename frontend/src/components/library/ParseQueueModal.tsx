import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowUp, ArrowUpToLine, Combine, RefreshCw, RotateCcw, Trash2 } from "lucide-react";
import { api } from "../../api/client";
import type { ParseQueueItem, ParseQueueOut, ParseQueueStatus } from "../../api/types";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { Modal } from "../Modal";
import { Skeleton } from "../Skeleton";
import { useToast } from "../Toast";

const STATUS_META: Record<ParseQueueStatus, { label: string; tone: "neutral" | "positive" | "warning" | "negative" }> = {
  queued: { label: "排队中", tone: "neutral" },
  processing: { label: "解析中", tone: "warning" },
  failed: { label: "解析失败", tone: "negative" },
  ready: { label: "已就绪", tone: "positive" },
};

function formatBytes(bytes: number | null): string {
  if (bytes === null || !Number.isFinite(bytes) || bytes < 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function ParseQueueModal({
  onClose,
  onChanged,
}: {
  onClose: () => void;
  onChanged: () => void | Promise<void>;
}) {
  const toast = useToast();
  const [queue, setQueue] = useState<ParseQueueOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const [mergeTitle, setMergeTitle] = useState("");
  const [mergingOpen, setMergingOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const next = await api.parseQueue();
      setQueue(next);
    } catch (error) {
      if (!silent) toast(error);
    } finally {
      if (!silent) setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    void load();
  }, [load]);

  const hasActive = Boolean(queue?.items.some((item) => item.status === "queued" || item.status === "processing"));

  useEffect(() => {
    if (!hasActive) return;
    const timer = setInterval(() => void load(true), 3000);
    return () => clearInterval(timer);
  }, [hasActive, load]);

  const items = useMemo(() => queue?.items ?? [], [queue]);
  const queuedIds = useMemo(
    () => items.filter((item) => item.status === "queued").map((item) => item.document_id),
    [items],
  );
  const deletableSelected = useMemo(
    () =>
      items
        .filter((item) => selected.has(item.document_id) && item.status !== "processing")
        .map((item) => item.document_id),
    [items, selected],
  );

  function toggle(id: string) {
    setSelected((old) => {
      const next = new Set(old);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function reorder(nextQueuedOrder: string[]) {
    if (busy) return;
    setBusy(true);
    try {
      const updated = await api.reorderParseQueue(nextQueuedOrder);
      setQueue(updated);
      toast("解析顺序已调整", "success");
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }

  function moveToFront(docId: string) {
    const rest = queuedIds.filter((id) => id !== docId);
    void reorder([docId, ...rest]);
  }

  function moveUp(docId: string) {
    const idx = queuedIds.indexOf(docId);
    if (idx <= 0) return;
    const next = [...queuedIds];
    [next[idx - 1], next[idx]] = [next[idx], next[idx - 1]];
    void reorder(next);
  }

  async function handleRetry(item: ParseQueueItem) {
    if (busy) return;
    setBusy(true);
    try {
      await api.reparseBackground(item.document_id);
      toast(`「${item.title}」已重新加入解析队列`, "success");
      await load(true);
      await onChanged();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }

  async function handleBatchDelete() {
    if (!deletableSelected.length || busy) return;
    setBusy(true);
    try {
      const res = await api.batchDeleteParseQueue(deletableSelected);
      toast(`已删除 ${res.deleted_ids.length} 份资料`, "success");
      setSelected(new Set());
      setConfirmDelete(false);
      await load(true);
      await onChanged();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }

  async function handleMerge() {
    const ids = items.filter((item) => selected.has(item.document_id)).map((item) => item.document_id);
    if (ids.length < 2 || busy) return;
    setBusy(true);
    try {
      const created = await api.mergeParseDocuments(ids, mergeTitle.trim() || "合并解析资料");
      toast(`已创建合并任务「${created.title}」`, "success");
      setSelected(new Set());
      setMergeTitle("");
      setMergingOpen(false);
      await load(true);
      await onChanged();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="后台解析队列" onClose={onClose}>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
          <span>
            OCR 并发上限：<strong className="num text-text">{queue?.concurrency ?? 1}</strong> · 同类大文件按队列顺序串行/受控解析，避免内存溢出
          </span>
          <Button variant="secondary" className="!min-h-8 !px-2.5 text-xs" disabled={loading || busy} onClick={() => void load()}>
            <RefreshCw size={13} aria-hidden="true" />刷新
          </Button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 rounded-row border border-line bg-surface/60 px-3 py-2 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={busy || !items.length}
              onClick={() => setSelected(new Set(items.filter((i) => i.status !== "processing").map((i) => i.document_id)))}
              className="font-medium text-accent hover:underline disabled:opacity-40"
            >
              全选可管理项
            </button>
            <button
              type="button"
              disabled={busy || selected.size === 0}
              onClick={() => setSelected(new Set())}
              className="text-muted hover:text-text disabled:opacity-40"
            >
              清空 ({selected.size})
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="secondary"
              className="!min-h-8 !px-2.5 text-xs"
              disabled={busy || selected.size < 2}
              onClick={() => {
                const first = items.find((i) => selected.has(i.document_id));
                setMergeTitle(first ? `${first.title}（合并）` : "合并解析资料");
                setMergingOpen((prev) => !prev);
              }}
            >
              <Combine size={13} aria-hidden="true" />合并解析
            </Button>
            <Button
              variant="secondary"
              className="!min-h-8 !px-2.5 text-xs !text-negative"
              disabled={busy || deletableSelected.length === 0}
              onClick={() => setConfirmDelete(true)}
            >
              <Trash2 size={13} aria-hidden="true" />批量删除 ({deletableSelected.length})
            </Button>
          </div>
        </div>

        {mergingOpen && selected.size >= 2 && (
          <div className="flex flex-wrap items-center gap-2 rounded-row border border-line bg-ground p-3 text-xs">
            <input
              type="text"
              value={mergeTitle}
              onChange={(e) => setMergeTitle(e.target.value)}
              placeholder="输入合并后的资料标题…"
              className="h-8 min-w-[200px] flex-1 text-xs"
            />
            <Button className="!min-h-8 !px-3 text-xs" busy={busy} onClick={() => void handleMerge()}>
              确认合并并入队
            </Button>
          </div>
        )}

        {loading && !queue ? (
          <Skeleton rows={4} />
        ) : items.length === 0 ? (
          <p className="py-6 text-center text-sm text-muted">当前没有解析队列任务。</p>
        ) : (
          <ul className="max-h-[52vh] divide-y divide-line overflow-y-auto rounded-panel border border-line bg-ground">
            {items.map((item) => {
              const meta = STATUS_META[item.status] ?? STATUS_META.ready;
              const sizeText = formatBytes(item.size_bytes);
              const qIdx = queuedIds.indexOf(item.document_id);
              return (
                <li key={item.document_id} className="flex flex-wrap items-start justify-between gap-2 px-3.5 py-2.5">
                  <div className="flex min-w-0 flex-1 items-start gap-2.5">
                    <input
                      type="checkbox"
                      checked={selected.has(item.document_id)}
                      disabled={busy || item.status === "processing"}
                      aria-label={`选择「${item.title}」`}
                      onChange={() => toggle(item.document_id)}
                      className="mt-1 shrink-0"
                    />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        {item.position !== null && (
                          <span className="num rounded bg-surface px-1.5 py-0.5 text-[11px] font-semibold text-muted">
                            #{item.position}
                          </span>
                        )}
                        <span className="min-w-0 truncate text-sm font-medium text-text" title={item.title}>
                          {item.title}
                        </span>
                        <Badge tone={meta.tone}>{meta.label}</Badge>
                        {sizeText && <span className="num text-xs text-muted">{sizeText}</span>}
                      </div>
                      {item.error && (
                        <p className="mt-1 break-words text-xs text-negative">{item.error}</p>
                      )}
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    {item.status === "queued" && qIdx > 0 && (
                      <>
                        <button
                          type="button"
                          title="上移一位"
                          disabled={busy}
                          onClick={() => moveUp(item.document_id)}
                          className="grid h-7 w-7 place-items-center rounded-control text-muted hover:bg-surface hover:text-text disabled:opacity-40"
                        >
                          <ArrowUp size={13} aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          title="优先解析（置顶）"
                          disabled={busy}
                          onClick={() => moveToFront(item.document_id)}
                          className="grid h-7 w-7 place-items-center rounded-control text-muted hover:bg-surface hover:text-accent disabled:opacity-40"
                        >
                          <ArrowUpToLine size={13} aria-hidden="true" />
                        </button>
                      </>
                    )}
                    {item.status === "failed" && (
                      <Button
                        variant="secondary"
                        className="!min-h-7 !px-2 text-xs"
                        disabled={busy}
                        onClick={() => void handleRetry(item)}
                      >
                        <RotateCcw size={12} aria-hidden="true" />入队重解析
                      </Button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {confirmDelete && (
        <ConfirmActionDialog
          title={`删除 ${deletableSelected.length} 份资料`}
          confirmLabel="确认删除"
          danger
          description={`确定删除选中的 ${deletableSelected.length} 份资料？将同时移除队列任务、原文件与索引，此操作无法撤销。`}
          onClose={() => setConfirmDelete(false)}
          onConfirm={handleBatchDelete}
        />
      )}
    </Modal>
  );
}
