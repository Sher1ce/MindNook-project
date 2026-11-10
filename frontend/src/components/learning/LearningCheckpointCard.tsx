import { useId, useRef } from "react";
import { CheckCircle2, CircleHelp, Lightbulb } from "lucide-react";
import { api, ApiError } from "../../api/client";
import type { LearningCheckpoint, LearningCheckpointResult } from "../../api/types";
import { learningOptions } from "../../utils/learning";
import { Button } from "../Button";
import { MathText } from "../MathText";

/** 由学习页按块和下标持有，卡片卸载或切换讲解档位时仍保留。 */
export interface CheckpointState {
  answer?: string;
  busy?: boolean;
  error?: string;
  result?: LearningCheckpointResult | null;
  hints?: string[];
  showHint?: boolean;
  skipped?: boolean;
}

export function LearningCheckpointCard({ blockId, checkpoint, state, onChange }: {
  blockId: string;
  checkpoint: LearningCheckpoint;
  state: CheckpointState;
  onChange: (patch: Partial<CheckpointState>) => void;
}) {
  const headingId = useId();
  const answerId = useId();
  const hintId = useId();
  const continuation = useRef<HTMLDivElement>(null);
  const pending = useRef(false);
  const { answer = "", busy = false, error = "", result, hints = [], showHint = false, skipped = false } = state;
  // 需要解释原因的问句仍用文字作答，避免用是非选项代替推理。
  const judgment = /判断(?:正误|题|一下|：|:)|是否|对(?:不对|吗)|正确吗|错误吗|成立吗|[（(]对[\/／、错]+[）)]/.test(checkpoint.prompt)
    && !/为什么|为何|原因|解释|说明|怎样|如何/.test(checkpoint.prompt);
  const options = learningOptions({ id: checkpoint.id, stem: checkpoint.prompt, type: judgment ? "true_false" : "single_choice", options: checkpoint.options });
  const correct = result?.correct === true;
  const wrong = result?.correct === false;
  const visibleHints = [...new Set([
    ...(checkpoint.hint?.trim() ? [checkpoint.hint.trim()] : []),
    ...hints,
    ...(result?.hint?.trim() ? [result.hint.trim()] : []),
  ])];

  async function submit() {
    if (!answer.trim() || pending.current || busy || correct) return;
    pending.current = true;
    onChange({ busy: true, error: "", skipped: false });
    try {
      const next = await api.learningCheckpointAnswer(blockId, checkpoint.id, answer.trim());
      onChange({
        result: next,
        showHint: next.correct === false,
        hints: next.hint?.trim() ? [...new Set([...hints, next.hint.trim()])] : hints,
      });
    } catch (cause) {
      onChange({ error: cause instanceof ApiError && [404, 405, 501].includes(cause.status)
        ? "检查服务暂未就绪，可以跳过，稍后再试。"
        : cause instanceof Error ? cause.message : "提交失败，请重试，也可以先继续阅读。" });
    } finally {
      pending.current = false;
      onChange({ busy: false });
    }
  }

  function continueReading() {
    const marker = continuation.current;
    const next = marker?.nextElementSibling;
    if (next instanceof HTMLElement) {
      if (!next.hasAttribute("tabindex")) next.tabIndex = -1;
      next.focus({ preventScroll: true });
      next.scrollIntoView({ block: "nearest" });
    } else {
      marker?.focus({ preventScroll: true });
      marker?.scrollIntoView({ block: "nearest" });
    }
  }

  return (
    <>
      <section aria-labelledby={headingId} aria-busy={busy || undefined} className="my-4 min-w-0 rounded-row border border-control bg-surface p-3 sm:p-4">
        <h3 id={headingId} className="!m-0 flex items-start gap-2 !text-sm !font-medium !leading-6 text-text">
          <CircleHelp size={16} aria-hidden="true" className="mt-1 shrink-0 text-muted" />
          <span className="min-w-0 break-words [overflow-wrap:anywhere]"><MathText content={checkpoint.prompt} /></span>
        </h3>
        {skipped && <p className="!my-1 text-sm text-muted">已跳过，可随时补答</p>}
        <form onSubmit={(event) => { event.preventDefault(); void submit(); }} className="mt-2 flex min-w-0 flex-wrap items-center gap-2">
          {options.length ? (
            <fieldset disabled={busy || correct} className="flex min-w-0 flex-1 flex-wrap gap-2">
              <legend className="sr-only">选择你的答案</legend>
              {options.map((option) => (
                <label key={option.key} className={`flex min-h-11 min-w-0 cursor-pointer items-center gap-2 rounded-control border bg-ground px-3 py-2 text-sm ${answer === option.value ? "border-accent" : "border-line"}`}>
                  <input type="radio" name={answerId} value={option.value} checked={answer === option.value} onChange={() => onChange({ answer: option.value })} className="shrink-0" />
                  <span className="min-w-0 break-words [overflow-wrap:anywhere]"><MathText content={option.text} /></span>
                </label>
              ))}
            </fieldset>
          ) : (
            <>
              <label htmlFor={answerId} className="sr-only">用自己的话回答</label>
              <input id={answerId} value={answer} onChange={(event) => onChange({ answer: event.target.value })} disabled={busy || correct} maxLength={8000} placeholder="写下你的理解…" autoComplete="off" className="min-h-11 w-full min-w-0 !text-base sm:w-auto sm:flex-1" />
            </>
          )}
          {correct ? (
            <Button className="min-h-11" onClick={continueReading}>继续</Button>
          ) : (
            <>
              <Button type="submit" className="min-h-11" busy={busy} disabled={!answer.trim()}>{busy ? "检查中…" : result ? "重新提交" : "提交"}</Button>
              <Button variant="ghost" className="min-h-11" onClick={() => { onChange({ skipped: true }); continueReading(); }}>跳过</Button>
            </>
          )}
          {!correct && <Button variant="ghost" className="min-h-11" aria-controls={hintId} aria-expanded={showHint} onClick={() => onChange({ showHint: !showHint })}>
            <Lightbulb size={16} aria-hidden="true" />{showHint ? "收起提示" : "看看提示"}
          </Button>}
        </form>
        {error && <div role="alert" className="mt-2 break-words text-sm text-negative">{error}</div>}
        {result && (
          <div role="status" className={`mt-2 min-w-0 rounded-row p-3 ${correct ? "badge-positive" : wrong ? "badge-warning" : "bg-ground text-muted"}`}>
            <div className="flex items-center gap-2 text-sm font-medium">
              {correct ? <CheckCircle2 size={16} aria-hidden="true" /> : <CircleHelp size={16} aria-hidden="true" />}
              {correct ? "理解到位" : wrong ? "再想想" : "已提交，暂未返回判定"}
            </div>
            {result.feedback && <div className="mt-1 break-words text-sm leading-6 [overflow-wrap:anywhere]"><MathText content={result.feedback} /></div>}
          </div>
        )}
        {showHint && !correct && <div id={hintId} className="mt-2 break-words rounded-row bg-ground p-3 text-sm leading-6 text-text [overflow-wrap:anywhere]">
          <span className="font-medium">提示：</span>
          {visibleHints.length ? visibleHints.map((hint, index) => <div key={hint} className={index ? "mt-2" : ""}><MathText content={hint} /></div>) : "暂时没有提示，可以回看上一段讲义，或向助教提问。"}
        </div>}
      </section>
      <div ref={continuation} tabIndex={-1} aria-label="继续阅读讲义" />
    </>
  );
}
