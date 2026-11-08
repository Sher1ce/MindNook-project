import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { AlertCircle, CheckCircle2, X } from "lucide-react";
import { createPortal } from "react-dom";
import { Button } from "./Button";
type Notify = (message: unknown, kind?: "error" | "success", action?: ReactNode) => void;
const ToastContext = createContext<Notify>(() => {});
const ToastHostContext = createContext<(host: HTMLElement | null) => void>(() => {});
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<{ id: number; text: string; kind: string; action?: ReactNode }[]>([]);
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);
  const [host, setHost] = useState<HTMLElement | null>(null);
  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  const notify = useCallback<Notify>((message, kind = "error", action) => {
    const key = Date.now() + Math.random();
    setItems((items) => [...items, { id: key, text: message instanceof Error ? message.message : String(message), kind, action }]);
    timers.current.push(setTimeout(() => setItems((items) => items.filter((item) => item.id !== key)), 6000));
  }, []);
  return (
    <ToastContext.Provider value={notify}>
      <ToastHostContext.Provider value={setHost}>
      {children}
      {createPortal(<div aria-live="polite" className={`pointer-events-none fixed z-50 flex flex-col gap-2 ${host ? "right-4 top-[calc(80px+env(safe-area-inset-top))] w-[calc(100vw-32px)] max-w-sm" : "bottom-5 right-5 w-[calc(100vw-40px)] max-w-md"}`}>
        {items.map((item) => (
          <div
            role={item.kind === "error" ? "alert" : "status"}
            key={item.id}
            className="pointer-events-auto flex items-start gap-3 rounded-row border border-line bg-ground p-4 text-sm text-text shadow-float animate-toast-in"
          >
            {item.kind === "error" ? <AlertCircle size={20} aria-hidden="true" className="shrink-0 text-negative" /> : <CheckCircle2 size={20} aria-hidden="true" className="shrink-0 text-positive" />}
            <div className="min-w-0 flex-1 break-words"><span>{item.text}</span>{item.action && <div className="mt-1 text-sm">{item.action}</div>}</div>
            <Button variant="ghost" className="!h-7 w-7 shrink-0 !px-0" aria-label="关闭提示" onClick={() => setItems((items) => items.filter((t) => t.id !== item.id))}>
              <X size={16} />
            </Button>
          </div>
        ))}
      </div>, host ?? document.body)}
      </ToastHostContext.Provider>
    </ToastContext.Provider>
  );
}
export const useToast = () => useContext(ToastContext);
/** 原生模态框处于浏览器顶层，提示也必须挂到其中才能被看到和操作。 */
export const useToastHost = () => useContext(ToastHostContext);
