import { useEffect, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { motion, useReducedMotion } from "motion/react";
import { X } from "lucide-react";

interface LoopFocusDrawerProps {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
}

/** 390px 手机端专注作答底部抽屉：避免把首页对话区挤没，支持 Esc 与遮罩退出。 */
export function LoopFocusDrawer({ open, title, onClose, children }: LoopFocusDrawerProps) {
  const reduceMotion = useReducedMotion();

  useEffect(() => {
    if (!open) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open, onClose]);

  if (!open || typeof document === "undefined") return null;

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end justify-center" role="presentation">
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: 0.16, ease: "easeOut" }}
        className="absolute inset-0 bg-text/30 backdrop-blur-[1px]"
        onClick={onClose}
        aria-hidden="true"
      />
      <motion.section
        role="dialog"
        aria-modal="true"
        aria-label={title}
        initial={reduceMotion ? { opacity: 0 } : { opacity: 0, y: "100%" }}
        animate={reduceMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
        exit={reduceMotion ? { opacity: 0 } : { opacity: 0, y: "100%" }}
        transition={{ duration: 0.28, ease: [0.32, 0.72, 0, 1] }}
        className="relative z-10 flex max-h-[88dvh] w-full flex-col rounded-t-panel border-t border-line bg-ground shadow-float"
      >
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-line px-4 py-3">
          <div className="min-w-0">
            <div className="mx-auto mb-1.5 h-1 w-9 rounded-full bg-control sm:hidden" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-text">{title}</h2>
          </div>
          <button
            type="button"
            aria-label="收起作答抽屉"
            onClick={onClose}
            className="mn-press flex h-9 w-9 shrink-0 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-[max(1rem,env(safe-area-inset-bottom))] pt-2">
          {children}
        </div>
      </motion.section>
    </div>,
    document.body,
  );
}
