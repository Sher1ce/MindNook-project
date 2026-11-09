import { useId, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  CircleHelp,
  RotateCcw,
  Sparkles,
  XCircle,
} from "lucide-react";
import type { LearningQuestion, LearningSubmitResult } from "../../api/types";
import {
  learningOptions,
  normalizeQuestionKind,
  QUESTION_TYPE_LABELS,
} from "../../utils/learning";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { MathText } from "../MathText";
import { LearningRemedyPanel } from "./LearningRemedyPanel";

function FeedbackBlock({
  title,
  children,
  tone,
}: {
  title: string;
  children: string;
  tone?: "warning";
}) {
  return (
    <div
      className={`mt-3 min-w-0 rounded-row border-l-2 bg-surface px-3 py-2.5 text-[13px] leading-6 ${
        tone === "warning" ? "border-warning" : "border-control"
      }`}
    >
      <p className={`text-[11px] font-medium ${tone === "warning" ? "text-warning" : "text-muted"}`}>
        {title}
      </p>
      <div className="mt-1 break-words">
        <MarkdownAnswer content={children} />
      </div>
    </div>
  );
}

export function LearningQuestionCard({
  question,
  index,
  result,
  submitting,
  error,
  onSubmit,
  onRetry,
  onAsk,
}: {
  question: LearningQuestion;
  index: number;
  result: LearningSubmitResult | null;
  submitting: boolean;
  error: string;
  onSubmit: (answer: string, usedHint: boolean, durationMs: number) => void;
  onRetry: () => void;
  onAsk: () => void;
}) {
  const kind = normalizeQuestionKind(question.type);
  const options = learningOptions(question);
  const useTextarea = kind === "short_answer" || kind === "calculation" || options.length === 0;
  const headingId = useId();
  const answerId = useId();
  const startedAt = useRef(Date.now());
  const [answer, setAnswer] = useState("");
  const [usedHint, setUsedHint] = useState(false);
  const locked = Boolean(result);
  const canSubmit = Boolean(answer.trim()) && !locked && !submitting;

  function submit() {
    if (!canSubmit) return;
    onSubmit(answer.trim(), usedHint, Math.max(0, Date.now() - startedAt.current));
  }

  function retry() {
    setAnswer("");
    setUsedHint(true);
    startedAt.current = Date.now();
    onRetry();
  }

  function ask() {
    setUsedHint(true);
    onAsk();
  }

  const resultTitle = result
    ? result.correct === true
      ? "回答正确"
      : result.correct === false
        ? "再想一想"
        : "已记录，等待批改"
    : "";
  const resultIcon = result
    ? result.correct === true
      ? <CheckCircle2 size={18} aria-hidden="true" className="shrink-0 text-positive" />
      : result.correct === false
        ? <XCircle size={18} aria-hidden="true" className="shrink-0 text-negative" />
        : <CircleHelp size={18} aria-hidden="true" className="shrink-0 text-warning" />
    : null;
  const feedbackText = result?.feedback ?? "";
  const reason = result?.reason?.trim() ?? "";
  const pitfall = result?.pitfall?.trim() ?? "";
  const showReason = Boolean(reason) && !feedbackText.includes(reason);
  const showPitfall = Boolean(pitfall) && !feedbackText.includes(pitfall);

  return (
    <section
      aria-labelledby={headingId}
      className="min-w-0 rounded-row border border-line bg-ground p-4 sm:p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 id={headingId} className="min-w-0 break-words text-sm font-medium leading-6 text-text">
          <span className="num mr-1.5 text-muted">{index + 1}.</span>
          <MathText content={question.stem} />
        </h3>
        <Badge>{QUESTION_TYPE_LABELS[kind]}</Badge>
      </div>

      <div className="mt-4">
        {useTextarea ? (
          <div>
            <label htmlFor={answerId} className="mb-1.5 block text-[13px] text-muted">
              你的答案
            </label>
            <textarea
              id={answerId}
              className="min-h-28 w-full"
              value={answer}
              disabled={locked || submitting}
              onChange={(event) => setAnswer(event.target.value)}
              placeholder="用自己的话写下思路和结论…"
              maxLength={8000}
            />
          </div>
        ) : (
          <div role="group" aria-label="选项" className="space-y-2">
            {options.map((option, optionIndex) => {
              const selected = answer === option.value;
              return (
                <button
                  key={`${option.key}-${optionIndex}`}
                  type="button"
                  aria-pressed={selected}
                  disabled={locked || submitting}
                  onClick={() => setAnswer(option.value)}
                  className={`flex min-h-11 w-full min-w-0 items-start gap-3 rounded-row border px-3.5 py-3 text-left text-sm transition-[border-color,background-color] duration-150 disabled:cursor-default ${
                    selected
                      ? "border-accent bg-surface text-text"
                      : "border-line bg-ground text-text hover:border-control disabled:hover:border-line"
                  }`}
                >
                  {kind === "single_choice" ? (
                    <span
                      aria-hidden="true"
                      className={`num flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-[12px] ${
                        selected
                          ? "border-accent bg-accent text-accent-ink"
                          : "border-control text-muted"
                      }`}
                    >
                      {String.fromCharCode(65 + optionIndex)}
                    </span>
                  ) : null}
                  <span className="min-w-0 flex-1 break-words leading-6">
                    <MathText content={option.text} />
                  </span>
                </button>
              );
            })}
            {!options.length && (
              <p className="text-[13px] text-muted">这道题暂时没有可选项，请稍后刷新。</p>
            )}
          </div>
        )}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {!result && (
          <Button busy={submitting} disabled={!canSubmit} onClick={submit}>
            提交
          </Button>
        )}
        {!result && !submitting && (
          <span className="text-[12px] text-muted">
            {answer.trim() ? "提交后查看判分与易错点" : "先作答，再提交"}
          </span>
        )}
        <Button variant="ghost" className="min-h-11 !px-3" onClick={ask}>
          <Sparkles size={15} aria-hidden="true" />
          请助教讲解
        </Button>
      </div>

      {error && (
        <p role="alert" className="mt-3 break-words rounded-row bg-surface px-3 py-2 text-[13px] text-negative">
          {error}
        </p>
      )}

      {result && (
        <div
          role="status"
          className="mt-4 min-w-0 rounded-row border border-line bg-ground p-4 animate-fade-up"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="flex items-center gap-2 text-sm font-medium text-text">
              {resultIcon}
              {resultTitle}
            </p>
            {result.correct === true && <Badge tone="positive">已答对</Badge>}
            {result.correct === false && <Badge tone="negative">可再试一次</Badge>}
            {result.correct === null && <Badge tone="warning">待批改</Badge>}
          </div>
          {result.feedback && (
            <div className="mt-2 break-words text-sm leading-6 text-text">
              <MathText content={result.feedback} />
            </div>
          )}
          {showReason && <FeedbackBlock title="判分依据">{reason}</FeedbackBlock>}
          {result.explanation && (
            <details className="mt-3 min-w-0 rounded-row bg-surface px-3 py-2.5">
              <summary className="flex min-h-11 cursor-pointer items-center text-[13px] font-medium text-accent">
                查看解析与参考答案
              </summary>
              <div className="mt-2 break-words">
                <MarkdownAnswer content={result.explanation} />
              </div>
            </details>
          )}
          {showPitfall && (
            <FeedbackBlock title="易错点" tone="warning">
              {pitfall}
            </FeedbackBlock>
          )}
          <LearningRemedyPanel remedy={result.remedy} />
          <div className="mt-4 flex flex-wrap gap-2">
            {result.correct === false && (
              <Button variant="secondary" className="min-h-11" onClick={retry}>
                <RotateCcw size={15} aria-hidden="true" />
                再试一次
              </Button>
            )}
            <Button variant="ghost" className="min-h-11" onClick={ask}>
              <Sparkles size={15} aria-hidden="true" />
              请助教讲解
            </Button>
          </div>
          {result.correct === false && (
            <p className="mt-2 flex items-start gap-1.5 text-[12px] text-muted">
              <AlertTriangle size={13} aria-hidden="true" className="mt-0.5 shrink-0" />
              再试时会标记为使用过提示，学习档案会区分独立作答。
            </p>
          )}
        </div>
      )}
    </section>
  );
}
