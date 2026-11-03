import { useEffect, useRef, type ReactNode } from "react";
import { X } from "lucide-react";
export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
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
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      className="w-[min(720px,90vw)] rounded-xl bg-white p-0 shadow-xl backdrop:bg-slate-900/40"
    >
      <div className="flex items-center justify-between border-b p-5">
        <h2 className="text-lg font-semibold">{title}</h2>
        <button onClick={onClose} aria-label="关闭" className="rounded p-1 hover:bg-slate-100">
          <X size={20} />
        </button>
      </div>
      <div className="max-h-[75vh] overflow-auto p-5">{children}</div>
    </dialog>
  );
}
