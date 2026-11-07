import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { AlertCircle, CheckCircle2, X } from "lucide-react";
import { Button } from "./Button";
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
      <div aria-live="polite" className="fixed bottom-5 right-5 z-50 flex w-[calc(100vw-40px)] max-w-md flex-col gap-2">
        {items.map((item) => (
          <div
            role={item.kind === "error" ? "alert" : "status"}
            key={item.id}
            className="flex items-start gap-3 rounded-row border border-line bg-ground p-4 text-sm text-text shadow-float animate-toast-in"
          >
            {item.kind === "error" ? <AlertCircle size={20} aria-hidden="true" className="shrink-0 text-negative" /> : <CheckCircle2 size={20} aria-hidden="true" className="shrink-0 text-positive" />}
            <div className="min-w-0 flex-1 break-words"><span>{item.text}</span>{item.action && <div className="mt-1 text-sm">{item.action}</div>}</div>
            <Button variant="ghost" className="!h-7 w-7 shrink-0 !px-0" aria-label="关闭提示" onClick={() => setItems((items) => items.filter((t) => t.id !== item.id))}>
              <X size={16} />
            </Button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
export const useToast = () => useContext(ToastContext);
