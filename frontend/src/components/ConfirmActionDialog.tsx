// Domain: shared — explicit confirmation for destructive or disruptive actions.
import { useRef, useState, type ReactNode } from "react";
import { Button } from "./Button";
import { Modal } from "./Modal";

export function ConfirmActionDialog({ title, description, confirmLabel = "确认", danger = true, onConfirm, onClose }: {
  title: string;
  description: ReactNode;
  confirmLabel?: string;
  danger?: boolean;
  onConfirm: () => Promise<unknown>;
  onClose: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const lock = useRef(false);
  async function confirm() {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await onConfirm();
      onClose();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "操作失败，请重试。");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return <Modal compact title={title} onClose={() => !busy && onClose()}>
    <div
      className="space-y-4 text-sm"
      onKeyDown={(event) => {
        if (event.key === "Enter" && !busy) {
          const isCancel = event.target instanceof HTMLButtonElement && event.target.textContent?.trim() === "取消";
          if (!isCancel) {
            event.preventDefault();
            void confirm();
          }
        }
      }}
    >
      <div className="break-words leading-6 text-muted">{description}</div>
      {error && <p role="alert" className="break-words text-negative">{error}</p>}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" disabled={busy} onClick={onClose}>取消</Button>
        <Button autoFocus variant={danger ? "danger" : "primary"} busy={busy} onClick={() => void confirm()}>{confirmLabel}</Button>
      </div>
    </div>
  </Modal>;
}
