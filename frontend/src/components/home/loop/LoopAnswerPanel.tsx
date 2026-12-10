import { useRef, type KeyboardEvent } from "react";
import { Check as CheckIcon } from "lucide-react";
import type { QuickReviewQuestion as Check } from "../../../api/client";
import { Button } from "../../Button";
import { MarkdownAnswer } from "../../MarkdownAnswer";

interface LoopAnswerPanelProps {
  headingId: string;
  check: Check;
  answer: string;
  onAnswerChange: (value: string) => void;
  selfReportedGuess: boolean;
  onGuessChange: (value: boolean) => void;
  busy: boolean;
  onSubmit: () => void;
  onBack: () => void;
}

/** 作答态：WAI-ARIA radiogroup 键盘导航（方向键/Home/End）+ 无干扰动效 + self_reported_guess 标记。 */
export function LoopAnswerPanel({
  headingId,
  check,
  answer,
  onAnswerChange,
  selfReportedGuess,
  onGuessChange,
  busy,
  onSubmit,
  onBack,
}: LoopAnswerPanelProps) {
  const optionRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const compactOptions = check.options.length >= 2 && check.options.every((o) => o.text.trim().length <= 14);
  const selectedIndex = check.options.findIndex((o) => o.key.trim().toUpperCase() === answer.trim().toUpperCase());

  function handleRadioKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (busy || !check.options.length) return;
    let nextIndex = -1;
    if (event.key === "ArrowDown" || event.key === "ArrowRight") {
      nextIndex = (index + 1) % check.options.length;
    } else if (event.key === "ArrowUp" || event.key === "ArrowLeft") {
      nextIndex = (index - 1 + check.options.length) % check.options.length;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else if (event.key === "End") {
      nextIndex = check.options.length - 1;
    }
    if (nextIndex < 0) return;
    event.preventDefault();
    const targetOption = check.options[nextIndex];
    if (!targetOption) return;
    onAnswerChange(targetOption.key);
    optionRefs.current[nextIndex]?.focus();
  }

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
      className="mt-2.5 min-w-0 space-y-2.5"
    >
      {(check.knowledge_point_name || (check.independent_count ?? 0) > 0) && (
        <div className="flex flex-wrap items-center gap-2 text-[12px] text-muted">
          {check.knowledge_point_name && (
            <span className="rounded-control border border-line bg-surface px-2 py-0.5 text-text">
              {check.knowledge_point_name}
            </span>
          )}
          {(check.independent_count ?? 0) > 0 && (
            <span className="tabular-nums">已独立做对 {check.independent_count} 次</span>
          )}
        </div>
      )}

      <div className="min-w-0 text-sm text-text [&_p]:my-1">
        <MarkdownAnswer content={check.stem} />
      </div>

      {check.options.length > 0 ? (
        <div
          role="radiogroup"
          aria-label="快测选项"
          className={compactOptions ? "grid grid-cols-2 gap-1.5 sm:grid-cols-4" : "space-y-1.5"}
        >
          {check.options.map((o, idx) => {
            const selected = answer.trim().toUpperCase() === o.key.trim().toUpperCase();
            const isTabTarget = selected || (selectedIndex === -1 && idx === 0);
            return (
              <button
                key={o.key}
                ref={(el) => { optionRefs.current[idx] = el; }}
                type="button"
                role="radio"
                aria-checked={selected}
                tabIndex={isTabTarget ? 0 : -1}
                disabled={busy}
                onClick={() => onAnswerChange(o.key)}
                onKeyDown={(e) => handleRadioKeyDown(e, idx)}
                className={`flex min-w-0 items-start gap-2 break-words rounded-control border px-2.5 py-2 text-left text-[13px] transition-colors duration-100 disabled:cursor-not-allowed disabled:opacity-60 ${
                  selected
                    ? "border-accent bg-active font-medium text-text"
                    : "border-line bg-canvas text-text hover:border-control hover:bg-surface"
                }`}
              >
                <span
                  className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
                    selected ? "border-accent bg-accent text-accent-ink" : "border-control bg-transparent"
                  }`}
                  aria-hidden="true"
                >
                  {selected && <CheckIcon size={10} strokeWidth={2.75} />}
                </span>
                <span className="min-w-0 flex-1 break-words">{o.key}. {o.text}</span>
              </button>
            );
          })}
        </div>
      ) : (
        <div>
          <label htmlFor={`${headingId}-answer`} className="mb-1 block text-[13px] text-muted">你的答案</label>
          <textarea
            id={`${headingId}-answer`}
            rows={2}
            maxLength={2000}
            disabled={busy}
            value={answer}
            onChange={(e) => onAnswerChange(e.target.value)}
            placeholder="请输入你的答案…"
            className="w-full min-w-0 rounded-control border border-control bg-ground px-3 py-2 text-base text-text focus:border-accent"
          />
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 pt-0.5">
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" busy={busy} disabled={!answer.trim()}>
            提交快测
          </Button>
          <Button variant="ghost" disabled={busy} onClick={onBack}>
            返回复习列表
          </Button>
        </div>

        <label className="inline-flex min-h-8 cursor-pointer items-center gap-1.5 text-[13px] text-muted hover:text-text">
          <input
            type="checkbox"
            checked={selfReportedGuess}
            disabled={busy}
            onChange={(e) => onGuessChange(e.target.checked)}
            className="h-4 w-4 accent-accent"
          />
          <span>我有点靠猜的</span>
          <span className="sr-only">勾选后本次不计入独立掌握，仅作诚实记录</span>
        </label>
      </div>
    </form>
  );
}
