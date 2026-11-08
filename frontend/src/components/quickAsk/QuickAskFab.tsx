import { MessageCircleQuestion } from "lucide-react";
import { useQuickAsk } from "./QuickAskContext";

/**
 * 全局「问 AI」悬浮按钮。
 * 桌面为强调色胶囊，移动端收成 48px 圆形并抬到底部导航上方（本仓库暂无底部导航，
 * 仍按设计稿预留 64px 导航高度）。面板打开时被原生 dialog 挡住，无需重复显示。
 */
export function QuickAskFab() {
  const { open, toggle } = useQuickAsk();
  return (
    <button
      type="button"
      aria-label={open ? "关闭问 AI 面板" : "打开问 AI 面板"}
      aria-expanded={open}
      aria-controls="quick-ask-panel"
      title="问 AI（Ctrl+K）"
      onClick={toggle}
      className="fixed bottom-[calc(80px+env(safe-area-inset-bottom))] right-4 z-30 inline-flex h-12 w-12 items-center justify-center rounded-full border border-accent bg-accent text-accent-ink shadow-float transition-[transform,background-color,color,opacity] duration-150 ease-out hover:opacity-90 active:scale-95 motion-reduce:transition-none motion-reduce:active:scale-100 md:bottom-6 md:right-6 md:w-auto md:gap-2 md:px-5"
    >
      <MessageCircleQuestion size={20} aria-hidden="true" className="shrink-0" />
      <span className="hidden text-sm font-medium md:inline">问 AI</span>
    </button>
  );
}
