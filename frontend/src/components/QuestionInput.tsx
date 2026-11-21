import type { QuestionType, Option } from "../api/types";
import { useId } from "react";
export function QuestionInput({
  type,
  options,
  value,
  onChange,
  disabled,
}: {
  type: QuestionType;
  options: Option[];
  value: string;
  onChange: (answer: string) => void;
  disabled?: boolean;
}) {
  const name = useId();
  const resolvedOptions = type === "true_false" && !options.length
    ? [{ key: "true", text: "正确" }, { key: "false", text: "错误" }]
    : options;
  const twoShortOptions = resolvedOptions.length === 2
    && resolvedOptions.every((o) => o.text.trim().length <= 16);

  return type === "short_answer" || type === "calculation" ? (
    <textarea
      aria-label="你的答案"
      className="min-h-24 w-full"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      disabled={disabled}
      placeholder="写下你的答案…"
    />
  ) : (
    <div className={twoShortOptions ? "grid grid-cols-1 gap-3 sm:grid-cols-2" : "space-y-2.5"}>
      {resolvedOptions.map((o) => (
        <label
          key={o.key}
          className={`flex items-start gap-3 rounded-xl border px-4 py-3 text-sm transition-colors ${disabled ? "cursor-default" : "cursor-pointer hover:border-control hover:bg-surface/60"} ${value === o.key ? "border-accent bg-surface font-medium text-text" : "border-line bg-ground text-text"}`}
        >
          <input type="radio" name={name} value={o.key} checked={value === o.key} disabled={disabled} onChange={() => onChange(o.key)} className="mt-1 shrink-0" />
          <span className="min-w-0 whitespace-pre-wrap break-words">{type === "true_false" ? o.text : `${o.key}. ${o.text}`}</span>
        </label>
      ))}
    </div>
  );
}
