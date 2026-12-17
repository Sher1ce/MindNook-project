import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, RefreshCw } from "lucide-react";
import type { AvailableModelsOut } from "../api/types";

interface ModelSelectInputProps {
  id?: string;
  value: string;
  onChange: (value: string) => void;
  models: string[];
  probeSource?: AvailableModelsOut["source"];
  probing?: boolean;
  onRefresh?: () => void;
  placeholder?: string;
  disabled?: boolean;
  maxLength?: number;
  ariaDescribedBy?: string;
  roleHint?: "main" | "fast" | "vision";
}

function modelTag(modelId: string, roleHint?: "main" | "fast" | "vision"): string | null {
  const lower = modelId.toLowerCase();
  if (lower.includes("vision") || lower.includes("vl") || lower.includes("4o") || lower.includes("gemini") || lower.includes("claude-3") || lower.includes("claude-4")) {
    return roleHint === "vision" ? "推荐识图" : "多模态";
  }
  if (lower.includes("reasoner") || lower.includes("r1") || lower.includes("o1") || lower.includes("o3")) {
    return "深度推理";
  }
  if (lower.includes("flash") || lower.includes("mini") || lower.includes("lite") || lower.includes("haiku")) {
    return roleHint === "fast" ? "推荐轻量" : "轻量";
  }
  return null;
}

/**
 * 可下拉选择 + 可自由手输的模型输入框：
 * - 数据源来自 GET /api/system/available-models
 * - 显式关闭浏览器自动填充，避免弹出密码管理器提示框
 */
export function ModelSelectInput({
  id,
  value,
  onChange,
  models,
  probeSource,
  probing = false,
  onRefresh,
  placeholder,
  disabled = false,
  maxLength = 120,
  ariaDescribedBy,
  roleHint,
}: ModelSelectInputProps) {
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const rootRef = useRef<HTMLDivElement>(null);
  const listboxId = useId();

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && !rootRef.current?.contains(event.target)) {
        setOpen(false);
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [open]);

  const options = useMemo(() => {
    const unique = Array.from(new Set(models.map((m) => m.trim()).filter(Boolean)));
    const q = value.trim().toLowerCase();
    if (!q) return unique;
    const exactOrContains = unique.filter((m) => m.toLowerCase().includes(q));
    return exactOrContains.length > 0 ? exactOrContains : unique;
  }, [models, value]);

  useEffect(() => {
    if (!open) setActiveIndex(-1);
  }, [open]);

  const sourceHint =
    probeSource === "key_probe"
      ? `已拉取 ${models.length} 个可用模型`
      : models.length > 0
        ? `当前可用 ${models.length} 个模型，也可直接输入`
        : "可直接输入任意模型 ID";

  return (
    <div ref={rootRef} className="relative min-w-0 w-full">
      <div className="relative flex items-center">
        <input
          id={id}
          type="text"
          role="combobox"
          aria-expanded={open}
          aria-controls={listboxId}
          aria-autocomplete="list"
          aria-describedby={ariaDescribedBy}
          autoComplete="off"
          autoCorrect="off"
          autoCapitalize="off"
          spellCheck={false}
          data-lpignore="true"
          data-1p-ignore="true"
          data-form-type="other"
          maxLength={maxLength}
          disabled={disabled}
          value={value}
          placeholder={placeholder}
          onFocus={() => setOpen(true)}
          onChange={(event) => {
            onChange(event.target.value);
            if (!open) setOpen(true);
            setActiveIndex(-1);
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown") {
              event.preventDefault();
              if (!open) {
                setOpen(true);
                setActiveIndex(0);
              } else if (options.length > 0) {
                setActiveIndex((idx) => (idx + 1) % options.length);
              }
            } else if (event.key === "ArrowUp") {
              event.preventDefault();
              if (open && options.length > 0) {
                setActiveIndex((idx) => (idx <= 0 ? options.length - 1 : idx - 1));
              }
            } else if (event.key === "Enter" && open && activeIndex >= 0 && options[activeIndex]) {
              event.preventDefault();
              onChange(options[activeIndex]);
              setOpen(false);
            } else if (event.key === "Escape" && open) {
              event.preventDefault();
              setOpen(false);
            }
          }}
          className="h-9 w-full min-w-0 pr-14 text-sm"
        />
        <div className="absolute right-1 flex items-center gap-0.5">
          {onRefresh && (
            <button
              type="button"
              disabled={disabled || probing}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => {
                onRefresh();
                setOpen(true);
              }}
              title="重新拉取可用模型列表"
              aria-label="刷新模型列表"
              className="inline-flex h-7 w-7 items-center justify-center rounded-control text-muted transition-colors hover:bg-surface hover:text-text disabled:opacity-40"
            >
              <RefreshCw size={12} className={probing ? "animate-spin" : ""} aria-hidden="true" />
            </button>
          )}
          <button
            type="button"
            disabled={disabled}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => setOpen((prev) => !prev)}
            aria-label={open ? "收起模型列表" : "展开模型列表"}
            className="inline-flex h-7 w-7 items-center justify-center rounded-control text-muted transition-colors hover:bg-surface hover:text-text disabled:opacity-40"
          >
            <ChevronDown size={13} className={`transition-transform ${open ? "rotate-180" : ""}`} aria-hidden="true" />
          </button>
        </div>
      </div>

      {open && !disabled && (
        <div
          id={listboxId}
          role="listbox"
          className="animate-popover-down absolute left-0 right-0 top-full z-40 mt-1 overflow-hidden rounded-control border border-line bg-ground text-text shadow-float"
        >
          <div className="flex items-center justify-between border-b border-rule bg-surface/65 px-2.5 py-1.5 text-[11px] text-muted">
            <span className="truncate">{sourceHint}</span>
            {probing && <span className="shrink-0 text-accent">拉取中…</span>}
          </div>
          <div className="max-h-52 overflow-y-auto p-1">
            {options.length === 0 ? (
              <p className="px-2 py-2.5 text-center text-[12px] text-muted">
                暂无候选列表，直接输入模型 ID 保存即可。
              </p>
            ) : (
              options.map((modelId, idx) => {
                const selected = modelId === value.trim();
                const highlighted = idx === activeIndex;
                const tag = modelTag(modelId, roleHint);
                return (
                  <button
                    key={modelId}
                    type="button"
                    role="option"
                    aria-selected={selected}
                    onMouseDown={(event) => event.preventDefault()}
                    onMouseEnter={() => setActiveIndex(idx)}
                    onClick={() => {
                      onChange(modelId);
                      setOpen(false);
                    }}
                    className={`flex w-full items-center justify-between gap-2 rounded-[6px] px-2.5 py-1.5 text-left text-[12.5px] transition-colors ${
                      selected
                        ? "bg-[var(--sidebar-active)] font-semibold text-[var(--sidebar-active-text)]"
                        : highlighted
                          ? "bg-surface text-text"
                          : "text-text hover:bg-surface"
                    }`}
                  >
                    <span className="flex min-w-0 items-center gap-1.5">
                      <span className="truncate">{modelId}</span>
                      {selected && <Check size={12} className="shrink-0 text-accent" aria-hidden="true" />}
                    </span>
                    {tag && (
                      <span className="shrink-0 rounded bg-surface px-1.5 py-0.5 text-[10.5px] text-muted">
                        {tag}
                      </span>
                    )}
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
