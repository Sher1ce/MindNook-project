import { useId, useRef, useState } from "react";
import { CheckCircle2, CircleHelp, Pause, XCircle } from "lucide-react";
import { api, ApiError } from "../../api/client";
import type { LearningCheckpoint, LearningCheckpointResult } from "../../api/types";
import { learningOptions } from "../../utils/learning";
import { Button } from "../Button";
import { MathText } from "../MathText";

export function LearningCheckpointCard({ blockId, checkpoint }: {
  blockId: string;
  checkpoint: LearningCheckpoint;
}) {
  const headingId = useId();
  const answerId = useId();
  const continuation = useRef<HTMLDivElement>(null);
  const pending = useRef(false);
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<LearningCheckpointResult | null>(null);
  const [showHint, setShowHint] = useState(false);
  const [skipped, setSkipped] = useState(false);
  const options = learningOptions({ id: checkpoint.id, stem: checkpoint.prompt, type: "single_choice", options: checkpoint.options });
  const correct = result?.correct === true;
  const hint = result?.hint?.trim() || checkpoint.hint?.trim();

  async function submit() {
    if (!answer.trim() || pending.current || correct) return;
    pending.current = true;
    setBusy(true);
    setError("");
    setResult(null);
    setSkipped(false);
    try {
      setResult(await api.learningCheckpointAnswer(blockId, checkpoint.id, answer.trim()));
    } catch (cause) {
      setError(cause instanceof ApiError && [404, 405, 501].includes(cause.status)
        ? "检查服务暂未就绪，可以跳过，稍后再试。"
        : cause instanceof Error ? cause.message : "提交失败，请重试，也可以先继续阅读。");
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  function continueReading() {
    continuation.current?.focus({ preventScroll: true });
    continuation.current?.scrollIntoView({ block: "nearest" });
  }

  return (
    <>
      <section aria-labelledby={headingId} className="my-6 min-w-0 rounded-row border border-control bg-surface p-4 sm:p-5">
        <h3 id={headingId} className="!m-0 flex flex-wrap items-center gap-2 !text-base !font-medium text-text">
          <Pause size={16} aria-hidden="true" className="shrink-0 text-muted" />
          先停一下
          {skipped && <span className="text-sm font-normal text-muted">已跳过，可随时补答</span>}
        </h3>
        <div className="mt-3 break-words text-base leading-6 text-text"><MathText content={checkpoint.prompt} /></div>
        <form onSubmit={(event) => { event.preventDefault(); void submit(); }} className="mt-4">
          {options.length ? (
            <fieldset disabled={busy || correct} className="min-w-0 space-y-2">
              <legend className="mb-2 text-sm text-muted">选择你的答案</legend>
              {options.map((option) => (
                <label key={option.key} className={`flex min-h-11 cursor-pointer items-start gap-3 rounded-control border bg-ground p-3 text-base ${answer === option.value ? "border-accent" : "border-line"}`}>
                  <input type="radio" name={answerId} value={option.value} checked={answer === option.value} onChange={() => setAnswer(option.value)} className="mt-1 shrink-0" />
                  <span className="min-w-0 break-words"><MathText content={option.text} /></span>
                </label>
              ))}
            </fieldset>
          ) : (
            <>
              <label htmlFor={answerId} className="mb-2 block text-sm text-muted">用自己的话回答</label>
              <textarea id={answerId} value={answer} onChange={(event) => setAnswer(event.target.value)} disabled={busy || correct} maxLength={8000} rows={2} placeholder="写下你的理解…" className="w-full min-w-0 text-base" />
            </>
          )}
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {correct ? (
              <Button className="min-h-11" onClick={continueReading}>继续阅读</Button>
            ) : (
              <Button type="submit" className="min-h-11" busy={busy} disabled={!answer.trim()}>{busy ? "正在检查…" : result ? "重新提交" : "检查答案"}</Button>
            )}
            <Button variant="ghost" className="min-h-11" aria-expanded={showHint} onClick={() => setShowHint((value) => !value)}>
              <CircleHelp size={16} aria-hidden="true" />{showHint ? "收起提示" : "看看提示"}
            </Button>
            {!correct && <Button variant="ghost" className="min-h-11" onClick={() => { setSkipped(true); continueReading(); }}>跳过，继续阅读</Button>}
          </div>
        </form>
        {error && <div role="alert" className="mt-3 break-words text-sm text-negative">{error}</div>}
        {result && (
          <div role="status" className="mt-4 min-w-0 rounded-control border border-line bg-ground p-3">
            <div className={`flex items-center gap-2 text-sm font-medium ${correct ? "text-positive" : result.correct === false ? "text-negative" : "text-muted"}`}>
              {correct ? <CheckCircle2 size={16} aria-hidden="true" /> : result.correct === false ? <XCircle size={16} aria-hidden="true" /> : <CircleHelp size={16} aria-hidden="true" />}
              {correct ? "答对了，可以继续" : result.correct === false ? "答错了，再想一想" : "已提交，暂未返回判定"}
            </div>
            {result.feedback && <div className="mt-2 break-words text-sm leading-6 text-text"><MathText content={result.feedback} /></div>}
          </div>
        )}
        {showHint && <div className="mt-3 break-words text-sm leading-6 text-text"><span className="font-medium">提示：</span><MathText content={hint || "暂时没有提示，可以回看上一段讲义，或向助教提问。"} /></div>}
      </section>
      <div ref={continuation} tabIndex={-1} aria-label="继续阅读讲义" className="outline-none" />
    </>
  );
}
