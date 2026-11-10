import { Check } from "lucide-react";
import { PHASES, phaseIndex, phaseLabel, record, text, verdict, type TeachingTurn } from "./api";

export function PhaseProgress({ phase, finished, turns }: { phase: string; finished: boolean; turns: TeachingTurn[] }) {
  const current = phaseIndex(phase);
  const completed = new Set(turns.flatMap(turn => {
    const payload = record(turn.payload);
    const questionPhase = text(payload.question_id).split(":")[0];
    const index = phaseIndex(text(payload.phase) || questionPhase);
    return verdict(payload.verdict) === "independent" && index >= 0 ? [index] : [];
  }));
  return (
    <section aria-label="教学阶段进度" className="rounded-panel border border-line bg-ground p-4 sm:p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="font-medium">{finished ? "本次会话已结束" : `当前阶段 · ${phaseLabel(phase)}`}</span>
        <span className="text-muted">每次聚焦一个问题</span>
      </div>
      <ol className="grid grid-cols-4 gap-x-2 gap-y-4 sm:grid-cols-8" aria-label="诊断到复测">
        {PHASES.map((item, index) => {
          const active = !finished && index === current;
          const done = completed.has(index) && !active;
          return <li key={item.id} aria-current={active ? "step" : undefined} className="min-w-0">
            <div className={`mb-2 h-1 rounded ${active ? "bg-accent" : done ? "bg-positive" : "bg-line"}`} />
            <span className={`flex items-center gap-1 text-sm ${active ? "font-semibold text-accent" : done ? "text-positive" : "text-muted"}`}>
              {done && <Check size={12} aria-hidden="true" />}{item.label}
            </span>
            {active && <span className="sr-only">进行中</span>}
          </li>;
        })}
      </ol>
    </section>
  );
}
