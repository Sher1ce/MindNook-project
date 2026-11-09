import { Globe } from "lucide-react";
import { CHAT_WEB_MODES, type ChatWebMode } from "../utils/research";

/** 对话页的联网模式三档：资料答疑 / 联网补充 / 自动。全部使用主题 token，五套皮肤一致。 */
export function WebModeSelect({
  value,
  onChange,
  disabled = false,
}: {
  value: ChatWebMode;
  onChange: (mode: ChatWebMode) => void;
  disabled?: boolean;
}) {
  const active = CHAT_WEB_MODES.find((item) => item.value === value) ?? CHAT_WEB_MODES[0];
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
      <span id="chat-web-label" className="flex shrink-0 items-center gap-1.5 text-[13px] text-muted">
        <Globe size={14} aria-hidden="true" />
        联网模式
      </span>
      <div
        role="group"
        aria-labelledby="chat-web-label"
        className="flex flex-wrap gap-1 rounded-control border border-line bg-surface p-1"
      >
        {CHAT_WEB_MODES.map((item) => (
          <button
            key={item.value}
            type="button"
            aria-pressed={value === item.value}
            disabled={disabled}
            onClick={() => onChange(item.value)}
            className={`rounded-control px-3 py-1 text-[13px] transition-[transform,background-color,border-color,color] duration-150 ease-out active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 disabled:active:scale-100 ${
              value === item.value
                ? "bg-active font-medium text-text"
                : "text-muted hover:text-text"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>
      <p className="min-w-0 text-[13px] text-muted">{active.hint}</p>
    </div>
  );
}
