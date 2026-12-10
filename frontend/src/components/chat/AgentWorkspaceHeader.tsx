import { useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { ChevronDown, Download, MessageSquare, PanelRightClose, PanelRightOpen, Pencil, Trash2 } from "lucide-react";
import type { ChatMessage, ChatSession } from "../../api/types";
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
  rightSummary?: string;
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
  rightSummary,
  subagentTasks,
}: AgentWorkspaceHeaderProps) {
  const reduceMotion = useReducedMotion();
  const toast = useToast();
  const [renaming, setRenaming] = useState(false);
  const hasSubagents = subagentTasks.length > 0;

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
      <header className="relative z-10 flex min-h-14 shrink-0 items-center justify-between gap-2 px-3 sm:px-6">
        <div className="flex min-w-0 items-center gap-1 sm:gap-2">
          <h1 className="shrink-0 font-display text-xl leading-tight tracking-[-0.02em] text-text sm:text-2xl">学习工作台</h1>
          <span aria-hidden="true" className="hidden h-4 w-px shrink-0 bg-line sm:block" />
          <button
            type="button"
            aria-expanded={sessionsOpen}
            onClick={() => setSessionsOpen((v) => !v)}
            className="editorial-press inline-flex min-h-9 min-w-0 max-w-[260px] items-center gap-1 rounded-control px-1.5 text-[13px] font-medium text-muted hover:bg-surface hover:text-text sm:gap-1.5 sm:px-2"
          >
            <MessageSquare size={14} className="hidden shrink-0 text-accent sm:block" aria-hidden="true" />
            <span className="truncate">{current?.title ?? "新对话"}</span>
            <ChevronDown size={13} aria-hidden="true" className={`shrink-0 text-muted transition-transform duration-150 ${sessionsOpen ? "rotate-180" : ""}`} />
          </button>

          {current && (
            <button
              type="button"
              title="重命名当前会话"
              onClick={() => setRenaming((v) => !v)}
              className="editorial-press hidden h-9 w-9 shrink-0 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text sm:inline-flex"
            >
              <Pencil size={13} />
            </button>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          {current && messages.length > 0 && (
            <button
              type="button"
              title="导出对话为 Markdown"
              disabled={locked || messageLoading}
              onClick={exportMarkdown}
              className="editorial-press hidden h-9 w-9 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text disabled:opacity-50 sm:inline-flex"
            >
              <Download size={15} />
            </button>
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
              {!effectiveRightOpen && !hasSubagents && rightSummary && (
                <span className="tabular-nums hidden max-w-32 truncate font-medium text-accent lg:inline">
                  {rightSummary}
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
                        className="editorial-press min-w-0 flex-1 truncate rounded-row px-2.5 py-2 text-left text-[13px]"
                      >
                        {activeSessionIds.includes(session.id) && (
                          <span role="img" aria-label="正在生成" className="mr-2 inline-block h-1.5 w-1.5 rounded-full bg-accent align-middle" />
                        )}
                        {session.title}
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
            aria-label="会话标题"
            className="h-8 min-w-0 flex-1 rounded-control border border-control bg-ground px-2.5 text-xs"
            value={title}
            disabled={locked}
            onChange={(event) => setTitle(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                void onRename();
                setRenaming(false);
              }
            }}
          />
          <Button
            variant="secondary"
            className="!min-h-8 !px-3 !py-1 text-xs"
            disabled={locked || !title.trim() || title.trim() === current.title}
            onClick={() => { void onRename(); setRenaming(false); }}
          >
            保存
          </Button>
        </div>
      )}
    </>
  );
}
