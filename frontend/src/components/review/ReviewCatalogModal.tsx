import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type { ReviewHistory, ReviewItem } from "../../api/types";
import { Button } from "../Button";
import { MistakeStateBoard } from "../MistakeStateBoard";
import { Modal } from "../Modal";
import { Skeleton } from "../Skeleton";
import { useToast, useToastHost } from "../Toast";

/**
 * 全部错题与三态弹框：
 * 将三态面板与全量错题历史按需收进模态框，避免首屏将做题区推到视口下方。
 */
export function ReviewCatalogModal({
  subjectId,
  totalCount,
  mistakeRevision,
  onClose,
}: {
  subjectId?: string;
  totalCount: number;
  mistakeRevision: number;
  onClose: () => void;
}) {
  const toast = useToast();
  const setToastHost = useToastHost();
  const toastHostRef = useRef<HTMLDivElement>(null);
  const requestVersion = useRef(0);

  const [catalog, setCatalog] = useState<ReviewItem[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [historyItem, setHistoryItem] = useState<string | null>(null);
  const [history, setHistory] = useState<ReviewHistory[]>([]);
  const [historyBusy, setHistoryBusy] = useState(false);

  useEffect(() => {
    const host = toastHostRef.current;
    if (!host) return;
    setToastHost(host);
    return () => setToastHost(null);
  }, [setToastHost]);

  const loadCatalog = useCallback(async () => {
    const version = ++requestVersion.current;
    setLoading(true);
    setError("");
    try {
      const rows = await api.reviewItems(false, 500, undefined, subjectId, true);
      if (version === requestVersion.current) setCatalog(rows);
    } catch (cause) {
      if (version === requestVersion.current) {
        setError(cause instanceof Error ? cause.message : "全部错题加载失败");
      }
    } finally {
      if (version === requestVersion.current) setLoading(false);
    }
  }, [subjectId]);

  useEffect(() => {
    void loadCatalog();
    return () => { requestVersion.current += 1; };
  }, [loadCatalog, mistakeRevision]);

  async function toggleHistory(id: string) {
    if (historyItem === id) {
      setHistoryItem(null);
      return;
    }
    setHistoryBusy(true);
    try {
      setHistory(await api.reviewHistory(id));
      setHistoryItem(id);
    } catch (cause) {
      toast(cause);
    } finally {
      setHistoryBusy(false);
    }
  }

  return (
    <Modal title={`全部错题与三态（${totalCount}）`} onClose={onClose}>
      <div ref={toastHostRef} />
      <div className="space-y-6">
        <MistakeStateBoard refreshToken={mistakeRevision} />

        <section aria-label="错题历史列表" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-base font-semibold text-text">全部错题与历史</h3>
            <Button variant="ghost" disabled={loading} onClick={() => void loadCatalog()}>
              刷新列表
            </Button>
          </div>

          {loading ? (
            <Skeleton rows={3} rowClassName="h-16" label="正在加载全部错题" />
          ) : error ? (
            <div role="alert" className="flex flex-wrap items-center gap-3 rounded-row border border-line bg-surface p-4">
              <p className="text-sm text-negative">{error}</p>
              <Button variant="secondary" onClick={() => void loadCatalog()}>重试</Button>
            </div>
          ) : !catalog?.length ? (
            <p className="text-sm text-muted">当前学科还没有错题。</p>
          ) : (
            <ul className="divide-y divide-line rounded-row border border-line">
              {catalog.map((entry) => (
                <li key={entry.id} className="space-y-2.5 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <p className="min-w-0 flex-1 break-words text-sm font-medium text-text">{entry.stem}</p>
                    {entry.status === "mastered" && (
                      <span className="rounded bg-surface px-2 py-1 text-xs text-positive">已掌握</span>
                    )}
                    <Button
                      variant="secondary"
                      disabled={historyBusy}
                      onClick={() => void toggleHistory(entry.id)}
                    >
                      {historyItem === entry.id ? "收起历史" : "查看历史"}
                    </Button>
                  </div>
                  <p className="num text-xs text-muted">
                    {entry.subject_name ?? "未分类"} · 连续正确 {entry.consecutive_correct} 次 · 下次 {new Date(entry.due_at).toLocaleString("zh-CN")}
                  </p>
                  {historyItem === entry.id && (
                    <div aria-live="polite" className="rounded-row bg-surface p-3">
                      {!history.length ? (
                        <p className="text-xs text-muted">暂无复习历史</p>
                      ) : (
                        <ul className="space-y-1.5 text-xs text-muted">
                          {history.map((record) => (
                            <li key={record.id} className="break-words">
                              {new Date(record.created_at).toLocaleString("zh-CN")} · {record.correct ? "答对" : "答错"}
                              {record.quality !== null ? ` · 自评${record.quality >= 3 ? "会了" : "不会"}` : ""}
                              {" · "}回答 {record.answer || "（未作答）"} · 下次 {new Date(record.due_at).toLocaleString("zh-CN")}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </Modal>
  );
}
