import { Check, X } from "lucide-react";
import type { Option, QuestionType } from "../api/types";
import { useId } from "react";
import { MathText } from "./MathText";

export interface QuestionInputFeedback {
  selected: string;
  correctAnswer: string;
  checked: boolean;
}

function normalizeToken(text: string): string {
  return text.trim().replace(/\s+/g, "").toLowerCase();
}

function tfCanonical(text: string): string {
  const normalized = normalizeToken(text);
  if (["true", "t", "对", "正确", "√", "yes"].includes(normalized)) return "true";
  if (["false", "f", "错", "错误", "×", "no"].includes(normalized)) return "false";
  return normalized;
}

function parseMultiKeys(raw: string, options: Option[]): Set<string> {
  const trimmed = raw.trim();
  if (!trimmed) return new Set();
  const parts = trimmed.split(/[\s,，、;；]+/).filter(Boolean).map(normalizeToken);
  const optionKeys = options.map((option) => normalizeToken(option.key));
  if (parts.length === 1 && optionKeys.every((key) => key.length === 1) && parts[0].length > 1) {
    return new Set(parts[0].split(""));
  }
  return new Set(parts);
}

function optionMatches(option: Option, target: string, options: Option[], isMulti: boolean, isTrueFalse: boolean): boolean {
  if (!target.trim()) return false;
  if (isMulti) {
    return parseMultiKeys(target, options).has(normalizeToken(option.key));
  }
  if (isTrueFalse) {
    const targetCanonical = tfCanonical(target);
    return tfCanonical(option.key) === targetCanonical || tfCanonical(option.text) === targetCanonical;
  }
  const normalizedTarget = normalizeToken(target);
  if (normalizeToken(option.key) === normalizedTarget) return true;
  const anyKeyMatches = options.some((entry) => normalizeToken(entry.key) === normalizedTarget);
  return !anyKeyMatches && normalizeToken(option.text) === normalizedTarget;
}

export function QuestionInput({
  type,
  options,
  value,
  onChange,
  disabled,
  compactKeys = false,
  feedbackState,
}: {
  type: QuestionType | "multiple_choice";
  options: Option[];
  value: string;
  onChange: (answer: string) => void;
  disabled?: boolean;
  compactKeys?: boolean;
  feedbackState?: QuestionInputFeedback;
}) {
  const name = useId();
  const isTrueFalse = type === "true_false";
  const isMulti = type === "multiple_choice";
  const isTextInput = type === "short_answer" || type === "calculation";
  const resolvedOptions = isTrueFalse && !options.length
    ? [{ key: "true", text: "正确" }, { key: "false", text: "错误" }]
    : options;

  if (isTextInput || !resolvedOptions.length) {
    const checked = Boolean(feedbackState?.checked);
    return (
      <textarea
        aria-label="你的答案"
        className={
          compactKeys
            ? `min-h-24 w-full rounded-row border px-3.5 py-2.5 text-sm leading-relaxed text-text placeholder:text-muted focus:border-accent focus:outline-none ${
                checked ? "border-control bg-surface/50" : "border-control bg-ground"
              }`
            : "min-h-24 w-full"
        }
        value={value}
        onChange={(e) => onChange(e.target.value)}
        disabled={disabled}
        placeholder={compactKeys ? "请输入你的作答内容…" : "写下你的答案…"}
      />
    );
  }

  function handleSelect(optionKey: string) {
    if (disabled) return;
    if (!isMulti) {
      onChange(optionKey);
      return;
    }
    const current = parseMultiKeys(value, resolvedOptions);
    const keyToken = normalizeToken(optionKey);
    if (current.has(keyToken)) current.delete(keyToken);
    else current.add(keyToken);
    const ordered = resolvedOptions.filter((entry) => current.has(normalizeToken(entry.key))).map((entry) => entry.key);
    const singleCharKeys = resolvedOptions.every((entry) => entry.key.trim().length === 1);
    onChange(ordered.join(singleCharKeys ? "" : ","));
  }

  if (compactKeys) {
    const gridClass = isTrueFalse || resolvedOptions.length <= 2
      ? "grid grid-cols-2 gap-2.5"
      : resolvedOptions.length === 3
        ? "grid grid-cols-3 gap-2.5"
        : "grid grid-cols-2 gap-2.5 sm:grid-cols-4";
    const checked = Boolean(feedbackState?.checked);
    const activeValue = checked ? feedbackState!.selected : value;

    return (
      <div role={isMulti ? "group" : "radiogroup"} aria-label={isTrueFalse ? "判断选项" : "备选项"} className={gridClass}>
        {resolvedOptions.map((option) => {
          const isSelected = optionMatches(option, activeValue, resolvedOptions, isMulti, isTrueFalse);
          const isCorrect = checked && optionMatches(option, feedbackState!.correctAnswer, resolvedOptions, isMulti, isTrueFalse);
          const isWrongSelected = checked && isSelected && !isCorrect;

          let toneClass = "border-control bg-ground text-text";
          if (checked) {
            if (isCorrect) toneClass = "border-positive badge-positive font-semibold";
            else if (isWrongSelected) toneClass = "border-negative badge-negative font-semibold";
            else toneClass = "border-line bg-surface/60 text-muted";
          } else if (isSelected) {
            toneClass = "border-accent bg-accent font-semibold text-accent-ink";
          } else if (!disabled) {
            toneClass = "border-control bg-ground text-text hover:border-accent hover:bg-surface";
          }

          return (
            <button
              key={option.key}
              type="button"
              role={isMulti ? "checkbox" : "radio"}
              aria-checked={isSelected}
              aria-label={isTrueFalse ? option.text : `选项 ${option.key}: ${option.text}`}
              disabled={disabled}
              onClick={() => handleSelect(option.key)}
              className={`inline-flex min-h-11 items-center justify-center gap-1.5 rounded-control border px-3 py-2.5 text-sm transition-[transform,background-color,border-color,color] duration-150 ease-out active:scale-[0.98] disabled:cursor-default disabled:active:scale-100 ${toneClass}`}
            >
              <span className={isTrueFalse ? "font-medium" : "num text-base font-semibold"}>
                {isTrueFalse ? option.text : option.key}
              </span>
              {checked && isCorrect && <Check size={15} className="shrink-0" aria-hidden="true" />}
              {checked && isWrongSelected && <X size={15} className="shrink-0" aria-hidden="true" />}
            </button>
          );
        })}
      </div>
    );
  }

  const twoShortOptions = resolvedOptions.length === 2
    && resolvedOptions.every((o) => o.text.trim().length <= 16);
  const checked = Boolean(feedbackState?.checked);
  const activeValue = checked ? feedbackState!.selected : value;

  return (
    <div className={twoShortOptions ? "grid grid-cols-1 gap-3 sm:grid-cols-2" : "space-y-2.5"}>
      {resolvedOptions.map((o) => {
        const isSelected = optionMatches(o, activeValue, resolvedOptions, isMulti, isTrueFalse);
        const isCorrect = checked && optionMatches(o, feedbackState!.correctAnswer, resolvedOptions, isMulti, isTrueFalse);
        const isWrongSelected = checked && isSelected && !isCorrect;
        let cardClass = "border-line bg-ground text-text";
        if (checked) {
          if (isCorrect) cardClass = "border-positive badge-positive font-medium";
          else if (isWrongSelected) cardClass = "border-negative badge-negative font-medium";
        } else if (isSelected) {
          cardClass = "border-accent bg-surface font-medium text-text";
        }

        return (
          <label
            key={o.key}
            className={`flex items-start gap-3 rounded-xl border px-4 py-3 text-sm transition-colors ${disabled ? "cursor-default" : "cursor-pointer hover:border-control hover:bg-surface/60"} ${cardClass}`}
          >
            <input
              type={isMulti ? "checkbox" : "radio"}
              name={name}
              value={o.key}
              checked={isSelected}
              disabled={disabled}
              onChange={() => handleSelect(o.key)}
              className="mt-1 shrink-0"
            />
            {isTrueFalse ? (
              <span className="min-w-0 flex-1 whitespace-pre-wrap break-words leading-relaxed"><MathText content={o.text} /></span>
            ) : (
              <span className="flex min-w-0 flex-1 items-baseline gap-1.5 leading-relaxed">
                <span className="num shrink-0 font-medium text-muted">{o.key}. </span>
                <span className="min-w-0 flex-1 whitespace-pre-wrap break-words"><MathText content={o.text} /></span>
              </span>
            )}
          </label>
        );
      })}
    </div>
  );
}
