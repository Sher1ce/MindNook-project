import { useEffect, useId, useRef, type ReactNode } from "react";
import { X } from "lucide-react";
import { useReducedMotion } from "motion/react";
import { useToastHost } from "../Toast";

interface AdminDrawerProps {
  title: string;
  subtitle?: string;
  busy?: boolean;
  onClose: () => void;
  children: ReactNode;
}

/**
 * Accessible slide-over drawer for short admin forms (member detail, invite creation).
 * Moves focus inside on mount, traps focus via native top-layer <dialog>, and
 * restores focus to the trigger element on unmount.
 */
export function AdminDrawer({ title, subtitle, busy = false, onClose, children }: AdminDrawerProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const titleId = useId();
  const setToastHost = useToastHost();
  const reduceMotion = useReducedMotion();

  useEffect(() => {
    const dialog = dialogRef.current;
    const previous = document.activeElement;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    dialog?.showModal();
    setToastHost(dialog);

    const frame = requestAnimationFrame(() => {
      const target = panelRef.current?.querySelector<HTMLElement>(
        "input:not([disabled]), select:not([disabled]), textarea:not([disabled])",
      );
      if (target) target.focus({ preventScroll: true });
      else closeBtnRef.current?.focus({ preventScroll: true });
    });

    return () => {
      cancelAnimationFrame(frame);
      setToastHost(null);
      dialog?.close();
      document.body.style.overflow = overflow;
      if (previous instanceof HTMLElement && previous.isConnected) {
        previous.focus({ preventScroll: true });
      }
    };
  }, [setToastHost]);

  const animClass = reduceMotion
    ? ""
    : "animate-panel-in md:animate-drawer-right";

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      aria-modal="true"
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}
      onClick={(event) => {
        if (event.target === dialogRef.current && !busy) onClose();
      }}
      className="fixed inset-0 m-0 h-dvh max-h-dvh w-screen max-w-none bg-transparent p-0 text-text backdrop:bg-black/35 open:flex open:items-end open:justify-end md:open:items-stretch"
    >
      <div
        ref={panelRef}
        tabIndex={-1}
        className={`flex max-h-[92dvh] w-full flex-col overflow-hidden rounded-t-panel border border-line bg-ground shadow-float outline-none md:h-dvh md:max-h-dvh md:w-[min(460px,92vw)] md:rounded-l-panel md:rounded-tr-none md:border-r-0 ${animClass}`}
      >
        <div className="flex min-w-0 shrink-0 items-start justify-between gap-3 border-b border-line px-5 py-4">
          <div className="min-w-0">
            <h3 id={titleId} className="break-words text-base font-semibold text-text">
              {title}
            </h3>
            {subtitle && <p className="mt-0.5 break-words text-xs text-muted">{subtitle}</p>}
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            disabled={busy}
            onClick={onClose}
            aria-label="关闭"
            title={`关闭${title}`}
            className="button-ghost inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-control text-muted transition-colors disabled:cursor-not-allowed disabled:opacity-50"
          >
            <X size={20} aria-hidden="true" />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 py-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))]">
          {children}
        </div>
      </div>
    </dialog>
  );
}
