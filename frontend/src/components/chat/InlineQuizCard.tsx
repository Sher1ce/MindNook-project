import { useMemo, useState } from "react";
import { CheckCircle2, HelpCircle, RotateCcw, XCircle } from "lucide-react";
import { Button } from "../Button";
import { MarkdownAnswer } from "../MarkdownAnswer";

export interface InlineQuizQuestion {
  stem: string;
  options: string[];
  answer: string;
  explanation?: string;
}

export interface InlineQuizPayload {
  title?: string;
  questions: InlineQuizQuestion[];
}

function parseQuizPayload(source: string): InlineQuizPayload | null {
  try {
    const raw: unknown = JSON.parse(source.trim());
    if (!raw || typeof raw !== "object") return null;
    const obj = raw as { title?: unknown; questions?: unknown };
    if (!Array.isArray(obj.questions) || obj.questions.length === 0) return null;
    const questions = obj.questions.filter(
      (q): q is InlineQuizQuestion =>
        Boolean(q)
        && typeof q === "object"
        && typeof (q as InlineQuizQuestion).stem === "string"
        && Array.isArray((q as InlineQuizQuestion).options)
        && (q as InlineQuizQuestion).options.length > 0
        && (q as InlineQuizQuestion).options.every((opt) => typeof opt === "string" && opt.trim().length > 0)
        && typeof (q as InlineQuizQuestion).answer === "string"
        && ((q as InlineQuizQuestion).explanation === undefined || typeof (q as InlineQuizQuestion).explanation === "string"),
    );
    if (questions.length === 0) return null;
    return {
      title: typeof obj.title === "string" && obj.title.trim() ? obj.title.trim() : "阶段小测",
      questions,
    };
  } catch {
    return null;
  }
}

function extractOptionKey(option: string, index: number): string {
  const match = option.trim().match(/^([A-Ha-h])[.、:：\s]/);
  return match ? match[1].toUpperCase() : String.fromCharCode(65 + index);
}

function normalizeAnswerKey(answer: string, options: string[]): string {
  const trimmed = answer.trim();
  const prefix = trimmed.match(/^([A-Ha-h])(?:[.、:：\s]|$)/);
  if (prefix) return prefix[1].toUpperCase();
  const idx = options.findIndex((opt) => opt.trim() === trimmed);
  return idx >= 0 ? extractOptionKey(options[idx], idx) : trimmed.toUpperCase();
}

export function InlineQuizCard({ source }: { source: string }) {
  const payload = useMemo(() => parseQuizPayload(source), [source]);
  const [selected, setSelected] = useState<Record<number, string>>({});

  if (!payload) {
    return (
      <pre className="overflow-x-auto rounded-card border border-line bg-surface/50 p-3 text-xs">
        <code>{source}</code>
      </pre>
    );
  }

  const total = payload.questions.length;
  const answeredCount = Object.keys(selected).length;
  const correctCount = payload.questions.reduce((acc, q, idx) => {
    const chosen = selected[idx];
    if (!chosen) return acc;
    return chosen === normalizeAnswerKey(q.answer, q.options) ? acc + 1 : acc;
  }, 0);
  const allAnswered = answeredCount === total;

  return (
    <div
      role="region"
      aria-label={payload.title}
      className="my-4 overflow-hidden rounded-panel border border-source-border bg-ground"
    >
      <div className="flex items-center justify-between gap-3 border-b border-rule bg-right-pane px-4 py-3">
        <div className="flex min-w-0 items-center gap-2">
          <HelpCircle size={15} className="shrink-0 text-accent" aria-hidden="true" />
          <span className="truncate text-sm font-semibold text-text">{payload.title}</span>
        </div>
        <span className="num shrink-0 rounded-control bg-accent-soft px-2 py-0.5 font-mono text-xs font-medium text-accent-soft-ink">
          {correctCount}/{total}
        </span>
      </div>

      <div className="divide-y divide-line">
        {payload.questions.map((q, qIdx) => {
          const chosen = selected[qIdx];
          const answerKey = normalizeAnswerKey(q.answer, q.options);
          const isCorrect = chosen === answerKey;
          const isAnswered = chosen !== undefined;

          return (
            <div key={qIdx} className="space-y-2.5 px-4 py-3.5">
              <div className="flex items-start gap-1.5 text-sm font-medium leading-6 text-text">
                <span className="shrink-0 font-mono text-accent">{qIdx + 1}.</span>
                <div className="min-w-0 flex-1 [&_.markdown_p]:my-0">
                  <MarkdownAnswer content={q.stem} />
                </div>
              </div>

              <div className="space-y-1.5 pl-4">
                {q.options.map((opt, oIdx) => {
                  const optKey = extractOptionKey(opt, oIdx);
                  const isSelected = chosen === optKey;
                  const showRight = isAnswered && optKey === answerKey;
                  const showWrong = isAnswered && isSelected && !isCorrect;

                  return (
                    <button
                      key={oIdx}
                      type="button"
                      disabled={isAnswered}
                      onClick={() => setSelected((prev) => ({ ...prev, [qIdx]: optKey }))}
                      className={`flex w-full items-center gap-2.5 rounded-card border px-3 py-2 text-left text-xs transition-colors ${
                        showRight
                          ? "border-positive/45 bg-positive/10 text-text"
                          : showWrong
                            ? "border-cinnabar/45 bg-cinnabar-soft text-text"
                            : isSelected
                              ? "border-accent bg-accent-soft text-text"
                              : isAnswered
                                ? "border-rule bg-surface/30 text-muted"
                                : "border-line bg-ground text-text hover:border-accent/60 hover:bg-surface/50"
                      }`}
                    >
                      <span
                        className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-full border text-[10px] font-semibold ${
                          isSelected
                            ? showWrong
                              ? "border-cinnabar bg-cinnabar text-cinnabar-ink"
                              : "border-positive bg-positive text-accent-ink"
                            : showRight
                              ? "border-positive text-positive"
                              : "border-muted/50 text-muted"
                        }`}
                      >
                        {optKey}
                      </span>
                      <span className="min-w-0 flex-1 [&_.markdown_p]:my-0">
                        <MarkdownAnswer content={opt.replace(/^[A-Ha-h][.、:：\s]+/, "")} />
                      </span>
                    </button>
                  );
                })}
              </div>

              {isAnswered && (
                <div
                  className={`ml-4 rounded-row border px-3 py-2 text-xs leading-5 ${
                    isCorrect
                      ? "border-positive/30 bg-positive/5 text-text"
                      : "border-cinnabar/30 bg-cinnabar-soft text-text"
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-semibold">
                    {isCorrect ? (
                      <>
                        <CheckCircle2 size={13} className="text-positive" aria-hidden="true" />
                        <span className="text-positive">正确</span>
                      </>
                    ) : (
                      <>
                        <XCircle size={13} className="text-negative" aria-hidden="true" />
                        <span className="text-negative">需要订正</span>
                      </>
                    )}
                    <span className="ml-1 text-text">· 正确答案：{answerKey}</span>
                  </div>
                  {q.explanation && (
                    <div className="mt-1 text-muted [&_.markdown_p]:my-0">
                      <MarkdownAnswer content={q.explanation} />
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {allAnswered && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line bg-surface/40 px-4 py-3">
          <div className="flex items-baseline gap-2">
            <span
              className={`font-mono text-2xl font-bold ${
                correctCount === total ? "text-positive" : correctCount >= Math.ceil(total / 2) ? "text-accent" : "text-negative"
              }`}
            >
              {correctCount}/{total}
            </span>
            <span className="text-xs text-muted">已完成本组自测</span>
          </div>
          <Button variant="secondary" className="!h-8 !min-h-8 !px-3 text-xs" onClick={() => setSelected({})}>
            <RotateCcw size={13} aria-hidden="true" />
            重新练习
          </Button>
        </div>
      )}
    </div>
  );
}
