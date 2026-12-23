import { useEffect, useState } from "react";
import { ArrowDown, ArrowUp, Check, RotateCcw, Settings2, X } from "lucide-react";
import { DEFAULT_SUBJECT_LAYOUT } from "../../api/client";
import type { SubjectLayoutModule } from "../../api/types";
import { Button } from "../Button";

interface LayoutCustomizerDrawerProps {
  open: boolean;
  layout: SubjectLayoutModule[];
  saving: boolean;
  onClose: () => void;
  onSave: (nextLayout: SubjectLayoutModule[]) => Promise<void>;
}

/**
 * 自定义学科「积木式排版」轻量抽屉：支持开关模块与上移/下移排序，保存即调用 PUT /api/subjects/{id}/layout。
 */
export function LayoutCustomizerDrawer({
  open,
  layout,
  saving,
  onClose,
  onSave,
}: LayoutCustomizerDrawerProps) {
  const [draft, setDraft] = useState<SubjectLayoutModule[]>(layout);

  useEffect(() => {
    if (open) {
      setDraft(layout.map((item, idx) => ({ ...item, order: idx })));
    }
  }, [open, layout]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  function toggleModule(index: number) {
    setDraft((prev) =>
      prev.map((item, idx) => (idx === index ? { ...item, enabled: !item.enabled } : item)),
    );
  }

  function moveModule(index: number, delta: -1 | 1) {
    setDraft((prev) => {
      const target = index + delta;
      if (target < 0 || target >= prev.length) return prev;
      const next = [...prev];
      const [moved] = next.splice(index, 1);
      next.splice(target, 0, moved);
      return next.map((item, idx) => ({ ...item, order: idx }));
    });
  }

  function handleReset() {
    setDraft(DEFAULT_SUBJECT_LAYOUT.map((item, idx) => ({ ...item, order: idx })));
  }

  const enabledCount = draft.filter((item) => item.enabled).length;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="自定义模块排版"
      className="mn-modal-backdrop fixed inset-0 z-40 flex justify-end bg-black/25"
      onClick={(event) => {
        if (event.target === event.currentTarget && !saving) onClose();
      }}
    >
      <div className="mn-drawer-right flex h-full w-full max-w-md flex-col border-l border-line bg-ground">
        <div className="flex items-center justify-between border-b border-rule px-5 py-4">
          <div className="flex items-center gap-2">
            <Settings2 size={16} className="text-accent" aria-hidden="true" />
            <div>
              <h2 className="font-sans text-[15px] font-semibold text-text">自定义模块排版</h2>
              <p className="text-[12px] text-muted">
                勾选显示模块并调整上下顺序（已开启 <span className="num font-medium text-text">{enabledCount}</span> / {draft.length}）
              </p>
            </div>
          </div>
          <button
            type="button"
            aria-label="关闭排版抽屉"
            onClick={onClose}
            disabled={saving}
            className="flex h-8 w-8 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-2 overflow-y-auto px-5 py-4">
          {draft.map((mod, idx) => (
            <div
              key={mod.key}
              className={`flex items-center justify-between gap-3 rounded-row border px-3.5 py-2.5 transition-colors ${
                mod.enabled
                  ? "border-line bg-ground"
                  : "border-rule bg-right-pane/70 opacity-75"
              }`}
            >
              <label className="flex min-w-0 flex-1 cursor-pointer items-start gap-2.5">
                <input
                  type="checkbox"
                  checked={mod.enabled}
                  onChange={() => toggleModule(idx)}
                  className="mt-1 h-4 w-4 shrink-0"
                />
                <span className="min-w-0">
                  <span className="block text-[13px] font-medium text-text">{mod.title}</span>
                  {mod.description && (
                    <span className="mt-0.5 block text-[11px] text-muted">{mod.description}</span>
                  )}
                </span>
              </label>

              <div className="flex shrink-0 items-center gap-1">
                <button
                  type="button"
                  aria-label={`上移 ${mod.title}`}
                  disabled={idx === 0 || saving}
                  onClick={() => moveModule(idx, -1)}
                  className="flex h-7 w-7 items-center justify-center rounded-control border border-line bg-ground text-muted hover:border-control hover:text-text disabled:opacity-35"
                >
                  <ArrowUp size={13} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  aria-label={`下移 ${mod.title}`}
                  disabled={idx === draft.length - 1 || saving}
                  onClick={() => moveModule(idx, 1)}
                  className="flex h-7 w-7 items-center justify-center rounded-control border border-line bg-ground text-muted hover:border-control hover:text-text disabled:opacity-35"
                >
                  <ArrowDown size={13} aria-hidden="true" />
                </button>
              </div>
            </div>
          ))}
        </div>

        <div className="flex items-center justify-between gap-2 border-t border-rule bg-right-pane px-5 py-3.5">
          <button
            type="button"
            disabled={saving}
            onClick={handleReset}
            className="inline-flex h-8 items-center gap-1.5 rounded-control px-2.5 text-[12px] text-muted hover:bg-surface hover:text-text"
          >
            <RotateCcw size={13} aria-hidden="true" />
            恢复默认
          </button>
          <div className="flex items-center gap-2">
            <Button variant="secondary" className="!h-8 !min-h-8 !px-3 text-xs" disabled={saving} onClick={onClose}>
              取消
            </Button>
            <Button
              className="!h-8 !min-h-8 !px-3.5 text-xs"
              busy={saving}
              disabled={saving || enabledCount === 0}
              onClick={() => void onSave(draft)}
            >
              <Check size={13} aria-hidden="true" />
              保存排版
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
