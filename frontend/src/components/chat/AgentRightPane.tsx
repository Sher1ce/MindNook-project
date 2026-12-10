import { useEffect, type ReactNode } from "react";
import { motion, useReducedMotion } from "motion/react";
import { X } from "lucide-react";
import { SubagentWorkbenchPanel, type SubagentTask } from "./SubagentWorkbenchPanel";
import { uiSpring } from "./motion";

interface AgentRightPaneProps {
  subagentTasks: SubagentTask[];
  rightSidebar?: ReactNode;
  isWideDesktop: boolean;
  onClose: () => void;
}

/**
 * 右侧学习概览 / 协作栏：
 * - >=1280px 并排停靠在右栏，不强行折叠左侧导航栏；
 * - <1280px 以覆盖层滑入（含遮罩与关闭按钮），避免挤压聊天正文或折叠左栏。
 */
export function AgentRightPane({
  subagentTasks,
  rightSidebar,
  isWideDesktop,
  onClose,
}: AgentRightPaneProps) {
  const reduceMotion = useReducedMotion();
  const hasSubagents = subagentTasks.length > 0;
  const label = hasSubagents ? "协作与学习概览" : "今日学习概览";

  useEffect(() => {
    if (isWideDesktop) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isWideDesktop, onClose]);

  const body = (
    <div className="h-full space-y-4 overflow-y-auto overscroll-contain px-4 pb-5 pt-2">
      {!isWideDesktop && (
        <div className="flex items-center justify-between gap-2 border-b border-line pb-2">
          <span className="text-[13px] font-medium text-muted">{label}</span>
          <button
            type="button"
            aria-label="关闭右侧学习栏"
            onClick={onClose}
            className="editorial-press flex h-9 w-9 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      )}
      {hasSubagents && <SubagentWorkbenchPanel tasks={subagentTasks} />}
      {rightSidebar}
    </div>
  );

  if (isWideDesktop) {
    return (
      <motion.aside
        key="overview-desktop"
        aria-label={label}
        initial={{ opacity: 0, x: reduceMotion ? 0 : 12 }}
        animate={{ opacity: 1, x: 0 }}
        exit={{ opacity: 0, x: reduceMotion ? 0 : 12, pointerEvents: "none" }}
        transition={uiSpring}
        className="h-full w-[320px] shrink-0 overflow-hidden border-l border-line bg-canvas"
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
        key="overview-overlay"
        aria-label={label}
        role="dialog"
        aria-modal="true"
        initial={{ opacity: 0, x: reduceMotion ? 0 : 28 }}
        animate={{ opacity: 1, x: 0 }}
        exit={{ opacity: 0, x: reduceMotion ? 0 : 20, pointerEvents: "none" }}
        transition={{ duration: 0.24, ease: [0.32, 0.72, 0, 1] }}
        className="relative z-10 h-full w-full max-w-[340px] overflow-hidden border-l border-line bg-canvas shadow-float"
      >
        {body}
      </motion.aside>
    </div>
  );
}
