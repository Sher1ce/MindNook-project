import { useEffect, useMemo, useRef, useState } from "react";
import { Ban, Compass, FileText, MoreHorizontal, RotateCcw } from "lucide-react";
import type { ChatMessage, Citation, RetrievalSourceItem, RetrievalSourceStatus } from "../../api/types";

interface RetrievalSourceBarProps {
  message: ChatMessage;
  question?: string;
  excludedIds?: string[];
  disabled?: boolean;
  onOpenSource?: (citation?: Citation) => void;
  onExcludeAndRetry?: (documentId: string | number, question: string) => void;
  onExcludeInSession?: (documentId: string, title: string) => void;
}

const STATUS_META: Record<RetrievalSourceStatus, { label: string; chipClass: string; dotClass: string }> = {
  cited: {
    label: "已引用",
    chipClass: "border-accent/35 bg-accent-soft text-accent",
    dotClass: "bg-accent",
  },
  used: {
    label: "已送入模型",
    chipClass: "border-line bg-surface text-text",
    dotClass: "bg-muted",
  },
  searched: {
    label: "跨库扩展",
    chipClass: "border-amber/35 bg-amber-soft text-amber",
    dotClass: "bg-amber",
  },
};

function buildFallbackItems(citations: Citation[]): RetrievalSourceItem[] {
  const seen = new Set<string>();
  const items: RetrievalSourceItem[] = [];
  for (const c of citations) {
    if (!c.document_id) continue;
    const key = `${c.document_id}:${c.page ?? ""}:${c.chunk_id ?? ""}`;
    if (seen.has(key)) continue;
    seen.add(key);
    items.push({
      id: c.document_id,
      title: c.document_title || "资料",
      page: c.page ?? null,
      chunk_id: c.chunk_id ?? null,
      status: "cited",
      locator: c.locator ?? null,
      quote: c.quote,
    });
  }
  return items;
}

function resolveCitationForItem(item: RetrievalSourceItem, citations: Citation[], fallbackIndex: number): Citation {
  const docId = String(item.id);
  const matched = citations.find(
    (c) =>
      c.document_id === docId &&
      ((item.chunk_id && c.chunk_id === item.chunk_id) ||
        (item.page && c.page === item.page) ||
        !item.chunk_id),
  );
  if (matched) return matched;
  return {
    index: fallbackIndex + 1,
    document_id: docId,
    document_title: item.title,
    locator: item.locator ?? (item.page ? `第 ${item.page} 页` : null),
    quote: item.quote ?? "",
    chunk_id: item.chunk_id ?? null,
    page: item.page ?? null,
  };
}

export function RetrievalSourceBar({
  message,
  question,
  excludedIds = [],
  disabled = false,
  onOpenSource,
  onExcludeAndRetry,
  onExcludeInSession,
}: RetrievalSourceBarProps) {
  const snapshot = message.retrieval_snapshot ?? null;
  const citations = useMemo(() => message.citations ?? [], [message.citations]);
  const [openMenuKey, setOpenMenuKey] = useState<string | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);

  const items = useMemo<RetrievalSourceItem[]>(() => {
    if (snapshot?.items && snapshot.items.length > 0) return snapshot.items;
    return buildFallbackItems(citations);
  }, [snapshot, citations]);

  const excludedSet = useMemo(() => new Set(excludedIds.map(String)), [excludedIds]);

  useEffect(() => {
    if (!openMenuKey) return;
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && !rootRef.current?.contains(event.target)) {
        setOpenMenuKey(null);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpenMenuKey(null);
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [openMenuKey]);

  if (items.length === 0) return null;

  const citedCount = items.filter((i) => i.status === "cited").length;
  const usedCount = items.filter((i) => i.status === "used").length;
  const searchedCount = items.filter((i) => i.status === "searched").length;
  const canRetry = Boolean(question?.trim() && onExcludeAndRetry);
  const canExclude = Boolean(onExcludeInSession);

  return (
    <section
      ref={rootRef}
      aria-label="动态检索来源"
      className="mt-2.5 rounded-[10px] border border-[var(--source-border)] bg-[var(--trace-bg)]/85 px-3 py-2 text-[12px]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2 text-[11.5px] text-muted">
          <span className="inline-flex items-center gap-1 font-medium text-text">
            <FileText size={12} className="shrink-0 text-accent" aria-hidden="true" />
            检索来源
          </span>
          {snapshot?.rounds ? (
            <span className="num text-[11px] text-muted">{snapshot.rounds} 轮</span>
          ) : null}
          <span className="flex flex-wrap items-center gap-2 text-[11px]">
            {citedCount > 0 && (
              <span className="inline-flex items-center gap-1 text-accent">
                <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />
                已引用 {citedCount}
              </span>
            )}
            {usedCount > 0 && (
              <span className="inline-flex items-center gap-1 text-muted">
                <span className="h-1.5 w-1.5 rounded-full bg-muted" aria-hidden="true" />
                已送入模型 {usedCount}
              </span>
            )}
            {searchedCount > 0 && (
              <span className="inline-flex items-center gap-1 text-amber">
                <span className="h-1.5 w-1.5 rounded-full bg-amber" aria-hidden="true" />
                {snapshot?.expanded ? "跨库扩展" : "候选"} {searchedCount}
              </span>
            )}
          </span>
        </div>

        {snapshot?.expanded && (
          <span
            title={snapshot.reason || "已自动扩展检索范围以补充上下文"}
            className="inline-flex max-w-full items-center gap-1 rounded-full border border-amber/35 bg-amber-soft px-2 py-0.5 text-[11px] font-medium text-amber"
          >
            <Compass size={11} className="shrink-0" aria-hidden="true" />
            <span className="truncate">
              跨库扩展{snapshot.reason ? ` · ${snapshot.reason}` : ""}
            </span>
          </span>
        )}
      </div>

      <div className="mt-2 flex flex-wrap gap-1.5">
        {items.map((item, idx) => {
          const itemKey = `${item.id}:${item.chunk_id ?? ""}:${item.page ?? ""}:${idx}`;
          const meta = STATUS_META[item.status] ?? STATUS_META.used;
          const statusLabel = item.status === "searched" && !snapshot?.expanded ? "检索候选" : meta.label;
          const isExcluded = excludedSet.has(String(item.id));
          const menuOpen = openMenuKey === itemKey;
          const citation = resolveCitationForItem(item, citations, idx);

          return (
            <div key={itemKey} className="relative inline-flex max-w-full items-center">
              <div
                className={`inline-flex max-w-full items-center rounded-control border transition-colors ${meta.chipClass} ${
                  isExcluded ? "opacity-60 line-through" : ""
                }`}
              >
                <button
                  type="button"
                  onClick={() => onOpenSource?.(citation)}
                  title={`${statusLabel} · ${item.title}${item.page ? `（第 ${item.page} 页）` : ""}`}
                  className="inline-flex max-w-[230px] items-center gap-1.5 px-2 py-1 text-left text-[12px] leading-snug hover:opacity-85"
                >
                  <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${meta.dotClass}`} aria-hidden="true" />
                  <span className="truncate font-medium">{item.title}</span>
                  {item.page ? (
                    <span className="num shrink-0 text-[10.5px] opacity-75">P.{item.page}</span>
                  ) : null}
                </button>

                {(canRetry || canExclude) && (
                  <button
                    type="button"
                    disabled={disabled}
                    aria-label={`操作来源：${item.title}`}
                    aria-expanded={menuOpen}
                    onClick={() => setOpenMenuKey((prev) => (prev === itemKey ? null : itemKey))}
                    className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-r-control border-l border-current/15 opacity-70 transition-opacity hover:opacity-100 disabled:opacity-40"
                  >
                    <MoreHorizontal size={12} aria-hidden="true" />
                  </button>
                )}
              </div>

              {menuOpen && (
                <div
                  role="menu"
                  aria-label={`来源操作：${item.title}`}
                  className="animate-popover-down absolute left-0 top-full z-30 mt-1 w-48 rounded-control border border-line bg-ground p-1 text-[12px] text-text shadow-float"
                >
                  <div className="border-b border-rule px-2 py-1 text-[10.5px] text-muted">
                    {statusLabel}
                    {item.source_type ? ` · ${item.source_type.toUpperCase()}` : ""}
                  </div>
                  {canRetry && (
                    <button
                      type="button"
                      role="menuitem"
                      disabled={disabled}
                      onClick={() => {
                        setOpenMenuKey(null);
                        onExcludeAndRetry?.(item.id, question!);
                      }}
                      className="mt-0.5 flex w-full items-center gap-2 rounded-[6px] px-2 py-1.5 text-left text-text transition-colors hover:bg-surface disabled:opacity-50"
                    >
                      <RotateCcw size={12} className="shrink-0 text-accent" aria-hidden="true" />
                      <span>本轮剔除并重答</span>
                    </button>
                  )}
                  {canExclude && (
                    <button
                      type="button"
                      role="menuitem"
                      disabled={disabled || isExcluded}
                      onClick={() => {
                        setOpenMenuKey(null);
                        onExcludeInSession?.(String(item.id), item.title);
                      }}
                      className="flex w-full items-center gap-2 rounded-[6px] px-2 py-1.5 text-left text-text transition-colors hover:bg-surface hover:text-negative disabled:opacity-50"
                    >
                      <Ban size={12} className="shrink-0 text-muted" aria-hidden="true" />
                      <span>{isExcluded ? "已在本会话排除" : "本会话排除"}</span>
                    </button>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
