// Domain: shared. 作答期粘性顶栏：倒计时（分级紧迫感 + 阈值播报）、保存状态徽章、题号导航。
import { useEffect, useRef, useState } from "react";
import { Clock3 } from "lucide-react";
import type { ExamProgress } from "../../api/types";
import { formatExamTime } from "./ExamMode";
import type { SaveState } from "./useExamSession";

type ExamQuestion = NonNullable<ExamProgress["questions"]>[number];

const SAVE_BADGE: Record<SaveState, { text: string; tone: string } | null> = {
  idle: null,
  saving: { text: "保存中…", tone: "text-muted" },
  saved: { text: "已保存", tone: "text-positive" },
  offline: { text: "离线，未保存", tone: "text-warning" },
};

function SaveBadge({ state, onRetry }: { state: SaveState; onRetry: () => void }) {
  const badge = SAVE_BADGE[state];
  return (
    <span className="flex shrink-0 items-center gap-2" aria-live="polite">
      {badge && (
        <span className={`inline-flex items-center gap-1.5 text-[13px] ${badge.tone}`} data-exam-save={state}>
          <span aria-hidden="true" className={`h-2 w-2 rounded-full bg-current ${state === "saving" ? "animate-pulse motion-reduce:animate-none" : ""}`} />
          {badge.text}
        </span>
      )}
      {state === "offline" && (
        <button type="button" onClick={onRetry} className="min-h-[36px] rounded-control border border-line px-2.5 text-[13px] text-text">重试</button>
      )}
    </span>
  );
}

function jumpTo(questionId: string) {
  const target = document.getElementById(`question-${questionId}`);
  if (!target) return;
  const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  target.scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" });
  target.querySelector<HTMLElement>("input, textarea")?.focus({ preventScroll: true });
}

export interface ExamRunningBarProps {
  remainingSeconds: number | null;
  elapsedSeconds: number;
  overPreset: boolean;
  saveState: SaveState;
  onRetrySave: () => void;
  questions: ExamQuestion[];
  answers: Record<string, string>;
}

export function ExamRunningBar({ remainingSeconds, elapsedSeconds, overPreset, saveState, onRetrySave, questions, answers }: ExamRunningBarProps) {
  const level = remainingSeconds === null ? "calm" : remainingSeconds <= 60 ? "critical" : remainingSeconds <= 300 ? "warn" : "calm";
  const tone = level === "critical" ? "font-semibold text-negative" : level === "warn" ? "font-semibold text-warning" : "font-medium text-text";
  const answered = questions.filter((q) => (answers[q.id] ?? "").trim()).length;
  // 只在跨越阈值时播报一次，避免读屏每秒打断。
  const [announce, setAnnounce] = useState("");
  const announced = useRef<string>("calm");
  useEffect(() => {
    if (level === announced.current) return;
    announced.current = level;
    if (level === "warn") setAnnounce("考试剩余不到 5 分钟");
    else if (level === "critical") setAnnounce("考试剩余不到 1 分钟，到点将自动封卷");
  }, [level]);

  return (
    <section
      data-exam-mode="active"
      aria-label="考试模式"
      className="sticky top-[calc(48px+env(safe-area-inset-top,0px))] z-10 mb-3 space-y-2 rounded-panel border border-line bg-canvas px-4 py-3 md:top-0"
    >
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <p className="flex min-w-0 items-center gap-2">
          <Clock3 size={18} aria-hidden="true" className={`shrink-0 ${level === "calm" ? "text-accent" : level === "warn" ? "text-warning" : "text-negative"}`} />
          <span className="text-[13px] text-muted">{remainingSeconds !== null ? "剩余" : "已用"}</span>
          <span role="timer" aria-label={remainingSeconds !== null ? "剩余时间" : "已用时"} data-exam-timer data-level={level} className={`num text-lg tabular-nums md:text-xl ${tone}`}>
            {formatExamTime((remainingSeconds ?? elapsedSeconds) * 1000)}
          </span>
          {overPreset && <span className="text-[13px] text-warning">已超出预设时长</span>}
        </p>
        <div className="flex items-center gap-3">
          <span className="num text-[13px] text-muted">已答 {answered}/{questions.length}</span>
          <SaveBadge state={saveState} onRetry={onRetrySave} />
        </div>
      </div>
      <p className="sr-only" aria-live="assertive">{announce}</p>
      <nav aria-label="题号导航" className="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-0.5">
        {questions.map((q) => {
          const done = Boolean((answers[q.id] ?? "").trim());
          return (
            <button
              key={q.id}
              type="button"
              onClick={() => jumpTo(q.id)}
              aria-label={`第 ${q.ordinal} 题，${done ? "已答" : "未答"}`}
              className={`num inline-flex h-9 min-w-[44px] shrink-0 items-center justify-center gap-0.5 rounded-control border px-2 text-[13px] ${done ? "border-accent text-accent" : "border-line text-muted"}`}
            >
              <span aria-hidden="true">{done ? "✓" : "○"}</span>{q.ordinal}
            </button>
          );
        })}
      </nav>
    </section>
  );
}
