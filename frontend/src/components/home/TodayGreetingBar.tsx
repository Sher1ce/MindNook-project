import { useEffect, useRef, useState } from "react";
import { CalendarClock, Check, Flame, SlidersHorizontal, X } from "lucide-react";
import type { ExamPolicyState, HomeGreeting, HomeSubjectItem, TodayIntent, TodayIntentUpdate } from "../../api/types";
import { BUDGET_OPTIONS } from "../onboarding/onboardingOptions";

interface TodayGreetingBarProps {
  greeting: HomeGreeting;
  intent: TodayIntent;
  subjects: HomeSubjectItem[];
  saving: boolean;
  onSaveIntent: (patch: TodayIntentUpdate) => Promise<void>;
  examSprint?: ExamPolicyState | null;
  switchingExamPolicy?: boolean;
  onSwitchToNormalPolicy?: () => void;
}

const GOAL_PRESETS = [
  { value: "free", label: "按计划推进" },
  { value: "review", label: "清理到期错题" },
  { value: "weakness", label: "攻克薄弱专题" },
  { value: "new_lesson", label: "推进新课学习" },
  { value: "exam_prep", label: "考前冲刺模拟" },
] as const;

function displayGoalLabel(goal?: string | null): string | null {
  if (!goal || goal === "free") return null;
  return GOAL_PRESETS.find((item) => item.value === goal)?.label ?? goal;
}

export function TodayGreetingBar({
  greeting,
  intent,
  subjects,
  saving,
  onSaveIntent,
  examSprint,
  switchingExamPolicy = false,
  onSwitchToNormalPolicy,
}: TodayGreetingBarProps) {
  const [open, setOpen] = useState(false);
  const [subjectId, setSubjectId] = useState<string>(intent.subject_id ?? "");
  const [goal, setGoal] = useState<string>(intent.goal ?? "");
  const [budget, setBudget] = useState<number>(intent.daily_budget_minutes || 30);
  const popoverRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    setSubjectId(intent.subject_id ?? "");
    setGoal(intent.goal ?? "");
    setBudget(intent.daily_budget_minutes || 30);
  }, [open, intent]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && !popoverRef.current?.contains(event.target)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  async function handleSubmit() {
    await onSaveIntent({
      subject_id: subjectId || null,
      goal: goal.trim() || null,
      daily_budget_minutes: budget,
    });
    setOpen(false);
  }

  const countdownText = greeting.countdown_label
    ?? (typeof greeting.days_left === "number" ? `距目标 ${greeting.days_left} 天` : null);
  const sprintActive = examSprint?.sprint_active === true;

  return (
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="font-display text-[24px] font-normal leading-tight tracking-[-0.015em] text-text">
            {greeting.headline}
          </h1>
          {countdownText && (
            <span className="num inline-flex items-center gap-1 rounded-full bg-amber-soft px-2.5 py-0.5 text-[12px] font-medium text-amber">
              <CalendarClock size={12} aria-hidden="true" />
              {countdownText}
            </span>
          )}
          {sprintActive && (
            <span className="inline-flex items-center gap-1 rounded-full border border-amber/30 bg-amber-soft px-2.5 py-0.5 text-[12px] font-medium text-amber">
              <Flame size={12} aria-hidden="true" />
              考前抢救模式
            </span>
          )}
        </div>
        {(greeting.subtitle || displayGoalLabel(intent.goal)) && (
          <p className="mt-1 text-[13px] text-muted">
            {displayGoalLabel(intent.goal) ? `今日意愿：${displayGoalLabel(intent.goal)}` : greeting.subtitle}
          </p>
        )}
        {sprintActive && onSwitchToNormalPolicy && (
          <button
            type="button"
            disabled={switchingExamPolicy}
            onClick={onSwitchToNormalPolicy}
            className="mt-1.5 inline-flex items-center gap-1 rounded-full bg-amber-soft/75 px-2.5 py-0.5 text-[12px] text-amber transition-colors hover:bg-amber-soft disabled:opacity-50"
          >
            <span>{switchingExamPolicy ? "正在切回常规排序…" : "已随考期临近优先真题与薄弱点 · 切回常规"}</span>
          </button>
        )}
      </div>

      <div ref={popoverRef} className="relative shrink-0">
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((prev) => !prev)}
          className="mn-press inline-flex h-8 items-center gap-1.5 rounded-full border border-line bg-ground px-3 text-[12px] font-medium text-text transition-colors hover:border-control hover:bg-surface/70"
        >
          <SlidersHorizontal size={12} className="text-accent" aria-hidden="true" />
          <span className="num">今日预算 {intent.daily_budget_minutes} 分钟</span>
          <span className="text-muted">·</span>
          <span className="text-accent">改意愿</span>
        </button>

        {open && (
          <div
            role="dialog"
            aria-label="调整今日学习意愿"
            className="mn-modal-pop absolute right-0 top-full z-30 mt-2 w-[310px] max-w-[calc(100vw-2rem)] rounded-panel border border-line bg-ground p-4 shadow-float"
          >
            <div className="flex items-center justify-between pb-2.5">
              <span className="text-[13px] font-semibold text-text">调整今日学习意愿</span>
              <button
                type="button"
                aria-label="关闭"
                onClick={() => setOpen(false)}
                className="flex h-6 w-6 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
              >
                <X size={13} />
              </button>
            </div>

            <div className="space-y-3 text-[12px]">
              <div>
                <label className="mb-1.5 block font-medium text-muted">今日预算（分钟）</label>
                <div className="grid grid-cols-4 gap-1.5">
                  {BUDGET_OPTIONS.map((minutes) => {
                    const active = budget === minutes;
                    return (
                      <button
                        key={minutes}
                        type="button"
                        aria-pressed={active}
                        onClick={() => setBudget(minutes)}
                        className={`mn-press num h-8 rounded-control border text-[12px] font-medium transition-colors ${
                          active
                            ? "border-accent bg-accent-soft text-accent"
                            : "border-line bg-ground text-text hover:border-control"
                        }`}
                      >
                        {minutes}m
                      </button>
                    );
                  })}
                </div>
              </div>

              {subjects.length > 0 && (
                <div>
                  <label htmlFor="today-intent-subject" className="mb-1.5 block font-medium text-muted">
                    今日聚焦学科（不改主目标）
                  </label>
                  <select
                    id="today-intent-subject"
                    value={subjectId}
                    onChange={(event) => setSubjectId(event.target.value)}
                    className="h-8 w-full px-2.5 py-1 text-[12px]"
                  >
                    <option value="">智能综合安排</option>
                    {subjects.map((subject) => (
                      <option key={subject.id} value={subject.id}>
                        {subject.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div>
                <label htmlFor="today-intent-goal" className="mb-1.5 block font-medium text-muted">
                  今天最想完成什么
                </label>
                <div className="mb-1.5 flex flex-wrap gap-1">
                  {GOAL_PRESETS.map((preset) => (
                    <button
                      key={preset.value}
                      type="button"
                      onClick={() => setGoal(preset.value)}
                      className={`rounded-full border px-2 py-0.5 text-[11px] transition-colors ${
                        goal === preset.value
                          ? "border-accent bg-accent-soft text-accent"
                          : "border-line bg-right-pane text-muted hover:text-text"
                      }`}
                    >
                      {preset.label}
                    </button>
                  ))}
                </div>
                <input
                  id="today-intent-goal"
                  type="text"
                  maxLength={40}
                  value={goal}
                  placeholder="例如：把级数敛散性错题彻底弄懂"
                  onChange={(event) => setGoal(event.target.value)}
                  className="h-8 w-full px-2.5 py-1 text-[12px]"
                />
              </div>

              <div className="flex items-center justify-end gap-2 border-t border-rule pt-2.5">
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  className="mn-press button-secondary h-8 rounded-control px-2.5 text-[12px]"
                >
                  取消
                </button>
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => void handleSubmit()}
                  className="mn-press button-primary inline-flex h-8 items-center gap-1 rounded-control px-3 text-[12px] font-medium disabled:opacity-50"
                >
                  <Check size={12} aria-hidden="true" />
                  {saving ? "更新中…" : "应用今日意愿"}
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </header>
  );
}
