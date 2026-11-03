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
          variant={value === o.key ? "primary" : "secondary"}
          aria-pressed={value === o.key}
          onClick={() => onChange(o.key)}
        >
          {o.key}. {o.text}
        </Button>
      ))}
    </div>
  );
}
