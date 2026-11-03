import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { X } from "lucide-react";
type Notify = (message: unknown, kind?: "error" | "success", action?: ReactNode) => void;
const ToastContext = createContext<Notify>(() => {});
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<{ id: number; text: string; kind: string; action?: ReactNode }[]>([]);
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  const notify = useCallback<Notify>((message, kind = "error", action) => {
    const key = Date.now() + Math.random();
    setItems((items) => [...items, { id: key, text: message instanceof Error ? message.message : String(message), kind, action }]);
    timers.current.push(setTimeout(() => setItems((items) => items.filter((item) => item.id !== key)), 6000));
  }, []);
  return (
    <ToastContext.Provider value={notify}>
      {children}
      <div aria-live="polite" className="fixed bottom-5 right-5 z-50 flex max-w-md flex-col gap-2">
        {items.map((item) => (
          <div
            role={item.kind === "error" ? "alert" : "status"}
            key={item.id}
            className={`flex items-start gap-4 rounded-xl border bg-white p-4 shadow-lg ${item.kind === "error" ? "border-red-200 text-red-700" : "border-emerald-200 text-emerald-700"}`}
          >
            <div><span>{item.text}</span>{item.action && <div className="mt-1 text-sm">{item.action}</div>}</div>
            <button aria-label="关闭提示" onClick={() => setItems((items) => items.filter((t) => t.id !== item.id))}>
              <X size={16} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
export const useToast = () => useContext(ToastContext);
