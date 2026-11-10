import { AlertCircle, CheckCircle2, Lightbulb, XCircle } from "lucide-react";
import { Button } from "../Button";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { phaseLabel, type TeachingQuestion, type Feedback, type Hint } from "./api";

export function TaskCard({ question, phase, feedback, hints, hintLevel, revealed, explanation, busy, onReveal, onReload }: {
  question: TeachingQuestion | null; phase: string; feedback: Feedback | null; hints: Hint[];
  hintLevel: number; revealed: boolean; explanation: string; busy: boolean; onReveal: () => void; onReload: () => void;
}) {
  const style = feedback?.verdict === "independent" ? "text-positive" : feedback?.verdict === "wrong" ? "text-negative" : "text-warning";
  const Icon = feedback?.verdict === "independent" ? CheckCircle2 : feedback?.verdict === "wrong" ? XCircle : AlertCircle;
  return <section aria-labelledby="teaching-task-title" className="min-w-0 rounded-panel border border-line bg-ground p-4 sm:p-6">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <h2 id="teaching-task-title" className="text-xl font-medium">{phaseLabel(phase)}任务</h2>
      <span className="text-sm text-muted">已用提示：{hintLevel} / 3 级{revealed ? " · 已查看解析" : ""}</span>
    </div>
    {question ? <div className="mt-4 min-w-0 text-base leading-7"><MarkdownAnswer content={question.stem} /></div> : <div className="mt-4 text-sm leading-6 text-muted">
      <p>当前阶段暂未返回题目，请同步会话后继续。</p>
      <Button className="mt-3 min-h-11" variant="secondary" disabled={busy} onClick={onReload}>同步当前任务</Button>
    </div>}
    {feedback && <div role="status" className={`mt-5 rounded-row border border-line bg-surface p-4 ${style}`}>
      <p className="flex items-center gap-2 font-medium"><Icon size={18} aria-hidden="true" />
        {feedback.verdict === "independent" ? "独立正确" : feedback.verdict === "dependent" ? "提示依赖 · 再想想" : feedback.verdict === "wrong" ? "回答错误 · 先修正这一步" : "已提交 · 判定待确认"}
      </p>
      {feedback.firstError && <div className="mt-3 text-sm"><p className="font-medium">首个错误步骤</p><MarkdownAnswer content={feedback.firstError} /></div>}
      {feedback.message && <div className="mt-2 text-text"><MarkdownAnswer content={feedback.message} /></div>}
      {feedback.verdict === "wrong" && !feedback.firstError && <p className="mt-2 text-sm">暂未返回首个错误步骤，可补充推理后再作答。</p>}
    </div>}
    {(hintLevel > 0 || hints.length > 0) && <section aria-label="逐级提示" className="mt-5 space-y-2">
      {hints.map(hint => <details key={`${question?.id}:${hint.level}:${hint.content}`} open={hint.level === hintLevel || undefined} className="rounded-row border border-line bg-surface px-4">
        <summary className="min-h-11 cursor-pointer py-3 text-sm font-medium text-warning"><Lightbulb size={15} className="mr-2 inline" aria-hidden="true" />第 {hint.level} 级提示</summary>
        <div className="pb-3"><MarkdownAnswer content={hint.content} /></div>
      </details>)}
      {!hints.length && <p className="text-sm leading-6 text-muted">已恢复第 {hintLevel} 级提示记录，提示正文暂未返回。请继续作答以获取反馈。</p>}
      {hintLevel < 3 && <p className="text-sm leading-6 text-muted">先根据这一层提示再试一次，后续提示会随作答反馈逐级显示。</p>}
    </section>}
    {revealed && <section aria-label="题目解析" className="mt-5 rounded-row border border-line bg-surface p-4">
      <h3 className="text-sm font-medium">题目解析</h3>
      <p className="mt-1 text-sm text-warning">看过后本题不算独立掌握</p>
      <div className="mt-3"><MarkdownAnswer content={explanation || "解析正文暂未返回，仍可重新获取解析。"} /></div>
    </section>}
    {question && (!revealed || !explanation) && <Button className="mt-5 min-h-11" variant="secondary" disabled={busy} onClick={onReveal}>{revealed ? "重新获取解析" : "查看解析"}</Button>}
  </section>;
}
