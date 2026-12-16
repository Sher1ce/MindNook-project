import { useEffect, useState, type ReactNode, type RefObject } from "react";
import { motion, useReducedMotion } from "motion/react";
import { ArrowRight, RefreshCw, ScanText, X } from "lucide-react";
import { api } from "../../api/client";
import type { ChatMessage, Citation, Document } from "../../api/types";
import { useToast } from "../Toast";
import { AgentSourceContent } from "./AgentSourcePane";
import { MindNookCanvasPanel } from "./MindNookCanvasPanel";
import { SubagentWorkbenchPanel, type SubagentTask } from "./SubagentWorkbenchPanel";
import { uiSpring } from "./motion";

export type RightCanvasTab = "overview" | "sources" | "trace";

interface AgentRightPaneProps {
  activeTab: RightCanvasTab;
  onTabChange: (tab: RightCanvasTab) => void;
  subagentTasks: SubagentTask[];
  rightSidebar?: ReactNode;
  sessionId?: string;
  messages?: ChatMessage[];
  sourceMessage?: ChatMessage;
  selectedCitation?: Citation;
  boundDocuments?: Document[];
  onImported: (doc: Document) => void;
  onSelectCitation?: (citation: Citation) => void;
  onQuoteCitation?: (citation: Citation) => void;
  closeRef?: RefObject<HTMLButtonElement>;
  isWideDesktop: boolean;
  onClose: () => void;
}

function findOcrPendingDoc(docs: Document[]): Document | null {
  return (
    docs.find(
      (doc) =>
        doc.ocr_status === "ocr_pending" ||
        (doc.pending_pages && doc.pending_pages.length > 0) ||
        ((doc.total_pages ?? 0) > 0 && (doc.indexed_pages ?? 0) < (doc.total_pages ?? 0)),
    ) ?? null
  );
}

/**
 * 统一右侧单 Canvas 槽位：
 * 将「溯源原文」「概览 · Artifact」「执行轨迹」收编进同一 Segmented Control 面板，
 * 背景采用 #F7F5F0（Night #121211）与主画布形成书院三阶纸墨层次。
 */
export function AgentRightPane({
  activeTab,
  onTabChange,
  subagentTasks,
  rightSidebar,
  sessionId,
  messages,
  sourceMessage,
  selectedCitation,
  boundDocuments = [],
  onImported,
  onSelectCitation,
  onQuoteCitation,
  closeRef,
  isWideDesktop,
  onClose,
}: AgentRightPaneProps) {
  const reduceMotion = useReducedMotion();
  const toast = useToast();
  const [retryingOcrId, setRetryingOcrId] = useState<string | null>(null);
  const [overviewSubView, setOverviewSubView] = useState<"canvas" | "summary">(() => (rightSidebar ? "summary" : "canvas"));
  const hasSources = Boolean(sourceMessage);
  const hasTrace = subagentTasks.length > 0;
  const ocrPendingDoc = findOcrPendingDoc(boundDocuments);

  const tabs: Array<{ id: RightCanvasTab; label: string; badge?: string }> = [
    {
      id: "sources",
      label: "溯源原文",
      badge: sourceMessage?.citations?.length ? String(sourceMessage.citations.length) : undefined,
    },
    {
      id: "overview",
      label: "概览 · Artifact",
    },
    {
      id: "trace",
      label: "执行轨迹",
      badge: hasTrace ? `${subagentTasks.filter((t) => t.status === "done").length}/${subagentTasks.length}` : undefined,
    },
  ];

  const resolvedTab: RightCanvasTab = tabs.some((t) => t.id === activeTab) ? activeTab : "sources";

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  async function handleRetryOcr(doc: Document) {
    if (retryingOcrId) return;
    setRetryingOcrId(doc.id);
    try {
      const pages = doc.pending_pages && doc.pending_pages.length > 0 ? doc.pending_pages : undefined;
      const updated = await api.retryDocumentOcr(doc.id, pages);
      onImported(updated);
      toast(`已提交「${doc.title}」优先补扫任务`, "success");
    } catch (cause) {
      toast(cause);
    } finally {
      setRetryingOcrId(null);
    }
  }

  const totalPages = ocrPendingDoc?.total_pages ?? 0;
  const indexedPages = ocrPendingDoc?.indexed_pages ?? 0;
  const pendingCount = ocrPendingDoc?.pending_pages?.length ?? Math.max(0, totalPages - indexedPages);
  const ocrPercent = totalPages > 0 ? Math.min(100, Math.round((indexedPages / totalPages) * 100)) : 0;

  const body = (
    <div className="flex h-full min-w-0 flex-col bg-right-pane">
      <header className="flex h-11 shrink-0 items-center justify-between gap-2 border-b border-rule px-3">
        <div
          role="tablist"
          aria-label="右侧工作台视图"
          className="grid min-w-0 flex-1 grid-cols-3 gap-0.5 rounded-[8px] bg-[var(--segment-track)] p-0.5"
        >
          {tabs.map(({ id, label, badge }) => {
            const selected = resolvedTab === id;
            return (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={selected}
                onClick={() => onTabChange(id)}
                className="segmented-tab inline-flex h-7 min-w-0 items-center justify-center gap-1 rounded-[6px] px-1.5 text-[11px] font-medium transition-colors"
              >
                <span className="truncate">{label}</span>
                {badge && (
                  <span className={`num shrink-0 rounded px-1 text-[10px] leading-none ${
                    selected ? "bg-[var(--sidebar-active)] text-[var(--sidebar-active-text)]" : "text-muted"
                  }`}>
                    {badge}
                  </span>
                )}
              </button>
            );
          })}
        </div>
        <button
          ref={closeRef}
          type="button"
          aria-label="关闭右侧面板"
          onClick={onClose}
          className="editorial-press flex h-7 w-7 shrink-0 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
        >
          <X size={14} aria-hidden="true" />
        </button>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-3.5 pb-4 pt-3">
        {resolvedTab === "sources" && (
          <AgentSourceContent
            sourceMessage={hasSources ? sourceMessage : undefined}
            selectedCitation={selectedCitation}
            onImported={onImported}
            onSelectCitation={onSelectCitation}
            onQuoteCitation={onQuoteCitation}
          />
        )}
        {resolvedTab === "overview" && (
          rightSidebar ? (
            <div className="space-y-3">
              <div role="tablist" aria-label="概览与协作画板切换" className="grid grid-cols-2 gap-0.5 rounded-[7px] bg-[var(--segment-track)] p-0.5">
                <button
                  type="button"
                  role="tab"
                  aria-selected={overviewSubView === "canvas"}
                  onClick={() => setOverviewSubView("canvas")}
                  className="segmented-tab inline-flex h-6 items-center justify-center rounded-[5px] text-[11px] font-medium"
                >
                  协作画板
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={overviewSubView === "summary"}
                  onClick={() => setOverviewSubView("summary")}
                  className="segmented-tab inline-flex h-6 items-center justify-center rounded-[5px] text-[11px] font-medium"
                >
                  学习概览
                </button>
              </div>
              {overviewSubView === "canvas" ? (
                <MindNookCanvasPanel sessionId={sessionId} messages={messages} />
              ) : (
                rightSidebar
              )}
            </div>
          ) : (
            <MindNookCanvasPanel sessionId={sessionId} messages={messages} />
          )
        )}
        {resolvedTab === "trace" && (
          hasTrace ? (
            <SubagentWorkbenchPanel tasks={subagentTasks} />
          ) : (
            <div className="rounded-[10px] border border-[var(--source-border)] bg-canvas px-4 py-8 text-center text-xs leading-relaxed text-muted">
              当前对话暂无多智能体协作轨迹；触发复杂检索、公式核验或图解任务时将在此实时展示。
            </div>
          )
        )}
      </div>

      {ocrPendingDoc && (
        <div className="shrink-0 border-t border-rule px-3.5 py-2.5">
          <div className="rounded-[10px] border border-[var(--source-border)] bg-canvas p-3 shadow-card">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-[12px] font-semibold text-text">
                <ScanText size={13} className="shrink-0 text-accent" aria-hidden="true" />
                扫描件 OCR 进度
              </span>
              <span className="num text-[11px] font-medium text-accent">
                {totalPages > 0 ? `${indexedPages}/${totalPages} 页` : `待补扫 ${pendingCount} 页`}
              </span>
            </div>
            <p className="mt-1 truncate text-[11px] text-muted" title={ocrPendingDoc.title}>
              {ocrPendingDoc.title}
              {pendingCount > 0 ? ` · 尚有 ${pendingCount} 页待识别` : ""}
            </p>
            {totalPages > 0 && (
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[var(--segment-track)]">
                <div
                  className="h-full rounded-full bg-accent transition-[width] duration-300"
                  style={{ width: `${ocrPercent}%` }}
                />
              </div>
            )}
            <div className="mt-2.5 flex justify-end">
              <button
                type="button"
                disabled={retryingOcrId === ocrPendingDoc.id}
                onClick={() => void handleRetryOcr(ocrPendingDoc)}
                className="editorial-press inline-flex items-center gap-1 rounded-control bg-[var(--sidebar-active)] px-2.5 py-1 text-[11px] font-semibold text-[var(--sidebar-active-text)] transition-opacity hover:opacity-85 disabled:opacity-50"
              >
                {retryingOcrId === ocrPendingDoc.id ? (
                  <>
                    <RefreshCw size={11} className="animate-spin" aria-hidden="true" />
                    正在提交…
                  </>
                ) : (
                  <>
                    优先补扫
                    <ArrowRight size={11} aria-hidden="true" />
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );

  if (isWideDesktop) {
    return (
      <motion.aside
        key="canvas-desktop"
        aria-label="右侧工作台画布"
        initial={{ opacity: 0, x: reduceMotion ? 0 : 12 }}
        animate={{ opacity: 1, x: 0 }}
        exit={{ opacity: 0, x: reduceMotion ? 0 : 12, pointerEvents: "none" }}
        transition={uiSpring}
        className="h-full w-[340px] shrink-0 overflow-hidden border-l border-line bg-right-pane xl:w-[360px]"
      >
        {body}
      </motion.aside>
    );
  }

  return (
    <div className="absolute inset-0 z-30 flex justify-end" role="presentation">
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: 0.16, ease: "easeOut" }}
        className="absolute inset-0 bg-text/20 backdrop-blur-[1px]"
        onClick={onClose}
        aria-hidden="true"
      />
      <motion.aside
        key="canvas-overlay"
        aria-label="右侧工作台画布"
        role="dialog"
        aria-modal="true"
        initial={{ opacity: 0, x: reduceMotion ? 0 : 28 }}
        animate={{ opacity: 1, x: 0 }}
        exit={{ opacity: 0, x: reduceMotion ? 0 : 20, pointerEvents: "none" }}
        transition={{ duration: 0.24, ease: [0.32, 0.72, 0, 1] }}
        className="relative z-10 h-full w-full max-w-[380px] overflow-hidden border-l border-line bg-right-pane shadow-float"
      >
        {body}
      </motion.aside>
    </div>
  );
}
