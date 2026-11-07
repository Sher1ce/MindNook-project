import { Info } from "lucide-react";
import type { ResearchMode } from "../api/types";
import { CHAT_MODES, effectiveChatMode } from "../utils/research";

export function AnswerModeSelect({
  value,
  scopeCount,
  onChange,
  disabled = false,
}: {
  value: ResearchMode;
  scopeCount: number;
  onChange: (mode: ResearchMode) => void;
  disabled?: boolean;
}) {
  const effective = effectiveChatMode(value, scopeCount);
  const active = CHAT_MODES.find((item) => item.value === value) ?? CHAT_MODES[0];
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
      <span id="chat-mode-label" className="shrink-0 text-[13px] text-muted">回答模式</span>
      <div
        role="group"
        aria-labelledby="chat-mode-label"
        className="flex flex-wrap gap-1 rounded-control border border-line bg-surface p-1"
      >
        {CHAT_MODES.map((item) => (
          <button
            key={item.value}
            type="button"
            aria-pressed={value === item.value}
            disabled={disabled}
            onClick={() => onChange(item.value)}
            className={`rounded-control px-3 py-1 text-[13px] transition-[transform,background-color,border-color,color] duration-150 ease-out active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 disabled:active:scale-100 ${
              value === item.value
                ? "bg-[#efefed] font-medium text-text"
                : "text-muted hover:text-text"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>
      <p className="min-w-0 text-[13px] text-muted">{active.hint}</p>
      {effective === "material" && (
        <span role="status" className="inline-flex shrink-0 items-center gap-1 text-[13px] text-accent">
          <Info size={14} aria-hidden="true" />
          当前按资料答疑回答
        </span>
      )}
    </div>
  );
}
