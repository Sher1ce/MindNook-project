import { useEffect, useId, useRef, useState } from "react";
import { Download, Ellipsis, FileText, PanelRightClose, PanelRightOpen, Pencil, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";
import type { ChatMessage, ChatSession, Document } from "../../api/types";
import { Button } from "../Button";
import { useToast } from "../Toast";
import type { SubagentTask } from "./SubagentWorkbenchPanel";

interface AgentWorkspaceHeaderProps {
  current: ChatSession | null;
  messages: ChatMessage[];
  documents?: Document[];
  scope?: string[];
  scopeCount: number;
  isStreaming: boolean;
  initError: boolean;
  messageLoading: boolean;
  locked: boolean;
  title: string;
  setTitle: (title: string) => void;
  onInitialize: () => Promise<void>;
  onRename: () => Promise<void>;
  onRequestRemove: (session: ChatSession) => void;
  effectiveRightOpen: boolean;
  onToggleRight: () => void;
  onOpenTraceTab?: () => void;
  continueLearningHref?: string;
  subagentTasks: SubagentTask[];
}

export function AgentWorkspaceHeader({
  current,
  messages,
  documents = [],
  scope = [],
  scopeCount,
  isStreaming,
  initError,
  messageLoading,
  locked,
  title,
  setTitle,
  onInitialize,
  onRename,
  onRequestRemove,
  effectiveRightOpen,
  onToggleRight,
  onOpenTraceTab,
  continueLearningHref,
  subagentTasks,
}: AgentWorkspaceHeaderProps) {
  const toast = useToast();
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [overflowOpen, setOverflowOpen] = useState(false);
  const overflow = useRef<HTMLDivElement>(null);
  const overflowTrigger = useRef<HTMLButtonElement>(null);
  const overflowId = useId();
  const renaming = current !== null && renamingId === current.id;
  const canRename = current !== null && !locked;
  const canSave = canRename && Boolean(title.trim()) && title.trim() !== current.title;
  const sessionTitle = current?.title || "新对话";
  const hasSubagents = subagentTasks.length > 0;

  const boundDocs = scope
    .map((id) => documents.find((d) => d.id === id))
    .filter((d): d is Document => Boolean(d));

  const contextPillText = (() => {
    if (boundDocs.length === 1) {
      const doc = boundDocs[0];
      const meta = doc.total_pages
        ? `${doc.total_pages} 页`
        : doc.subject_name || "";
      return meta ? `${doc.title} · ${meta}` : doc.title;
    }
    if (boundDocs.length > 1) {
      return `${boundDocs[0].title} 等 ${boundDocs.length} 份资料`;
    }
    if (scopeCount > 0) {
      return `已绑定 ${scopeCount} 份资料`;
    }
    return `全部资料 · ${sessionTitle}`;
  })();

  useEffect(() => {
    if (!overflowOpen) return;
    function closeOutside(event: PointerEvent) {
      if (event.target instanceof Node && !overflow.current?.contains(event.target)) setOverflowOpen(false);
    }
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, [overflowOpen]);

  function beginRename() {
    if (!current || locked) return;
    setTitle(current.title);
    setOverflowOpen(false);
    setRenamingId(current.id);
  }

  function closeRename() {
    setRenamingId(null);
    overflowTrigger.current?.focus();
  }

  function exportMarkdown() {
    if (!current) return;
    const md = messages.map((m) => `## ${m.role === "user" ? "我" : "AI"}\n\n${m.content}`).join("\n\n");
    const safeTitle = (current.title || "对话记录").replace(/[\\/:*?"<>|]/g, "_").trim() || "对话记录";
    const filename = `${safeTitle}.md`;
    const pyApi = (window as Window & {
      pywebview?: { api?: { save_markdown?: (name: string, content: string) => Promise<{ saved?: boolean; cancelled?: boolean; path?: string; error?: string }> } };
    }).pywebview?.api;
    if (pyApi?.save_markdown) {
      void pyApi.save_markdown(filename, md).then((res) => {
        if (res?.saved) toast("已导出 Markdown 对话记录。", "success");
        else if (res && !res.cancelled) toast(res.error || "导出 Markdown 失败。");
      }).catch(() => toast("导出 Markdown 失败。"));
      return;
    }
    const url = URL.createObjectURL(new Blob([md], { type: "text/markdown;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast("已开始导出 Markdown 对话记录。", "success");
  }

  return (
    <>
      <header className="relative z-10 flex h-11 shrink-0 items-center justify-between gap-2 border-b border-rule bg-canvas px-3 sm:px-5">
        <h1 className="sr-only">学习工作台</h1>
        <div className="flex min-w-0 items-center gap-2">
          <div
            onDoubleClick={beginRename}
            title={contextPillText}
            className="inline-flex max-w-[260px] items-center gap-1.5 rounded-full border border-line/80 bg-surface px-2.5 py-1 text-[12px] font-medium text-text sm:max-w-[380px]"
          >
            <FileText size={12} className="shrink-0 text-accent" aria-hidden="true" />
            <span className="truncate">{contextPillText}</span>
          </div>

          {continueLearningHref && (
            <Link
              to={continueLearningHref}
              className="hidden shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium text-muted transition-colors hover:bg-surface hover:text-accent lg:inline-flex"
            >
              继续复习 →
            </Link>
          )}

          {initError && (
            <button type="button" onClick={() => void onInitialize()} className="shrink-0 text-xs text-cinnabar underline">
              重试加载
            </button>
          )}

          {current && (
            <div
              ref={overflow}
              className="relative shrink-0"
              onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setOverflowOpen(false); }}
              onKeyDown={(event) => {
                if (!overflowOpen || event.key !== "Escape") return;
                event.stopPropagation();
                setOverflowOpen(false);
                overflowTrigger.current?.focus();
              }}
            >
              <button
                type="button"
                ref={overflowTrigger}
                aria-label="更多会话操作"
                aria-expanded={overflowOpen}
                aria-controls={overflowId}
                className="editorial-press flex h-7 w-7 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
                onClick={() => setOverflowOpen((value) => !value)}
              >
                <Ellipsis size={15} aria-hidden="true" />
              </button>
              <div id={overflowId} hidden={!overflowOpen} className="absolute left-0 top-full z-20 mt-1 w-max min-w-[160px] rounded-control border border-line bg-ground p-1 shadow-float">
                <button
                  type="button"
                  disabled={!canRename}
                  className="editorial-press flex min-h-8 w-full items-center gap-2 rounded-control px-2 text-[13px] text-text hover:bg-surface disabled:opacity-50"
                  onClick={beginRename}
                >
                  <Pencil size={13} aria-hidden="true" /> 重命名会话
                </button>
                {messages.length > 0 && (
                  <button
                    type="button"
                    disabled={locked || messageLoading}
                    className="editorial-press flex min-h-8 w-full items-center gap-2 rounded-control px-2 text-[13px] text-text hover:bg-surface disabled:opacity-50"
                    onClick={() => { setOverflowOpen(false); overflowTrigger.current?.focus(); exportMarkdown(); }}
                  >
                    <Download size={13} aria-hidden="true" /> 导出 Markdown
                  </button>
                )}
                <button
                  type="button"
                  disabled={locked}
                  className="editorial-press flex min-h-8 w-full items-center gap-2 rounded-control px-2 text-[13px] text-cinnabar hover:bg-surface disabled:opacity-50"
                  onClick={() => { setOverflowOpen(false); onRequestRemove(current); }}
                >
                  <Trash2 size={13} aria-hidden="true" /> 删除当前会话
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <span
            role="status"
            className="hidden items-center gap-1.5 text-[12px] font-medium text-accent sm:inline-flex"
          >
            {isStreaming ? (
              <>
                <span aria-hidden="true" className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
                <span>流式输出中 · 切页不中断</span>
              </>
            ) : (
              <span className="text-muted">已就绪</span>
            )}
          </span>

          {hasSubagents && onOpenTraceTab && (
            <button
              type="button"
              onClick={onOpenTraceTab}
              className="editorial-press num inline-flex h-7 items-center gap-1 rounded-control bg-[var(--sidebar-active)] px-2 text-[11px] font-medium text-[var(--sidebar-active-text)] hover:opacity-90"
            >
              轨迹 {subagentTasks.filter((t) => t.status === "done").length}/{subagentTasks.length}
            </button>
          )}
          <button
            type="button"
            aria-label={effectiveRightOpen ? "收起右侧工作台" : "展开右侧工作台"}
            title={effectiveRightOpen ? "收起右侧画布" : "展开右侧画布"}
            aria-expanded={effectiveRightOpen}
            onClick={onToggleRight}
            className={`editorial-press inline-flex h-7 w-7 items-center justify-center rounded-control ${
              effectiveRightOpen ? "bg-[var(--sidebar-active)] text-[var(--sidebar-active-text)]" : "text-muted hover:bg-surface hover:text-text"
            }`}
          >
            {effectiveRightOpen ? <PanelRightClose size={15} /> : <PanelRightOpen size={15} />}
          </button>
        </div>
      </header>

      {renaming && current && (
        <div className="flex shrink-0 items-center gap-2 border-b border-rule bg-surface/40 px-4 py-2">
          <input
            autoFocus
            aria-label="会话标题"
            className="h-8 min-w-0 flex-1 rounded-control border border-control bg-ground px-2.5 text-[13px]"
            value={title}
            disabled={locked}
            onChange={(event) => setTitle(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Escape") closeRename();
              if (event.key === "Enter" && !event.nativeEvent.isComposing && canSave) {
                void onRename();
                closeRename();
              }
            }}
          />
          <Button
            variant="secondary"
            className="!min-h-8 !px-3 !py-1 text-xs"
            disabled={!canSave}
            onClick={() => { void onRename(); closeRename(); }}
          >
            保存
          </Button>
          <Button variant="ghost" className="!min-h-8 !px-2 !py-1 text-xs" onClick={closeRename}>
            取消
          </Button>
        </div>
      )}
    </>
  );
}
