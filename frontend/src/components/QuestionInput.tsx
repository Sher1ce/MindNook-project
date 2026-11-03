import type { QuestionType, Option } from "../api/types";
import { Button } from "./Button";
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
  return type === "short_answer" ? (
    <textarea
      aria-label="你的答案"
      className="min-h-24 w-full"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      disabled={disabled}
      placeholder="写下你的答案…"
    />
  ) : (
    <div className="flex flex-wrap gap-2">
      {options.map((o) => (
        <Button
          key={o.key}
          disabled={disabled}
          variant="secondary"
          className={value === o.key ? "!border-indigo-600 !bg-indigo-50 !text-indigo-700 hover:!bg-indigo-100" : "hover:!border-indigo-300"}
          aria-pressed={value === o.key}
          onClick={() => onChange(o.key)}
        >
          <span aria-hidden="true" className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${value === o.key ? "border-indigo-600" : "border-slate-300"}`}>
            {value === o.key && <span className="h-2 w-2 rounded-full bg-indigo-600" />}
          </span>
          {o.key}. {o.text}
        </Button>
      ))}
    </div>
  );
}
