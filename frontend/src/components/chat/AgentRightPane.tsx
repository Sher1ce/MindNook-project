import { useEffect, type ReactNode, type RefObject } from "react";
import { motion, useReducedMotion } from "motion/react";
import { BookOpen, Bot, FileText, X } from "lucide-react";
import type { ChatMessage, Citation, Document } from "../../api/types";
import { AgentSourceContent } from "./AgentSourcePane";
import { SubagentWorkbenchPanel, type SubagentTask } from "./SubagentWorkbenchPanel";
import { uiSpring } from "./motion";

export type RightCanvasTab = "overview" | "sources" | "trace";

interface AgentRightPaneProps {
  activeTab: RightCanvasTab;
  onTabChange: (tab: RightCanvasTab) => void;
  subagentTasks: SubagentTask[];
  rightSidebar?: ReactNode;
  sourceMessage?: ChatMessage;
  selectedCitation?: Citation;
  onImported: (doc: Document) => void;
  onSelectCitation?: (citation: Citation) => void;
  onQuoteCitation?: (citation: Citation) => void;
  closeRef?: RefObject<HTMLButtonElement>;
  isWideDesktop: boolean;
  onClose: () => void;
}

/**
 * 统一右侧单 Canvas 槽位：
 * 将「学习概览」「溯源原文」「执行轨迹」收编进同一可切换 Tab 面板，
 * 绝不多抽屉互抢视野；>=1200px 桌面并排停靠，<1200px 覆盖滑入。
 */
export function AgentRightPane({
  activeTab,
  onTabChange,
  subagentTasks,
  rightSidebar,
  sourceMessage,
  selectedCitation,
  onImported,
  onSelectCitation,
  onQuoteCitation,
  closeRef,
  isWideDesktop,
  onClose,
}: AgentRightPaneProps) {
  const reduceMotion = useReducedMotion();
  const hasOverview = Boolean(rightSidebar);
  const hasSources = Boolean(sourceMessage);
  const hasTrace = subagentTasks.length > 0;

  const tabs: Array<{ id: RightCanvasTab; label: string; badge?: string; Icon: typeof BookOpen }> = [
    ...(hasOverview ? [{ id: "overview" as const, label: "概览", Icon: BookOpen }] : []),
    {
      id: "sources",
      label: "溯源",
      badge: sourceMessage?.citations?.length ? String(sourceMessage.citations.length) : undefined,
      Icon: FileText,
    },
    {
      id: "trace",
      label: "轨迹",
      badge: hasTrace ? `${subagentTasks.filter((t) => t.status === "done").length}/${subagentTasks.length}` : undefined,
      Icon: Bot,
    },
  ];

  const resolvedTab: RightCanvasTab = tabs.some((t) => t.id === activeTab)
    ? activeTab
    : (tabs[0]?.id ?? "sources");

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  const body = (
    <div className="flex h-full min-w-0 flex-col">
      <header className="flex h-11 shrink-0 items-center justify-between gap-2 border-b border-rule px-3">
        <div role="tablist" aria-label="右侧工作台视图" className="flex min-w-0 items-center gap-1">
          {tabs.map(({ id, label, badge, Icon }) => {
            const selected = resolvedTab === id;
            return (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={selected}
                onClick={() => onTabChange(id)}
                className="editorial-press inline-flex h-7 items-center gap-1.5 rounded-control px-2.5 text-xs font-medium transition-colors"
              >
                <Icon size={13} className={selected ? "text-accent" : "text-muted"} aria-hidden="true" />
                <span>{label}</span>
                {badge && (
                  <span className="num rounded bg-surface px-1 py-0.5 text-[10px] leading-none text-muted">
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
          <X size={15} aria-hidden="true" />
        </button>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-5 pt-3">
        {resolvedTab === "overview" && rightSidebar}
        {resolvedTab === "sources" && (
          <AgentSourceContent
            sourceMessage={hasSources ? sourceMessage : undefined}
            selectedCitation={selectedCitation}
            onImported={onImported}
            onSelectCitation={onSelectCitation}
            onQuoteCitation={onQuoteCitation}
          />
        )}
        {resolvedTab === "trace" && (
          hasTrace ? (
            <SubagentWorkbenchPanel tasks={subagentTasks} />
          ) : (
            <div className="py-10 text-center text-xs text-muted">
              当前对话暂无多智能体协作轨迹；触发复杂检索、公式核验或图解任务时将在此实时展示。
            </div>
          )
        )}
      </div>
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
        className="h-full w-[340px] shrink-0 overflow-hidden border-l border-line bg-ground xl:w-[356px]"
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
        className="relative z-10 h-full w-full max-w-[380px] overflow-hidden border-l border-line bg-ground shadow-float"
      >
        {body}
      </motion.aside>
    </div>
  );
}
