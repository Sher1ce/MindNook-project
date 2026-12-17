import { createContext, isValidElement, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { AlertCircle, CheckCircle2, X } from "lucide-react";
import { createPortal } from "react-dom";
import { Button } from "./Button";

export interface ToastActionOptions {
  durationMs?: number;
  actionLabel?: string;
  onAction?: () => void | Promise<void>;
}

type Notify = (message: unknown, kind?: "error" | "success", action?: ReactNode | ToastActionOptions) => void;

interface ToastItem {
  id: number;
  text: string;
  kind: string;
  action?: ReactNode;
  actionLabel?: string;
  onAction?: () => void | Promise<void>;
}

function isToastActionOptions(value: unknown): value is ToastActionOptions {
  return Boolean(
    value
    && typeof value === "object"
    && !isValidElement(value)
    && ("durationMs" in value || "actionLabel" in value || "onAction" in value),
  );
}

const ToastContext = createContext<Notify>(() => {});
const ToastHostContext = createContext<(host: HTMLElement | null) => void>(() => {});
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const timers = useRef<Map<number, ReturnType<typeof setTimeout>>>(new Map());
  const [host, setHost] = useState<HTMLElement | null>(null);
  useEffect(() => () => {
    timers.current.forEach((timer) => clearTimeout(timer));
    timers.current.clear();
  }, []);

  const dismiss = useCallback((id: number) => {
    const timer = timers.current.get(id);
    if (timer) {
      clearTimeout(timer);
      timers.current.delete(id);
    }
    setItems((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const notify = useCallback<Notify>((message, kind = "error", action) => {
    const key = Date.now() + Math.random();
    const isOptions = isToastActionOptions(action);
    const duration = isOptions ? (action.durationMs ?? 6000) : 6000;
    const item: ToastItem = {
      id: key,
      text: message instanceof Error ? message.message : String(message),
      kind,
      ...(isOptions
        ? { actionLabel: action.actionLabel, onAction: action.onAction }
        : { action }),
    };
    setItems((prev) => [...prev, item]);
    const timer = setTimeout(() => dismiss(key), duration);
    timers.current.set(key, timer);
  }, [dismiss]);

  return (
    <ToastContext.Provider value={notify}>
      <ToastHostContext.Provider value={setHost}>
      {children}
      {createPortal(<div aria-live="polite" className={`pointer-events-none fixed z-50 flex flex-col gap-2 ${host ? "right-4 top-[calc(80px+env(safe-area-inset-top))] w-[calc(100vw-32px)] max-w-sm" : "bottom-5 right-5 w-[calc(100vw-40px)] max-w-md"}`}>
        {items.map((item) => (
          <div
            role={item.kind === "error" ? "alert" : "status"}
            key={item.id}
            className="pointer-events-auto flex items-start gap-3 rounded-row border border-line bg-ground p-3.5 text-sm text-text shadow-float animate-toast-in"
          >
            {item.kind === "error" ? <AlertCircle size={18} aria-hidden="true" className="mt-0.5 shrink-0 text-cinnabar" /> : <CheckCircle2 size={18} aria-hidden="true" className="mt-0.5 shrink-0 text-jade" />}
            <div className="min-w-0 flex-1 break-words">
              <span>{item.text}</span>
              {item.action && <div className="mt-1 text-sm">{item.action}</div>}
            </div>
            {item.actionLabel && item.onAction && (
              <button
                type="button"
                onClick={() => {
                  dismiss(item.id);
                  void item.onAction?.();
                }}
                className="shrink-0 rounded-control bg-accent-soft px-2.5 py-1 text-xs font-semibold text-accent transition-opacity hover:opacity-85"
              >
                {item.actionLabel}
              </button>
            )}
            <Button variant="ghost" className="!h-7 w-7 shrink-0 !px-0" aria-label="关闭提示" onClick={() => dismiss(item.id)}>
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
