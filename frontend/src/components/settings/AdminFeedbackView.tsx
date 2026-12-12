import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronRight, RefreshCw } from "lucide-react";
import { api } from "../../api/client";
import type { FeedbackItem, FeedbackStatus } from "../../api/types";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { EmptyState } from "../EmptyState";
import { Skeleton } from "../Skeleton";
import { useToast } from "../Toast";
import { errorMessage, isForbiddenError, useLatestRequest } from "./useAdminGuard";

interface AdminFeedbackViewProps {
  onForbidden: () => void;
}

const IMAGE_PATH_RE = /^\/api\/feedback\/images\/[\w.-]+\/[\da-f]{32}\.(?:jpg|png|webp|bmp)$/;

export function AdminFeedbackView({ onForbidden }: AdminFeedbackViewProps) {
  const toast = useToast();
  const [items, setItems] = useState<FeedbackItem[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState<"all" | FeedbackStatus>("all");
  const [expandedIds, setExpandedIds] = useState<Set<string>>(() => new Set());
  const [pendingIds, setPendingIds] = useState<Set<string>>(() => new Set());
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({});
  const locksRef = useRef(new Set<string>());

  const { nextSeq, isCurrent } = useLatestRequest();
  const onForbiddenRef = useRef(onForbidden);
  onForbiddenRef.current = onForbidden;

  const handleForbidden = useCallback(() => {
    setItems(null);
    onForbiddenRef.current();
  }, []);

  const load = useCallback(async () => {
    const seq = nextSeq();
    setLoading(true);
    setError("");
    try {
      const data = await api.listFeedback();
      if (!isCurrent(seq)) return;
      setItems(data);
    } catch (cause) {
      if (!isCurrent(seq)) return;
      if (isForbiddenError(cause)) {
        handleForbidden();
        return;
      }
      setError(errorMessage(cause, "用户反馈加载失败，请重试。"));
    } finally {
      if (isCurrent(seq)) setLoading(false);
    }
  }, [handleForbidden, isCurrent, nextSeq]);

  useEffect(() => {
    void load();
  }, [load]);

  async function toggleStatus(item: FeedbackItem) {
    if (locksRef.current.has(item.id)) return;
    locksRef.current.add(item.id);
    setPendingIds((prev) => new Set(prev).add(item.id));
    setRowErrors((prev) => {
      if (!(item.id in prev)) return prev;
      const next = { ...prev };
      delete next[item.id];
      return next;
    });
    const seq = nextSeq();
    const nextStatus: FeedbackStatus = item.status === "open" ? "resolved" : "open";
    try {
      const updated = await api.updateFeedbackStatus(item.id, nextStatus);
      if (!isCurrent(seq)) return;
      setItems((prev) => (prev ? prev.map((row) => (row.id === updated.id ? updated : row)) : prev));
      toast(updated.status === "resolved" ? "反馈已标记为已解决" : "反馈已重新打开", "success");
    } catch (cause) {
      if (!isCurrent(seq)) return;
      if (isForbiddenError(cause)) {
        handleForbidden();
        return;
      }
      const message = errorMessage(cause, "更新反馈状态失败，请重试。");
      setRowErrors((prev) => ({ ...prev, [item.id]: message }));
      toast(message, "error");
    } finally {
      locksRef.current.delete(item.id);
      setPendingIds((prev) => {
        const next = new Set(prev);
        next.delete(item.id);
        return next;
      });
    }
  }

  function toggleExpand(id: string) {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  const counts = useMemo(() => {
    const list = items ?? [];
    const open = list.filter((row) => row.status === "open").length;
    return { all: list.length, open, resolved: list.length - open };
  }, [items]);

  const filtered = useMemo(() => {
    if (!items) return [];
    if (filter === "all") return items;
    return items.filter((row) => row.status === filter);
  }, [items, filter]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
        <div className="min-w-0">
          <h2 className="text-base font-semibold text-text">用户反馈</h2>
          <p className="mt-1 text-xs text-muted">先浏览摘要，展开一条查看全文、来源页面与截图后处理。</p>
        </div>
        <Button
          variant="secondary"
          busy={loading}
          disabled={pendingIds.size > 0}
          className="min-h-11 sm:min-h-9"
          onClick={() => void load()}
        >
          <RefreshCw size={14} aria-hidden="true" />
          刷新
        </Button>
      </div>

      {items && items.length > 0 && (
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="按状态筛选反馈">
          {[
            { id: "all" as const, label: `全部 (${counts.all})` },
            { id: "open" as const, label: `待处理 (${counts.open})` },
            { id: "resolved" as const, label: `已解决 (${counts.resolved})` },
          ].map((option) => (
            <button
              key={option.id}
              type="button"
              aria-pressed={filter === option.id}
              onClick={() => setFilter(option.id)}
              className="filter-pill min-h-11 rounded-control border border-line bg-ground px-3 py-1.5 text-xs text-muted transition-colors hover:border-control hover:text-text sm:min-h-8"
            >
              {option.label}
            </button>
          ))}
        </div>
      )}

      {items && error && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-row border border-negative/40 bg-surface px-3.5 py-2.5 text-sm text-negative">
          <span>刷新失败，当前保留上次读取结果：{error}</span>
          <Button variant="secondary" className="min-h-11 sm:min-h-8" onClick={() => void load()}>
            重试
          </Button>
        </div>
      )}

      {loading && !items ? (
        <Skeleton variant="rows" rows={3} />
      ) : !items ? (
        <EmptyState
          title="用户反馈加载失败"
          description={error || "请检查服务状态后重试。"}
          action={<Button onClick={() => void load()}>重试</Button>}
        />
      ) : items.length === 0 ? (
        <EmptyState title="还没有用户反馈" description="成员提交的问题或建议会显示在这里。" />
      ) : filtered.length === 0 ? (
        <EmptyState
          title="没有匹配状态的反馈"
          description="当前筛选条件下暂无记录。"
          action={
            <Button variant="secondary" onClick={() => setFilter("all")}>
              查看全部反馈
            </Button>
          }
        />
      ) : (
        <ul className="divide-y divide-line rounded-row border border-line">
          {filtered.map((item) => {
            const expanded = expandedIds.has(item.id);
            const rowBusy = pendingIds.has(item.id);
            const safeImages = item.images.filter((src) => IMAGE_PATH_RE.test(src));
            const detailId = `feedback-detail-${item.id}`;
            return (
              <li key={item.id} className="[overflow-wrap:anywhere]">
                <button
                  type="button"
                  aria-expanded={expanded}
                  aria-controls={detailId}
                  onClick={() => toggleExpand(item.id)}
                  className="flex min-h-11 w-full flex-wrap items-center justify-between gap-2 px-4 py-3 text-left transition-colors hover:bg-surface/60"
                >
                  <span className="flex min-w-0 flex-1 items-center gap-2">
                    {expanded ? <ChevronDown size={15} className="shrink-0 text-muted" aria-hidden="true" /> : <ChevronRight size={15} className="shrink-0 text-muted" aria-hidden="true" />}
                    <span className="text-sm font-medium text-text">{item.category}</span>
                    <Badge tone={item.status === "open" ? "warning" : "positive"}>
                      {item.status === "open" ? "待处理" : "已解决"}
                    </Badge>
                    <span className="min-w-0 truncate text-xs text-muted">{item.content}</span>
                  </span>
                  <span className="shrink-0 text-xs text-muted">
                    {item.username} · {new Date(item.created_at).toLocaleDateString("zh-CN")}
                  </span>
                </button>

                {expanded && (
                  <div id={detailId} className="space-y-3 border-t border-line/70 bg-surface/40 px-4 py-3.5 text-sm">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="text-xs text-muted">
                        提交人：{item.username} ·{" "}
                        <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString("zh-CN")}</time>
                        {item.page_path ? ` · 页面 ${item.page_path}` : ""}
                      </p>
                      <Button
                        variant="secondary"
                        busy={rowBusy}
                        className="min-h-11 px-3 text-xs sm:min-h-8"
                        onClick={() => void toggleStatus(item)}
                      >
                        {item.status === "open" ? "标记已解决" : "重新打开"}
                      </Button>
                    </div>
                    <p className="whitespace-pre-wrap text-sm text-text">{item.content}</p>
                    {safeImages.length > 0 && (
                      <div className="flex flex-wrap gap-2">
                        {safeImages.map((src, index) => (
                          <a
                            key={src}
                            href={src}
                            target="_blank"
                            rel="noopener noreferrer"
                            aria-label={`打开反馈图片 ${index + 1}`}
                            className="inline-block rounded-control border border-line"
                          >
                            <img
                              src={src}
                              alt={`反馈图片 ${index + 1}`}
                              loading="lazy"
                              className="h-16 w-16 rounded-control object-cover"
                            />
                          </a>
                        ))}
                      </div>
                    )}
                    {rowErrors[item.id] && (
                      <p role="alert" className="text-xs text-negative">
                        {rowErrors[item.id]}
                      </p>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
