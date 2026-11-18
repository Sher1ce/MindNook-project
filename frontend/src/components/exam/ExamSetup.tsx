// Domain: shared. 考试开始前选择时长：建议 / 自定义 / 严格。
import { useState } from "react";
import type { ExamEstimate, ExamStartInput, ExamTimingChoice } from "../../api/types";
import { Button } from "../Button";
import { Card } from "../Card";

const typeNames: Record<string, string> = { single_choice: "单选", true_false: "判断", short_answer: "简答", calculation: "计算", fill_blank: "填空" };

function minutesText(seconds: number): string {
  return `${Math.max(1, Math.round(seconds / 60))} 分钟`;
}

export interface ExamSetupProps {
  estimate: ExamEstimate;
  questionCount: number;
  busy: boolean;
  activeConflict: { quizId: string; attemptId: string } | null;
  onStart: (input: ExamStartInput) => void;
  onResumeActive: (quizId: string) => void;
}

export function ExamSetup({ estimate, questionCount, busy, activeConflict, onStart, onResumeActive }: ExamSetupProps) {
  const [choice, setChoice] = useState<ExamTimingChoice>("suggested");
  const [customMinutes, setCustomMinutes] = useState(Math.max(1, Math.round(estimate.suggested_seconds / 60)));
  const [showBasis, setShowBasis] = useState(false);
  const minutesValid = Number.isInteger(customMinutes) && customMinutes >= 1 && customMinutes <= 1440;

  function begin() {
    if (choice === "suggested") onStart({ timing_choice: "suggested" });
    else if (minutesValid) onStart({ timing_choice: choice, time_limit_seconds: customMinutes * 60 });
  }

  const options: { value: ExamTimingChoice; title: string; hint: string }[] = [
    { value: "suggested", title: `建议 ${minutesText(estimate.suggested_seconds)}`, hint: "按题型与难度估算，含缓冲；到点后仍可继续作答。" },
    { value: "custom", title: "自定义时长", hint: "自己定一个目标时间，作为参考倒计时。" },
    { value: "strict", title: "严格限时", hint: "到点自动封卷，未答的题记为“超时未答”。" },
  ];

  return (
    <Card className="mb-6 space-y-4" data-exam-setup>
      <div>
        <h2 className="font-semibold">开始前选一个时长</h2>
        <p className="mt-1 text-sm text-muted">共 {questionCount} 题。开始后计时由服务器负责，刷新页面也能接着做；作答期间问 AI 与交互演示会锁定。</p>
      </div>
      <fieldset className="grid items-stretch gap-2 sm:grid-cols-3" disabled={busy}>
        <legend className="sr-only">考试时长</legend>
        {options.map((o) => (
          <label
            key={o.value}
            data-selected={choice === o.value || undefined}
            className="flex h-full min-w-0 cursor-pointer flex-col gap-1 rounded-row border border-line bg-ground p-3 text-sm transition-[border-color,background-color] duration-150 has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-accent data-[selected]:border-accent data-[selected]:bg-[color-mix(in_srgb,var(--accent)_8%,var(--ground))] motion-reduce:transition-none"
          >
            <span className="flex items-center gap-2">
              <input type="radio" name="exam-timing" className="shrink-0" checked={choice === o.value} onChange={() => setChoice(o.value)} />
              <span className="min-w-0 font-medium">{o.title}</span>
            </span>
            <span className="block text-[13px] leading-6 text-muted">{o.hint}</span>
          </label>
        ))}
      </fieldset>
      {choice !== "suggested" && (
        <label className="flex flex-wrap items-center gap-3 text-sm">
          时长（分钟）
          <input
            type="number"
            inputMode="numeric"
            min={1}
            max={1440}
            className="num h-9 w-28 rounded-control border-control"
            value={Number.isNaN(customMinutes) ? "" : customMinutes}
            disabled={busy}
            onChange={(e) => setCustomMinutes(e.target.value === "" ? Number.NaN : Number(e.target.value))}
            aria-invalid={!minutesValid}
          />
          {!minutesValid && <span className="text-[13px] text-negative">请输入 1–1440 的整数</span>}
        </label>
      )}
      <div>
        <button type="button" className="text-[13px] text-muted underline" aria-expanded={showBasis} onClick={() => setShowBasis((v) => !v)}>
          {showBasis ? "收起估算依据" : "查看估算依据"}
        </button>
        {showBasis && (
          <ul className="mt-2 space-y-1 text-[13px] text-muted">
            {estimate.basis.map((b, i) => (
              <li key={i} className="num">
                {typeNames[b.type] ?? b.type}{b.difficulty ? `（${b.difficulty}）` : ""} × {b.count}，每题 {b.per_question_seconds} 秒{b.note ? ` · ${b.note}` : ""}
              </li>
            ))}
            <li className="num">另加缓冲 {Math.round(estimate.buffer_seconds / 60)} 分钟</li>
          </ul>
        )}
      </div>
      {activeConflict && (
        <p role="alert" className="flex flex-wrap items-center gap-3 rounded-row border border-line bg-ground p-3 text-sm">
          <span className="min-w-0">你还有一场进行中的考试，需先完成它。</span>
          <Button variant="secondary" onClick={() => onResumeActive(activeConflict.quizId)}>继续进行中的考试</Button>
        </p>
      )}
      <Button busy={busy} disabled={choice !== "suggested" && !minutesValid} onClick={begin}>开始考试</Button>
    </Card>
  );
}
