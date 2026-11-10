import { useState } from "react";
import { Send } from "lucide-react";
import { learningOptions, normalizeQuestionKind } from "../../utils/learning";
import { Button } from "../Button";
import { MathText } from "../MathText";
import type { TeachingQuestion } from "./api";

export function AnswerComposer({ question, busy, disabled, onSubmit }: {
  question: TeachingQuestion; busy: boolean; disabled: boolean; onSubmit: (answer: string) => Promise<boolean>;
}) {
  const [answer, setAnswer] = useState("");
  const options = learningOptions(question);
  const kind = normalizeQuestionKind(question.type);
  const objective = options.length > 0 && (kind === "single_choice" || kind === "true_false");
  async function submit() {
    if (busy || disabled || !answer.trim()) return;
    if (await onSubmit(answer.trim())) setAnswer("");
  }
  return <form aria-label="提交作答" onSubmit={event => { event.preventDefault(); void submit(); }} className="min-w-0 rounded-panel border border-line bg-ground p-4 sm:p-5">
    {objective ? <fieldset disabled={busy || disabled}>
      <legend className="mb-3 text-sm font-medium">选择你的答案</legend>
      <div className="grid gap-2">
        {options.map(option => <label key={option.key} className={`flex min-h-11 min-w-0 cursor-pointer items-start gap-3 rounded-row border p-3 ${answer === option.value ? "border-accent bg-active" : "border-line hover:bg-surface"}`}>
          <input className="mt-1 shrink-0" type="radio" name="teaching-answer" value={option.value} checked={answer === option.value} onChange={() => setAnswer(option.value)} />
          <span className="min-w-0 break-words"><span className="mr-2 font-medium">{option.key}</span><MathText content={option.text} /></span>
        </label>)}
      </div>
    </fieldset> : <>
      <label htmlFor="teaching-answer" className="mb-3 block text-sm font-medium">写下你的答案与思路</label>
      <textarea id="teaching-answer" value={answer} onChange={event => setAnswer(event.target.value)} rows={4} disabled={busy || disabled}
        className="w-full resize-y !text-base" placeholder="先说你的判断，再说明为什么。" />
    </>}
    <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
      <p className="text-sm text-muted">{disabled ? "先查看反馈，再继续下一任务。" : "作答后，助教会根据你的思路继续引导。"}</p>
      <Button type="submit" className="min-h-11 w-full sm:w-auto" busy={busy} disabled={disabled || !answer.trim()}><Send size={16} aria-hidden="true" />提交作答</Button>
    </div>
  </form>;
}
