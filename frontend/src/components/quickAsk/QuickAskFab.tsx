import { MessageCircleQuestion } from "lucide-react";
import { useLocation } from "react-router-dom";
import { useQuickAsk } from "./QuickAskContext";
import { EXAM_ASK_LOCK_TEXT, useExamMode } from "../exam/ExamMode";

/**
 * 全局「问 AI」悬浮按钮。
 * 首页、对话页本身即为 Agent 主工作区，设置页右侧含成员操作栏，均不再重复显示悬浮按钮。
 */
export function QuickAskFab() {
  const { pathname } = useLocation();
  const { open, toggle } = useQuickAsk();
  const { locked } = useExamMode();
  if (pathname === "/" || pathname.startsWith("/chat") || pathname.startsWith("/settings")) return null;
  return (
    <button
      type="button"
      aria-label={locked ? EXAM_ASK_LOCK_TEXT : open ? "关闭问 AI 面板" : "打开问 AI 面板"}
      aria-expanded={open}
      aria-haspopup="dialog"
      aria-keyshortcuts="Control+J Meta+J"
      aria-controls="quick-ask-panel"
      aria-disabled={locked || undefined}
      disabled={locked}
      title={locked ? EXAM_ASK_LOCK_TEXT : "问 AI（Ctrl+J）"}
      onClick={toggle}
      className="fixed bottom-[calc(var(--mobile-bottom-nav-height,64px)+16px+env(safe-area-inset-bottom))] right-4 z-30 inline-flex h-12 w-12 items-center justify-center gap-2 rounded-full bg-accent px-0 text-accent-ink md:w-auto md:rounded-control shadow-float transition-[transform,opacity] duration-150 ease-out hover:opacity-90 active:scale-95 disabled:cursor-not-allowed disabled:opacity-60 disabled:active:scale-100 motion-reduce:transition-none motion-reduce:active:scale-100 md:bottom-6 md:right-6 md:px-5"
    >
      <MessageCircleQuestion size={20} aria-hidden="true" className="shrink-0" />
      <span className="hidden text-sm font-medium md:inline">{locked ? "已锁定问答" : "问 AI"}</span>
    </button>
  );
}
