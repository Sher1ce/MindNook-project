import { useEffect, useId, useRef, type ReactNode } from "react";
import { X } from "lucide-react";
import { Button } from "./Button";
export function Modal({ title, onClose, children, compact = false }: { title: string; onClose: () => void; children: ReactNode; compact?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    const previous = document.activeElement;
    dialog?.showModal();
    return () => {
      dialog?.close();
      if (previous instanceof HTMLElement) previous.focus();
    };
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      className={`${compact ? "w-[min(420px,90vw)]" : "w-[min(720px,90vw)]"} rounded-panel border border-line bg-ground p-0 text-text shadow-float animate-panel-in backdrop:bg-black/30`}
    >
      <div className="flex items-center justify-between gap-4 border-b border-line p-6">
        <h2 id={titleId} className="min-w-0 break-words text-lg font-medium">{title}</h2>
        <Button variant="ghost" onClick={onClose} aria-label="关闭" className="w-9 shrink-0 !px-0">
          <X size={20} />
        </Button>
      </div>
      <div className="max-h-[75vh] overflow-auto p-6">{children}</div>
    </dialog>
  );
}
