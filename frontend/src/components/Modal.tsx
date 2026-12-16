import { useEffect, useId, useRef, type ReactNode } from "react";
import { X } from "lucide-react";
import { Button } from "./Button";
export function Modal({ title, onClose, children, compact = false }: { title: string; onClose: () => void; children: ReactNode; compact?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    const previous = document.activeElement;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    dialog?.showModal();
    return () => {
      dialog?.close();
      document.body.style.overflow = overflow;
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus({ preventScroll: true });
    };
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      aria-modal="true"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      className={`app-modal ${compact ? "w-[min(420px,90vw)]" : "w-[min(720px,90vw)]"} rounded-panel border border-source-border bg-ground p-0 text-text shadow-float animate-panel-in backdrop:bg-text/30`}
    >
      <div className="flex min-w-0 shrink-0 items-start justify-between gap-4 border-b border-line p-4 sm:p-6">
        <h2 id={titleId} className="min-w-0 break-words text-lg font-medium">{title}</h2>
        <Button variant="ghost" onClick={onClose} aria-label="关闭" title={`关闭${title}`} className="!h-11 w-11 shrink-0 !px-0">
          <X size={20} aria-hidden="true" />
        </Button>
      </div>
      <div className="min-h-0 min-w-0 overflow-auto overscroll-contain p-4 sm:p-6">{children}</div>
    </dialog>
  );
}
