import { MessageCircleQuestion } from "lucide-react";
import { matchPath, useLocation } from "react-router-dom";
import { useQuickAsk } from "./QuickAskContext";
import { EXAM_ASK_LOCK_TEXT, useExamMode } from "../exam/ExamMode";

/**
 * 全局「问 AI」悬浮按钮。
 * 首页、对话页、设置页和自带专用答疑的课时页隐藏悬浮按钮。
 */
export function QuickAskFab() {
  const { pathname } = useLocation();
  const { open, toggle } = useQuickAsk();
  const { locked } = useExamMode();
  if (pathname === "/" || pathname.startsWith("/chat") || pathname.startsWith("/settings")
      || matchPath("/courses/:courseId/lessons/:lessonId", pathname)) return null;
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
      className="mn-quick-ask-fab mn-press fixed bottom-[calc(var(--mobile-bottom-nav-height,64px)+16px+env(safe-area-inset-bottom))] right-4 z-30 inline-flex h-11 w-11 items-center justify-center gap-2 rounded-full border border-line bg-[color-mix(in_srgb,var(--ground)_88%,transparent)] px-0 text-text shadow-float backdrop-blur-md transition-[transform,opacity,border-color] duration-150 ease-out hover:border-accent/50 active:scale-95 disabled:cursor-not-allowed disabled:opacity-60 disabled:active:scale-100 motion-reduce:transition-none motion-reduce:active:scale-100 md:bottom-6 md:right-6 md:h-10 md:w-auto md:px-4"
    >
      <MessageCircleQuestion size={17} aria-hidden="true" className="shrink-0 text-accent" />
      <span className="hidden text-[13px] font-medium md:inline">{locked ? "已锁定问答" : "问 AI"}</span>
    </button>
  );
}
