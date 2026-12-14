import { useEffect, useId, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { ChevronDown, Download, Ellipsis, PanelRightClose, PanelRightOpen, Pencil, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";
import type { ChatMessage, ChatSession } from "../../api/types";
import { formatRelativeTime } from "../../utils/formatRelativeTime";
import { Button } from "../Button";
import { Skeleton } from "../Skeleton";
import { useToast } from "../Toast";
import type { SubagentTask } from "./SubagentWorkbenchPanel";
import { uiSpring } from "./motion";

interface AgentWorkspaceHeaderProps {
  current: ChatSession | null;
  sessions: ChatSession[];
  activeSessionIds: string[];
  messages: ChatMessage[];
  loading: boolean;
  initError: boolean;
  messageLoading: boolean;
  locked: boolean;
  sessionsOpen: boolean;
  setSessionsOpen: (updater: (v: boolean) => boolean) => void;
  title: string;
  setTitle: (title: string) => void;
  onInitialize: () => Promise<void>;
  onChooseSession: (session: ChatSession) => Promise<void>;
  onRename: () => Promise<void>;
  onRequestRemove: (session: ChatSession) => void;
  hasRightToggle: boolean;
  effectiveRightOpen: boolean;
  onToggleRight: () => void;
  continueLearningHref?: string;
  subagentTasks: SubagentTask[];
}

export function AgentWorkspaceHeader({
  current,
  sessions,
  activeSessionIds,
  messages,
  loading,
  initError,
  messageLoading,
  locked,
  sessionsOpen,
  setSessionsOpen,
  title,
  setTitle,
  onInitialize,
  onChooseSession,
  onRename,
  onRequestRemove,
  hasRightToggle,
  effectiveRightOpen,
  onToggleRight,
  continueLearningHref,
  subagentTasks,
}: AgentWorkspaceHeaderProps) {
  const reduceMotion = useReducedMotion();
  const toast = useToast();
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [overflowOpen, setOverflowOpen] = useState(false);
  const overflow = useRef<HTMLDivElement>(null);
  const overflowTrigger = useRef<HTMLButtonElement>(null);
  const renameTrigger = useRef<HTMLButtonElement>(null);
  const overflowId = useId();
  const renaming = current !== null && renamingId === current.id;
  const canRename = current !== null && !locked;
  const canSave = canRename && Boolean(title.trim()) && title.trim() !== current.title;
  const sessionTitle = current?.title || "新对话";
  const hasSubagents = subagentTasks.length > 0;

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
    setSessionsOpen(() => false);
    setOverflowOpen(false);
    setRenamingId(current.id);
  }

  function closeRename() {
    setRenamingId(null);
    renameTrigger.current?.focus();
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
      <header className="relative z-10 flex min-h-12 shrink-0 items-center justify-between gap-1.5 px-3 sm:px-6">
        <div className="flex min-w-0 items-center gap-1 sm:gap-1.5">
          <h1 className="hidden shrink-0 font-sans text-[13px] text-muted sm:inline">学习工作台</h1>
          <span aria-hidden="true" className="hidden shrink-0 text-[13px] text-muted sm:inline">/</span>
          <div className="group/session flex min-w-0 items-center">
            <button
              type="button"
              aria-expanded={sessionsOpen}
              onClick={(event) => {
                if (event.detail < 2) {
                  setOverflowOpen(false);
                  setSessionsOpen((value) => !value);
                }
              }}
              onDoubleClick={beginRename}
              title={sessionTitle}
              className="editorial-press inline-flex min-h-9 min-w-0 max-w-[260px] items-center gap-1 rounded-control px-1 text-[15px] font-medium text-text hover:bg-surface sm:px-1.5"
            >
              <span className="truncate">{sessionTitle}</span>
              <ChevronDown size={13} aria-hidden="true" className={`shrink-0 text-muted motion-safe:transition-transform duration-150 ${sessionsOpen ? "rotate-180" : ""}`} />
            </button>

            {current && (
              <button
                type="button"
                ref={renameTrigger}
                aria-label="重命名当前会话"
                title="重命名当前会话"
                disabled={!canRename}
                onClick={renaming ? closeRename : beginRename}
                className="editorial-press mn-touch-visible inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-muted opacity-0 hover:bg-surface hover:text-text group-hover/session:opacity-100 group-focus-within/session:opacity-100 disabled:cursor-not-allowed"
              >
                <Pencil size={13} aria-hidden="true" />
              </button>
            )}
          </div>
          {current && messages.length > 0 && (
            <div ref={overflow} className="relative shrink-0"
              onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setOverflowOpen(false); }}
              onKeyDown={(event) => {
                if (!overflowOpen || event.key !== "Escape") return;
                event.stopPropagation();
                setOverflowOpen(false);
                overflowTrigger.current?.focus();
              }}>
              <button type="button" ref={overflowTrigger} aria-label="更多会话操作" aria-expanded={overflowOpen} aria-controls={overflowId}
                className="editorial-press flex h-8 w-8 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
                onClick={() => { setSessionsOpen(() => false); setOverflowOpen((value) => !value); }}>
                <Ellipsis size={16} aria-hidden="true" />
              </button>
              <div id={overflowId} hidden={!overflowOpen} className="absolute right-0 top-full z-10 mt-1 w-max rounded-control border border-line bg-ground p-1 shadow-float">
                <button type="button" disabled={locked || messageLoading}
                  className="editorial-press inline-flex min-h-8 items-center gap-2 rounded-control px-2 text-[13px] text-text hover:bg-surface disabled:opacity-50"
                  onClick={() => { setOverflowOpen(false); overflowTrigger.current?.focus(); exportMarkdown(); }}>
                  <Download size={14} aria-hidden="true" /> 导出对话为 Markdown
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          {continueLearningHref && (
            <Link to={continueLearningHref} className="editorial-press inline-flex min-h-9 items-center rounded-control px-1.5 text-[13px] font-medium text-accent hover:bg-surface sm:px-2">
              继续学习
            </Link>
          )}
          {hasRightToggle && (
            <button
              type="button"
              aria-label={effectiveRightOpen ? "收起右侧学习栏" : "展开右侧学习栏"}
              title={effectiveRightOpen ? "收起学习概览" : "展开学习概览"}
              aria-expanded={effectiveRightOpen}
              onClick={onToggleRight}
              className={`editorial-press inline-flex h-9 items-center gap-1.5 rounded-control px-2 text-[13px] ${
                effectiveRightOpen ? "bg-active text-text" : "text-muted hover:bg-surface hover:text-text"
              }`}
            >
              {hasSubagents && (
                <span className="tabular-nums rounded-control bg-accent/15 px-1.5 py-0.5 text-[11px] font-medium text-accent">
                  协作 {subagentTasks.filter((t) => t.status === "done").length}/{subagentTasks.length}
                </span>
              )}
              {effectiveRightOpen ? <PanelRightClose size={15} /> : <PanelRightOpen size={15} />}
            </button>
          )}
        </div>

        <AnimatePresence>
          {sessionsOpen && (
            <motion.div
              initial={{ opacity: 0, y: reduceMotion ? 0 : -4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: reduceMotion ? 0 : -4, pointerEvents: "none" }}
              transition={uiSpring}
              className="editorial-surface absolute left-3 top-full mt-1 w-72 max-w-[calc(100%-1.5rem)] rounded-panel border border-line bg-ground p-2 sm:left-6"
            >
              {loading ? (
                <Skeleton rowClassName="h-9" />
              ) : initError ? (
                <div className="p-2 text-xs text-negative">
                  会话加载失败 <button type="button" className="underline" onClick={() => void onInitialize()}>重试</button>
                </div>
              ) : (
                <div className="max-h-72 space-y-0.5 overflow-y-auto">
                  {sessions.map((session) => (
                    <div
                      key={session.id}
                      className={`flex items-center rounded-row ${current?.id === session.id ? "bg-surface font-medium text-accent" : "hover:bg-surface/60"}`}
                    >
                      <button
                        type="button"
                        disabled={locked}
                        onClick={() => void onChooseSession(session)}
                        className="editorial-press flex min-w-0 flex-1 items-center gap-2 rounded-row px-2.5 py-2 text-left text-[13px]"
                      >
                        {activeSessionIds.includes(session.id) && (
                          <span role="img" aria-label="正在生成" className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent" />
                        )}
                        <span className="min-w-0 flex-1 truncate">{session.title}</span>
                        <time dateTime={session.updated_at || session.created_at} className="num shrink-0 text-[13px] font-normal text-muted">
                          {formatRelativeTime(session.updated_at || session.created_at)}
                        </time>
                      </button>
                      <button
                        type="button"
                        disabled={locked}
                        aria-label={`删除会话 ${session.title}`}
                        onClick={() => onRequestRemove(session)}
                        className="editorial-press flex h-8 w-8 shrink-0 items-center justify-center rounded-row text-muted hover:text-negative"
                      >
                        <Trash2 size={13} />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </motion.div>
          )}
        </AnimatePresence>
      </header>

      {renaming && current && (
        <div className="flex shrink-0 items-center gap-2 px-4 pb-2">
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
        </div>
      )}
    </>
  );
}
